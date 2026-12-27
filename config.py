import os
from datetime import timedelta


def _environment_flag(name, default):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    DEBUG = _environment_flag("FLASK_DEBUG", False)
    SECRET_KEY = os.getenv("SECRET_KEY")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL")
    ANOMALY_MODEL_PATH = os.getenv("ANOMALY_MODEL_PATH")
    TESSERACT_CMD = os.getenv("TESSERACT_CMD") or (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.name == "nt"
        else None
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = _environment_flag("SESSION_COOKIE_SECURE", not DEBUG)
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600