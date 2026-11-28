from pydantic import BaseModel, Field


class DetectedBook(BaseModel):
    title: str | None = None
    author: str | None = None
    visible_text: str | None = None
    confidence: str | None = None
    cover_url: str | None = None
    open_library_url: str | None = None


class Recommendation(BaseModel):
    title: str
    author: str | None = None
    reason: str
    based_on: str | None = None
    cover_url: str | None = None
    open_library_url: str | None = None


class RecommendResponse(BaseModel):
    photo_description: str | None = None
    detected_books: list[DetectedBook] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)
    message: str | None = None
