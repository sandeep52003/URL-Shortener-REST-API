# URL Shortener REST API

A lightweight, production-ready **URL Shortener REST API** built with **FastAPI** and **SQLAlchemy** (SQLite by default).

## Features
- Create short URLs with random codes or optional custom aliases (`custom_code`)
- Optional link expiration (`expires_at`)
- HTTP redirect (`/{short_code}`) with automatic click counting
- Click analytics endpoint (`/api/stats/{short_code}`)
- Delete short URLs (`/api/urls/{short_code}`)
- Interactive Swagger UI at `/docs`

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` in your browser to test the endpoints interactively.

## API Endpoints

### 1. Shorten a URL
`POST /api/shorten`

```json
{
  "url": "https://example.com/very/long/path",
  "custom_code": "my-link"
}
```

### 2. Redirect to Original URL
`GET /{short_code}`

### 3. Get Link Stats
`GET /api/stats/{short_code}`

### 4. Delete a Short URL
`DELETE /api/urls/{short_code}`

## Running Tests

```bash
pytest
```
