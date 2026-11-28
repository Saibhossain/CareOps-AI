"""Application configuration loaded from environment variables."""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CareOps AI"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Security & upload controls
    api_auth_token: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    max_upload_size_mb: int = 25
    max_pdf_pages: int = 1200
    max_image_pixels: int = 40_000_000
    max_excel_sheets: int = 50
    max_excel_rows_per_sheet: int = 50_000
    data_retention_days: int = 90

    # Database
    database_url: str = "sqlite:///./data/careops.db"

    # Background queue
    queue_backend: str = "local"  # "local" or "celery"
    redis_url: str = "redis://redis:6379/0"
    max_job_retries: int = 3
    worker_concurrency: int = 2

    # Storage
    storage_backend: str = "local"
    storage_dir: str = "./data/storage"

    # OCR
    ocr_engine: str = "rapidocr"  # "rapidocr" or "tesseract"
    ocr_render_dpi: int = 200
    ocr_min_digital_text_chars: int = 40
    ocr_low_confidence_threshold: float = 0.70

    # AI Extraction
    extraction_provider: str = "auto"  # "auto", "openai", "gemini", "ollama", "heuristic"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_embedding_model: str = "text-embedding-3-small"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1:8b"
    llm_timeout_seconds: int = 45

    # Financial validation
    rounding_tolerance: Decimal = Field(default=Decimal("0.01"))

    # Schema / prompt versions for provenance
    schema_version: str = "invoice_v1.0"
    prompt_version: str = "careops_extract_v1.0"
    parser_version: str = "parsers_v1.0"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def storage_path(self) -> Path:
        p = Path(self.storage_dir).resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def rounding_tolerance_decimal(self) -> Decimal:
        return self.rounding_tolerance


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
