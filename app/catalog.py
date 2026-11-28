import re
import string
from difflib import SequenceMatcher

import httpx

from app.schemas import DetectedBook, Recommendation

SEARCH_URL = "https://openlibrary.org/search.json"
COVER_URL = "https://covers.openlibrary.org/b/id/{cover_id}-M.jpg"
SITE_URL = "https://openlibrary.org"
USER_AGENT = "VisualBookRecommender/1.0 (student project)"
MAX_RECOMMENDATIONS = 8
SEARCH_LIMIT = 5
TIMEOUT_SECONDS = 8.0

_PUNCTUATION = str.maketrans("", "", string.punctuation)


class CatalogError(Exception):
    """Open Library could not be searched."""


async def attach_catalog_data(
    detected: list[DetectedBook],
    candidates: list[Recommendation],
) -> tuple[list[DetectedBook], list[Recommendation]]:
    async with httpx.AsyncClient(
        timeout=TIMEOUT_SECONDS,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    ) as client:
        enriched_detected = []
        for book in detected:
            match = await _search(client, book.title, book.author)
            if match is None:
                enriched_detected.append(book)
                continue
            enriched_detected.append(
                book.model_copy(
                    update={
                        "cover_url": match["cover_url"],
                        "open_library_url": match["open_library_url"],
                    }
                )
            )

        verified: list[Recommendation] = []
        for candidate in candidates:
            match = await _search(client, candidate.title, candidate.author)
            if match is None:
                continue
            verified.append(
                candidate.model_copy(
                    update={
                        "title": match["title"],
                        "author": match["author"] or candidate.author,
                        "cover_url": match["cover_url"],
                        "open_library_url": match["open_library_url"],
                    }
                )
            )
            if len(verified) >= MAX_RECOMMENDATIONS:
                break
    return enriched_detected, verified


async def _search(client: httpx.AsyncClient, title: str | None, author: str | None) -> dict | None:
    if not title:
        return None
    params: dict[str, str | int] = {"title": title, "limit": SEARCH_LIMIT}
    if author:
        params["author"] = author
    try:
        response = await client.get(SEARCH_URL, params=params)
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise CatalogError(
            "Open Library could not be reached, so recommendations were not shown."
        ) from exc
    docs = payload.get("docs") if isinstance(payload, dict) else None
    if not isinstance(docs, list):
        raise CatalogError("Open Library returned an unexpected response.")
    for doc in docs:
        if not isinstance(doc, dict):
            continue
        match = _match_doc(title, doc)
        if match is not None:
            return match
    return None


def _match_doc(wanted_title: str, doc: dict) -> dict | None:
    found_title = doc.get("title")
    if not isinstance(found_title, str) or not titles_match(wanted_title, found_title):
        return None
    authors = doc.get("author_name")
    author = authors[0] if isinstance(authors, list) and authors and isinstance(authors[0], str) else None
    return {
        "title": " ".join(found_title.split()),
        "author": " ".join(author.split()) if author else None,
        "cover_url": _cover_url(doc.get("cover_i")),
        "open_library_url": _work_url(doc),
    }


def titles_match(left: str, right: str) -> bool:
    normalized_left = normalize_title(left)
    normalized_right = normalize_title(right)
    if not normalized_left or not normalized_right:
        return False
    if normalized_left == normalized_right:
        return True
    shorter, longer = (
        (normalized_left, normalized_right)
        if len(normalized_left) <= len(normalized_right)
        else (normalized_right, normalized_left)
    )
    if len(shorter) >= 8 and (longer == shorter or longer.startswith(shorter + " ")):
        return True
    return SequenceMatcher(None, normalized_left, normalized_right).ratio() >= 0.9


def normalize_title(title: str) -> str:
    text = title.lower().translate(_PUNCTUATION)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _cover_url(cover_id: object) -> str | None:
    if isinstance(cover_id, bool) or not isinstance(cover_id, int):
        return None
    return COVER_URL.format(cover_id=cover_id)


def _work_url(doc: dict) -> str | None:
    key = doc.get("key")
    if isinstance(key, str) and key.startswith("/works/"):
        return SITE_URL + key
    edition_keys = doc.get("edition_key")
    if isinstance(edition_keys, list) and edition_keys and isinstance(edition_keys[0], str):
        return f"{SITE_URL}/books/{edition_keys[0]}"
    return None
