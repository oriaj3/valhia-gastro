"""Configuración centralizada de valhia-comanda cargada desde .env."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Parámetros de configuración de la aplicación y servicios externos."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Aplicación y Seguridad
    APP_ENV: str = "development"
    APP_TIMEZONE: str = "Europe/Madrid"
    API_URL: str = "http://localhost:8000"
    DATABASE_URL: str = "sqlite:///data/comanda.db"
    MENU_FILE_PATH: str = "data/carta.md"
    ADMIN_DEFAULT_USER: str = "admin"
    ADMIN_DEFAULT_PASSWORD: str = "valhia-demo-2026"

    # Restaurante (Reglas de negocio)
    RESTAURANT_NAME: str = "Botánico"
    RESTAURANT_MAX_TABLES_PER_SLOT: int = 10
    BASE_PREP_MINUTES: int = 15
    MINUTES_PER_ACTIVE_ORDER: int = 4
    MINUTES_PER_ITEM: int = 2
    MAX_PREP_MINUTES: int = 60

    # Proveedor LLM (OpenRouter)
    LLM_BASE_URL: str = "https://openrouter.ai/api/v1"
    LLM_API_KEY: str = ""
    LLM_MODEL: str = "nvidia/nemotron-3.5-lightning:free"
    LLM_INSIGHTS_MODEL: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    LLM_FALLBACK_MODELS: str = "nvidia/nemotron-3.5-super-vl:free,baidu/ernie-5.5-flash-preview:free"
    OPENROUTER_SITE_URL: str = ""
    OPENROUTER_APP_NAME: str = "Valhia Comanda"

    # WhatsApp Cloud API
    WHATSAPP_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_VERIFY_TOKEN: str = "valhia_verify_token"

    # Telegram Bot API
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_WEBHOOK_SECRET: str = ""

    # Google Calendar
    GOOGLE_CALENDAR_ID: str = ""
    GOOGLE_SERVICE_ACCOUNT_JSON: str = ""

    @property
    def fallback_models_list(self) -> list[str]:
        """Devuelve la lista de modelos de respaldo configurados en LLM_FALLBACK_MODELS."""
        if not self.LLM_FALLBACK_MODELS:
            return []
        return [
            model.strip()
            for model in self.LLM_FALLBACK_MODELS.split(",")
            if model.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    """Devuelve la instancia cacheada de Settings."""
    return Settings()


settings = get_settings()
