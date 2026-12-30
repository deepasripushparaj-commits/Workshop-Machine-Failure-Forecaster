"""Flask configuration loaded cleanly from environment variables."""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")


def _parse_mysql_url() -> dict[str, str | int]:
    """Extract MySQL connection parts from MYSQL_URL or DATABASE_URL if provided."""
    raw = (os.getenv("MYSQL_URL") or os.getenv("DATABASE_URL") or "").strip()
    if not raw or not raw.lower().startswith(("mysql://", "mysql+pymysql://")):
        return {}
    parsed = urlparse(raw)
    out: dict[str, str | int] = {}
    if parsed.hostname:
        out["host"] = parsed.hostname
    if parsed.port:
        out["port"] = int(parsed.port)
    if parsed.username:
        out["user"] = unquote(parsed.username)
    if parsed.password is not None:
        out["password"] = unquote(parsed.password)
    if parsed.path and parsed.path.lstrip("/"):
        out["database"] = unquote(parsed.path.lstrip("/"))
    return out


_URL_DB = _parse_mysql_url()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-change-in-production-ml10")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-jwt-insecure-change-in-production-ml10")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.getenv("JWT_ACCESS_EXPIRES_HOURS", "8")))
    FLASK_ENV = os.getenv("FLASK_ENV", "development")

    DB_HOST = os.getenv("DB_HOST") or os.getenv("MYSQLHOST") or str(_URL_DB.get("host") or "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT") or os.getenv("MYSQLPORT") or _URL_DB.get("port") or 3306)
    DB_USER = os.getenv("DB_USER") or os.getenv("MYSQLUSER") or str(_URL_DB.get("user") or "root")
    DB_PASSWORD = (
        os.getenv("DB_PASSWORD")
        if os.getenv("DB_PASSWORD") is not None
        else (
            os.getenv("MYSQLPASSWORD")
            if os.getenv("MYSQLPASSWORD") is not None
            else str(_URL_DB.get("password") or "")
        )
    )
    DB_NAME = os.getenv("DB_NAME") or os.getenv("MYSQLDATABASE") or str(_URL_DB.get("database") or "workshop_machine_db")
    DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "10"))
    DB_SSL_CA = os.getenv("DB_SSL_CA", "").strip()

    CORS_ORIGINS = [
        o.strip().rstrip("/")
        for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
        if o.strip()
    ]

    REPORTS_DIR = PROJECT_ROOT / "reports" / "exports"
    MODELS_DIR = PROJECT_ROOT / "ml" / "models"
    ARTIFACTS_DIR = PROJECT_ROOT / "ml" / "artifacts"
    PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
    IMS_ARCHIVE_DIR = PROJECT_ROOT / "IMS"
    EXTRACTED_DIR = PROJECT_ROOT / "data" / "raw" / "ims_extracted"

    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_FROM = os.getenv("SMTP_FROM", "noreply@workshop-forecaster.local")
    RESET_TOKEN_TTL_MINUTES = int(os.getenv("RESET_TOKEN_TTL_MINUTES", "30"))
