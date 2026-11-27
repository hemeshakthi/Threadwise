import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Base workspace directory (repository root)
REPO_ROOT = Path(__file__).resolve().parent.parent.parent

class Settings(BaseSettings):
    APP_NAME: str = "Project Memory — Team Intelligence Platform"
    APP_ENV: str = "development"
    DEBUG: bool = True
    PORT: int = 8000
    HOST: str = "127.0.0.1"

    # Storage paths
    DATA_DIR: Path = REPO_ROOT / "data" / "storage"
    DATABASE_PATH: Path = REPO_ROOT / "data" / "storage" / "project_memory.db"
    
    # Ingestion & security constraints
    MAX_UPLOAD_SIZE_MB: int = 50
    MAX_ZIP_UNCOMPRESSED_MB: int = 200
    MAX_ZIP_FILES: int = 100
    MAX_ZIP_COMPRESSION_RATIO: int = 100
    MAX_PDF_PAGES: int = 500
    MAX_XLSX_ROWS: int = 50000
    EMBEDDING_BATCH_SIZE: int = 512
    PROVIDER_TIMEOUT_SEC: float = 12.0
    PROVIDER_MAX_RETRIES: int = 3
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_RPM: int = 300
    APP_AUTH_TOKEN: str | None = None  # Optional bearer auth when exposed beyond localhost
    SUPPORTED_EXTENSIONS: list[str] = [
        ".txt", ".zip", ".pdf", ".docx", ".pptx", ".xlsx", ".csv", ".md", ".markdown",
        ".json", ".png", ".jpg", ".jpeg", ".webp",
        ".mp3", ".wav", ".m4a", ".ogg", ".mp4", ".webm",
    ]
    
    # Optional LLM, OCR/Vision, Transcription & Embedding settings
    GEMINI_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None
    OCR_ENGINE: str = "auto"  # auto | none | tesseract | rapidocr | gemini | openai
    TRANSCRIPTION_PROVIDER: str = "auto"  # auto | none | faster_whisper | whisper | openai | gemini
    EMBEDDING_PROVIDER: str = "local_subword"  # local_subword | local_transformer | gemini | openai
    EMBEDDING_MODEL: str = "local-subword-hinglish-v1"
    EMBEDDING_DIM: int = 256
    
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    def init_storage(self):
        """Ensures that local storage directories exist."""
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        (self.DATA_DIR / "workspaces").mkdir(parents=True, exist_ok=True)

settings = Settings()
settings.init_storage()
