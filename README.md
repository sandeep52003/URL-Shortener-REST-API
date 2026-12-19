# URL Shortener REST API

A Python REST API for creating short links, redirecting visitors, and tracking clicks. Built with **FastAPI**, **Pydantic**, **SQLAlchemy**, and **SQLite** by default.

## Features

- Random seven-character short codes and optional custom aliases
- URL and custom-code validation
- Optional expiry timestamps (timezone-aware; naive timestamps are interpreted as UTC)
- HTTP 307 redirects and click analytics
- Duplicate custom-code protection backed by a database uniqueness constraint
- Atomic database-side click increments
- Delete links and inspect expired-link status
- Swagger documentation at `/docs`
- Configurable database connection through `DATABASE_URL`

## Quick start

Requires Python 3.10 or newer.

```bash
git clone https://github.com/sandeep52003/URL-Shortener-REST-API.git
cd URL-Shortener-REST-API

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

## API

### Create a short URL

`POST /api/shorten`

```json
{
  "url": "https://example.com/articles/backend",
  "custom_code": "backend-guide",
  "expires_at": "2030-12-31T23:59:00Z"
}
```

Only `url` is required. `custom_code` and `expires_at` are optional.

### Redirect

`GET /{short_code}`

Returns a temporary HTTP 307 redirect. Unknown codes return **404**; expired links return **410**.

### Analytics

`GET /api/stats/{short_code}`

Returns the destination, click count, creation time, expiry time, and current expiry status.

### Delete

`DELETE /api/urls/{short_code}`

Returns **204** when deleted and **404** when the code does not exist.

### Health

`GET /health`

Returns `{"status":"ok"}` when the API process is responding.

## Configuration

By default, the app creates `shortener.db` in its working directory.

Set `DATABASE_URL` to use another SQLAlchemy-supported database URL. For example:

```bash
# Linux / macOS
export DATABASE_URL="sqlite:///./shortener.db"

# PowerShell
$env:DATABASE_URL = "sqlite:///./shortener.db"
```

For production deployment, configure a persistent database and keep its credentials in environment variables. The default SQLite database is intended for local development and demonstrations.

## Tests

```bash
pytest -q
```

Tests use an isolated in-memory SQLite database and do not modify your local `shortener.db`.

## Project structure

```text
.
├── app/
│   └── main.py
├── tests/
│   └── test_app.py
├── requirements.txt
└── README.md
```

## Current limitations

- No authentication or per-user ownership model.
- No rate limiting or abuse detection.
- Click counts are aggregate totals, not unique visitors.
- Database schema creation uses SQLAlchemy metadata; migrations are not yet configured.

This is a learning and portfolio project, not a hardened public URL-shortening service.
