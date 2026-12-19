from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import string
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, HttpUrl, field_validator
from sqlalchemy import Column, DateTime, Integer, String, create_engine, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./shortener.db")
_engine_options = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    _engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **_engine_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class URLRecord(Base):
    __tablename__ = "urls"

    id = Column(Integer, primary_key=True, index=True)
    short_code = Column(String(32), unique=True, index=True, nullable=False)
    original_url = Column(String(2048), nullable=False)
    clicks = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=True)


Base.metadata.create_all(bind=engine)

ALPHABET = string.ascii_letters + string.digits
MAX_CODE_ATTEMPTS = 5


def generate_code(length: int = 7) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class ShortenRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    url: HttpUrl
    custom_code: Optional[str] = None
    expires_at: Optional[datetime] = None

    @field_validator("expires_at")
    @classmethod
    def validate_expiration(cls, value: Optional[datetime]) -> Optional[datetime]:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        value = value.astimezone(timezone.utc)
        if value <= datetime.now(timezone.utc):
            raise ValueError("expires_at must be a future date and time")
        return value

    @field_validator("custom_code")
    @classmethod
    def validate_custom_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not 3 <= len(value) <= 32:
            raise ValueError("custom_code must be between 3 and 32 characters")
        if not all(char.isascii() and (char.isalnum() or char in "-_") for char in value):
            raise ValueError("custom_code may contain only ASCII letters, numbers, hyphens, and underscores")
        return value or None


class ShortenResponse(BaseModel):
    short_code: str
    short_url: str
    original_url: str
    clicks: int
    created_at: datetime
    expires_at: Optional[datetime] = None


class StatsResponse(BaseModel):
    short_code: str
    original_url: str
    clicks: int
    created_at: datetime
    expires_at: Optional[datetime] = None
    is_expired: bool


app = FastAPI(
    title="Linklet — URL Shortener",
    description="Create short links, redirect safely, and track click analytics.",
    version="1.1.0",
)

# Resolve bundled frontend assets relative to this source file, not the serverless working directory.
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"

# Serve the Linklet web interface from the same origin as the API.
app.mount("/assets", StaticFiles(directory=str(STATIC_DIR)), name="assets")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC_DIR / "index.html")


def _is_expired(record: URLRecord) -> bool:
    if record.expires_at is None:
        return False
    expiry = record.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= expiry.astimezone(timezone.utc)


def _create_record(db: Session, payload: ShortenRequest) -> URLRecord:
    # The unique database constraint is the final protection against simultaneous requests.
    candidates = [payload.custom_code] if payload.custom_code else [
        generate_code() for _ in range(MAX_CODE_ATTEMPTS)
    ]
    for code in candidates:
        record = URLRecord(
            short_code=code,
            original_url=str(payload.url),
            expires_at=payload.expires_at,
        )
        try:
            db.add(record)
            db.commit()
            db.refresh(record)
            return record
        except IntegrityError:
            db.rollback()
            if payload.custom_code:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Short code '{code}' is already in use",
                )
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Could not generate a unique short code. Please try again.",
    )


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}


@app.post(
    "/api/shorten",
    response_model=ShortenResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["URLs"],
)
def create_short_url(payload: ShortenRequest, request: Request, db: Session = Depends(get_db)):
    record = _create_record(db, payload)
    base_url = str(request.base_url).rstrip("/")
    return ShortenResponse(
        short_code=record.short_code,
        short_url=f"{base_url}/{record.short_code}",
        original_url=record.original_url,
        clicks=record.clicks,
        created_at=record.created_at,
        expires_at=record.expires_at,
    )


@app.get("/{short_code}", tags=["Redirect"])
def redirect_to_url(short_code: str, db: Session = Depends(get_db)):
    record = db.query(URLRecord).filter(URLRecord.short_code == short_code).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found")
    if _is_expired(record):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Short URL has expired")

    # Use a database-side increment so concurrent redirects do not overwrite each other's counts.
    db.execute(
        update(URLRecord)
        .where(URLRecord.id == record.id)
        .values(clicks=URLRecord.clicks + 1)
    )
    db.commit()
    return RedirectResponse(url=record.original_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@app.get("/api/stats/{short_code}", response_model=StatsResponse, tags=["Analytics"])
def get_url_stats(short_code: str, db: Session = Depends(get_db)):
    record = db.query(URLRecord).filter(URLRecord.short_code == short_code).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found")
    return StatsResponse(
        short_code=record.short_code,
        original_url=record.original_url,
        clicks=record.clicks,
        created_at=record.created_at,
        expires_at=record.expires_at,
        is_expired=_is_expired(record),
    )


@app.delete("/api/urls/{short_code}", status_code=status.HTTP_204_NO_CONTENT, tags=["URLs"])
def delete_short_url(short_code: str, db: Session = Depends(get_db)):
    record = db.query(URLRecord).filter(URLRecord.short_code == short_code).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found")
    db.delete(record)
    db.commit()
    return None
