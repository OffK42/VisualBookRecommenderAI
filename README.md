# CSCI 4830 Final Project

# Visual Book Recommender AI

Upload one photo of any number of books and get related titles back. A Groq vision model reads the covers and spines. A second Groq call suggests related books and a short reason for each one. Open Library keeps only suggestions that match a real title, and supplies the cover and link.

The Groq API key stays on the server. The page never calls Groq or Open Library directly.

## Setup with Docker

1. Install Docker with Docker Compose.
2. Create a local environment file and paste in your Groq API key:

   ```bash
   cp .env.example .env
   ```

   On Windows, use `copy .env.example .env`.

3. Build and start the app:

   ```bash
   docker compose up --build
   ```

4. Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

To run in the background, use `docker compose up --build -d`. Stop the service with `docker compose down`.

`.env` is gitignored and is read by Docker Compose. `GROQ_MODEL` defaults to `qwen/qwen3.8-27b`, which accepts images and is on Groq's free tier.

The result cards are rendered with Handlebars.js 4.7.8 from cdnjs, so the browser needs access to cdnjs to load the card template renderer.

## Local Python setup

Docker is the recommended way to run the server. A local virtual environment is not required.

## API

`GET /health` returns `{"status": "ok"}`.

`POST /api/recommend` accepts one multipart field named `image` (JPEG, PNG, or WebP, up to 4 MB). The response contains:

- `photo_description` — one sentence about the photo
- `detected_books` — books read from the image, with `cover_url` and `open_library_url` when Open Library has a close title match
- `recommendations` — up to 8 related books that matched Open Library, each with `reason`, `based_on`, a cover, and a link
- `message` — set when no books were detected, or when none of the suggestions matched Open Library

Detected books stay in the response even if Open Library does not recognize them. Suggested titles that do not closely match an Open Library result are left out.

## Limits

Groq's free tier is roughly 30 requests per minute and 1,000 requests per day, with about 8,000 tokens per minute. Each image counts as about 2,048 tokens, and this app makes two Groq calls per photo. A rate limit comes back as HTTP 429. If Open Library cannot be reached, the request fails instead of showing titles that were not checked.
