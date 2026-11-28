import base64
import json
import os
from typing import Any

from groq import APIConnectionError, APIStatusError, Groq, RateLimitError

from app.schemas import DetectedBook, Recommendation

DEFAULT_MODEL = "qwen/qwen3.8-27b"
CANDIDATE_COUNT = 12

EXTRACT_INSTRUCTIONS = """You read photographs of books. Reply with one JSON object and no other text.
Schema:
{
  "photo_description": string,
  "books": [
    {
      "title": string or null,
      "author": string or null,
      "visible_text": string or null,
      "confidence": "high" or "medium" or "low"
    }
  ]
}
Rules:
- Include every book that is visibly a book: covers, spines, and books in a stack.
- title and author must be copied from text you can actually read. If you cannot read a field, use null. Never guess or invent a title or author.
- visible_text is any other readable text on that book, or null.
- confidence is how sure you are that the title and author are correct.
- photo_description is one sentence about the photo.
- If the photo contains no books, return an empty books array.
"""

RECOMMEND_INSTRUCTIONS = """You recommend published books. Reply with one JSON object and no other text.
Schema:
{
  "recommendations": [
    {
      "title": string,
      "author": string,
      "based_on": string,
      "reason": string
    }
  ]
}
Rules:
- Suggest 12 real, published books that a reader of the detected books would like.
- Do not recommend any book already in the detected list.
- based_on is the detected title this suggestion follows from. If that title is unknown, name the detected book another way.
- reason is one or two sentences on the connection: genre, author, theme, or series.
- Use the commonly published title and author so a library catalog can find the book.
"""


class AIError(Exception):
    """Base error for Groq calls."""


class MissingAPIKeyError(AIError):
    """GROQ_API_KEY is not configured."""


class RateLimitExceededError(AIError):
    """Groq free-tier rate limit was hit."""


class ProviderError(AIError):
    """Groq failed or returned unusable output."""


def extract_books(image_bytes: bytes, media_type: str) -> tuple[str | None, list[DetectedBook]]:
    payload = _chat_json(
        [
            {"role": "system", "content": EXTRACT_INSTRUCTIONS},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "List every book in this photo. Use null for any title or author you cannot read.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": _data_url(image_bytes, media_type)},
                    },
                ],
            },
        ],
        temperature=0.2,
    )
    description = _clean_text(payload.get("photo_description"))
    books = [_parse_detected(item) for item in _as_list(payload.get("books"))]
    return description, [book for book in books if book is not None]


def recommend_books(detected: list[DetectedBook]) -> list[Recommendation]:
    detected_payload = [
        {
            "title": book.title,
            "author": book.author,
            "visible_text": book.visible_text,
        }
        for book in detected
    ]
    payload = _chat_json(
        [
            {"role": "system", "content": RECOMMEND_INSTRUCTIONS},
            {
                "role": "user",
                "content": (
                    "Detected books:\n"
                    + json.dumps(detected_payload, ensure_ascii=False)
                    + "\nRecommend 12 related books that are not already in that list."
                ),
            },
        ],
        temperature=0.4,
    )
    seen = {_normalize_title(book.title) for book in detected if book.title}
    recommendations: list[Recommendation] = []
    for item in _as_list(payload.get("recommendations")):
        recommendation = _parse_recommendation(item)
        if recommendation is None:
            continue
        key = _normalize_title(recommendation.title)
        if key in seen:
            continue
        seen.add(key)
        recommendations.append(recommendation)
        if len(recommendations) >= CANDIDATE_COUNT:
            break
    return recommendations


def _chat_json(messages: list[dict[str, Any]], temperature: float) -> dict[str, Any]:
    client = _client()
    model = os.environ.get("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    reminder = (
        "Your previous reply was not valid JSON. Reply with only the JSON object, "
        "with no markdown fences."
    )
    last_error: Exception | None = None
    for attempt in range(2):
        attempt_messages = list(messages)
        if attempt == 1:
            attempt_messages.append({"role": "user", "content": reminder})
        try:
            content = _complete(client, model, attempt_messages, temperature)
            return _parse_json_object(content)
        except (json.JSONDecodeError, ValueError) as exc:
            last_error = exc
    raise ProviderError("The model did not return valid JSON.") from last_error


def _complete(client: Groq, model: str, messages: list[dict[str, Any]], temperature: float) -> str:
    request: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_completion_tokens": 4096,
        "response_format": {"type": "json_object"},
        "reasoning_effort": "none",
    }
    try:
        completion = _create(client, request)
    except TypeError:
        request.pop("reasoning_effort", None)
        completion = _create(client, request)
    message = completion.choices[0].message
    content = (message.content or "").strip()
    if not content:
        raise ProviderError("The model returned an empty response.")
    return content


def _create(client: Groq, request: dict[str, Any]):
    try:
        return client.chat.completions.create(**request)
    except TypeError:
        raise
    except RateLimitError as exc:
        raise RateLimitExceededError(
            "Groq's free tier rate limit was reached. Wait a minute and try again."
        ) from exc
    except APIConnectionError as exc:
        raise ProviderError("Could not reach Groq. Check your connection and try again.") from exc
    except APIStatusError as exc:
        if "reasoning_effort" in request and _unsupported_reasoning(exc):
            retry = dict(request)
            retry.pop("reasoning_effort", None)
            return _create(client, retry)
        _raise_status(exc)


def _raise_status(exc: APIStatusError) -> None:
    status = getattr(exc, "status_code", None)
    if status == 429:
        raise RateLimitExceededError(
            "Groq's free tier rate limit was reached. Wait a minute and try again."
        ) from exc
    if status == 401:
        raise ProviderError("Groq rejected the API key. Check GROQ_API_KEY in .env.") from exc
    raise ProviderError("Groq could not complete the request.") from exc


def _unsupported_reasoning(exc: APIStatusError) -> bool:
    status = getattr(exc, "status_code", None)
    if status != 400:
        return False
    text = str(exc).lower()
    return "reasoning" in text


def _client() -> Groq:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key or key == "your_free_groq_key":
        raise MissingAPIKeyError(
            "GROQ_API_KEY is not set. Add a free Groq key to .env and restart the server."
        )
    return Groq(api_key=key, max_retries=0, timeout=60.0)


def _data_url(image_bytes: bytes, media_type: str) -> str:
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{media_type};base64,{encoded}"


def _parse_json_object(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("No JSON object in the model response.")
    payload = json.loads(text[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("Model JSON was not an object.")
    return payload


def _parse_detected(item: Any) -> DetectedBook | None:
    if not isinstance(item, dict):
        return None
    confidence = _clean_text(item.get("confidence"))
    if confidence is not None:
        confidence = confidence.lower()
        if confidence not in {"high", "medium", "low"}:
            confidence = None
    return DetectedBook(
        title=_clean_text(item.get("title")),
        author=_clean_text(item.get("author")),
        visible_text=_clean_text(item.get("visible_text")),
        confidence=confidence,
    )


def _parse_recommendation(item: Any) -> Recommendation | None:
    if not isinstance(item, dict):
        return None
    title = _clean_text(item.get("title"))
    reason = _clean_text(item.get("reason"))
    if not title or not reason:
        return None
    return Recommendation(
        title=title,
        author=_clean_text(item.get("author")),
        reason=reason,
        based_on=_clean_text(item.get("based_on")),
    )


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split()).strip()
    if not text or text.lower() in {"null", "none", "unknown", "n/a"}:
        return None
    return text


def _normalize_title(title: str) -> str:
    return " ".join(title.lower().split())
