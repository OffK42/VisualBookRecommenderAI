import asyncio
import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.ai import (
    MissingAPIKeyError,
    ProviderError,
    RateLimitExceededError,
    extract_books,
    recommend_books,
)
from app.catalog import CatalogError, attach_catalog_data
from app.schemas import RecommendResponse

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
MAX_IMAGE_BYTES = 4 * 1024 * 1024

NO_BOOKS_MESSAGE = "No books were found in that photo. Try a clearer picture of the covers or spines."
NO_MATCHES_MESSAGE = (
    "Books were found in the photo, but none of the related suggestions matched a title on Open Library."
)

app = FastAPI(title="Visual Book Recommender")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def load_env_file() -> None:
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and name not in os.environ:
            os.environ[name] = value


load_env_file()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/recommend", response_model=RecommendResponse)
async def recommend(image: UploadFile = File(...)) -> RecommendResponse:
    contents = await image.read(MAX_IMAGE_BYTES + 1)
    media_type = _validated_media_type(contents, image.content_type)
    try:
        description, detected = await asyncio.to_thread(extract_books, contents, media_type)
        if not detected:
            return RecommendResponse(photo_description=description, message=NO_BOOKS_MESSAGE)
        candidates = await asyncio.to_thread(recommend_books, detected)
        detected, recommendations = await attach_catalog_data(detected, candidates)
    except MissingAPIKeyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except CatalogError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    message = NO_MATCHES_MESSAGE if not recommendations else None
    return RecommendResponse(
        photo_description=description,
        detected_books=detected,
        recommendations=recommendations,
        message=message,
    )


def _validated_media_type(contents: bytes, content_type: str | None) -> str:
    if len(contents) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="Image must be 4 MB or smaller.")
    if not contents:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    media_type = _sniff_media_type(contents)
    if media_type is None:
        raise HTTPException(status_code=400, detail="Upload a JPEG, PNG, or WebP image.")
    if content_type:
        normalized = content_type.split(";", 1)[0].strip().lower()
        allowed = {media_type, "application/octet-stream", "image/jpg"}
        if media_type == "image/jpeg":
            allowed.add("image/jpeg")
        if normalized and normalized not in allowed and not normalized.startswith("image/"):
            raise HTTPException(status_code=400, detail="Upload a JPEG, PNG, or WebP image.")
    return media_type


def _sniff_media_type(contents: bytes) -> str | None:
    if contents.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if contents.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(contents) >= 12 and contents.startswith(b"RIFF") and contents[8:12] == b"WEBP":
        return "image/webp"
    return None
