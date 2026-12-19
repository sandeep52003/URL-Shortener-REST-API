from datetime import datetime, timezone
import secrets
import string
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, HttpUrl, field_validator
from sqlalchemy import Column, DateTime, Integer, String, create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

DATABASE_URL = "sqlite:///./shortener.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
)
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


def generate_code(length: int = 7) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class ShortenRequest(BaseModel):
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
        if value <= datetime.now(timezone.utc):
            raise ValueError("expires_at must be a future date and time")
        return value

    @field_validator("custom_code")
    @classmethod
    def validate_custom_code(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not (3 <= len(cleaned) <= 32):
            raise ValueError("custom_code must be between 3 and 32 characters")
        if not all(ch.isalnum() or ch in {"-", "_"} for ch in cleaned):
            raise ValueError("custom_code can only contain letters, numbers, hyphens, and underscores")
        return cleaned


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
    title="URL Shortener REST API",
    description="A clean REST API for shortening URLs, redirecting, and tracking click analytics.",
    version="1.0.0",
)


def _is_expired(record: URLRecord) -> bool:
    if record.expires_at is None:
        return False
    exp = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= exp


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}


@app.post("/api/shorten", response_model=ShortenResponse, status_code=status.HTTP_201_CREATED, tags=["URLs"])
def create_short_url(payload: ShortenRequest, request: Request, db: Session = Depends(get_db)):
    if payload.custom_code:
        existing = db.query(URLRecord).filter(URLRecord.short_code == payload.custom_code).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Short code '{payload.custom_code}' is already in use",
            )
        code = payload.custom_code
    else:
        while True:
            code = generate_code()
            if not db.query(URLRecord).filter(URLRecord.short_code == code).first():
                break

    record = URLRecord(
        short_code=code,
        original_url=str(payload.url),
        expires_at=payload.expires_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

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
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found")
    if _is_expired(record):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Short URL has expired")

    record.clicks += 1
    db.commit()
    return RedirectResponse(url=record.original_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@app.get("/api/stats/{short_code}", response_model=StatsResponse, tags=["Analytics"])
def get_url_stats(short_code: str, db: Session = Depends(get_db)):
    record = db.query(URLRecord).filter(URLRecord.short_code == short_code).first()
    if not record:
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
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short URL not found")

    db.delete(record)
    db.commit()
    return None
