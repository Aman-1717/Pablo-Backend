from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Peblo Mini Quiz Engine"
    database_url: str = "sqlite:///./peblo.db"
    llm_api_key: str | None = None
    llm_model: str = "gpt-4.1-mini"
    chunk_size_words: int = 120
    chunk_overlap_words: int = 24
    allow_fallback_generation: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
