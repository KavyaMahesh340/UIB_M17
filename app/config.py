from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    supabase_url: str = ""
    supabase_key: str = ""
    supabase_storage_bucket: str = "m17-drawings"
    upload_to_supabase_storage: bool = False

    ocr_engine: str = "tesseract"
    ocr_languages: str = "en"
    ocr_use_gpu: bool = False
    tesseract_cmd: str = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    render_dpi: int = 300
    upload_dir: str = "uploads"
    default_tenant_id: str = "default"

    freecad_mcp_url: str = ""
    freecad_mcp_timeout_sec: float = 5.0
    freecad_allowed_workspaces: str = ""

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def is_supabase_configured(self) -> bool:
        return bool(
            self.supabase_url
            and self.supabase_key
            and "your-project-ref" not in self.supabase_url
            and "your-supabase" not in self.supabase_key
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
