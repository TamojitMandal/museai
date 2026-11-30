from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "MUSEAI"
    database_url: str = "sqlite:///./museai.db"
    jwt_secret: str = "museai-development-secret-change-before-production-2026"
    jwt_algorithm: str = "HS256"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


settings = Settings()
