"""Flask configuration loaded cleanly from environment variables."""
from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
load_dotenv(BACKEND_DIR / ".env")


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-insecure-change-in-production-ml10")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "dev-jwt-insecure-change-in-production-ml10")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.getenv("JWT_ACCESS_EXPIRES_HOURS", "8")))
    FLASK_ENV = os.getenv("FLASK_ENV", "development")

    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    DB_USER = os.getenv("DB_USER", "root")
    DB_PASSWORD = os.getenv("DB_PASSWORD", "")
    DB_NAME = os.getenv("DB_NAME", "workshop_machine_db")

    CORS_ORIGINS = [
        o.strip()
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
