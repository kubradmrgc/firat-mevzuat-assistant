from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore", env_ignore_empty=True)

    source_base_url: str = "https://mevzuat.firat.edu.tr"
    data_dir: Path = Path("data")
    request_delay_seconds: float = 0.3
    request_timeout_seconds: float = 120
    retry_backoff_seconds: float = 5
    tessdata_dir: Path = Path("tessdata")
    ocr_dpi: int = 300
    max_document_drop_ratio: float = 0.10
    version_decisions_path: Path = Path("config/version_decisions.json")

    def _resolve(self, path: Path) -> Path:
        return path if path.is_absolute() else PROJECT_ROOT / path

    @property
    def data_path(self) -> Path:
        return self._resolve(self.data_dir)

    @property
    def raw_path(self) -> Path:
        return self.data_path / "raw"

    @property
    def reports_path(self) -> Path:
        return self.data_path / "reports"

    @property
    def db_path(self) -> Path:
        return self.data_path / "registry.sqlite3"

    @property
    def tessdata_path(self) -> Path:
        return self._resolve(self.tessdata_dir)

    @property
    def decisions_path(self) -> Path:
        return self._resolve(self.version_decisions_path)
