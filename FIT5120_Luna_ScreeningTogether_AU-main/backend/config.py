from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Postgres connection address
    database_url: SecretStr

    # add api keys here
    # api_key_1: SecretStr
    # api_key_2: SecretStr
    # etc...

    gemini_api_key: SecretStr | None = None
    gemini_live_model: str = "gemini-3.8-live"
    gemini_live_voice: str = "Kore"
    groq_api_key: SecretStr | None = None
    groq_chat_model: str = "openai/gpt-oss-20b"

    support_chat_fallback_models: list[str] = ["groq/openai/gpt-oss-120b"]

    rag_pipeline_version: str = "v2-no-classifier"

    rag_embedding_model: str = (
        "gemini-embedding-001"
    )

    rag_embedding_dimensions: int = 768

    # Team-only RAG document upload endpoint.
    rag_admin_secret: SecretStr | None = None
    rag_upload_max_bytes: int = 15 * 1024 * 1024
    rag_upload_max_pages: int = 100
    rag_upload_max_chunks: int = 300

settings = Settings()
