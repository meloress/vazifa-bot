from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: str
    # Trello botniki bilan BIR XIL baza (Railway'dagi o'sha Postgres).
    database_url: str
    port: int = 8080
    miniapp_base_url: str = ""
    # Da'vo: dostavka vaqti Trello'dan (faqat O'QISH). Bo'sh bo'lsa — "noma'lum" (trello.py).
    trello_api_key: str = ""
    trello_token: str = ""
    trello_board_id: str = "607fc56f84fe7b68b0b4876f"  # "nazorat trello" (Trello botniki bilan bir xil)
    # Ish qoidalari (rad etish oynasi, muddat tugmalari, eslatmalar, statistika
    # vaqtlari) — bazada (`vazifa_settings`), Mini App → Sozlamalar. TZ.md §9.

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parent / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def async_database_url(self) -> str:
        return self.database_url.replace("postgresql://", "postgresql+asyncpg://", 1)


settings = Settings()
