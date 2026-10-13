from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./cvflow.db"
    secret_key: str = "dev-secret-change-me"
    access_token_minutes: int = 60 * 8
    upload_dir: str = "./storage"
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    ai_provider: str = "auto"
    max_upload_mb: int = 10
    # Configuración de Gmail / SMTP
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_name: str = "CVFlow Reclutamiento"
    smtp_from_email: str = ""


settings = Settings()
