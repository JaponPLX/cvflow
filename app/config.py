from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./cvflow.db"
    secret_key: str = "dev-secret-change-me"
    access_token_minutes: int = 60 * 8
    upload_dir: str = "./storage"
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    max_upload_mb: int = 10


settings = Settings()
