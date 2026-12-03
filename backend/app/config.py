from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    llm_provider: str = "mock"

    gemini_api_key: str = ""
    # Comma-separated additional keys (different accounts/projects) — tried in order,
    # each one only on any error from the key before it.
    gemini_api_key_fallbacks: str = ""
    gemini_model: str = "gemini-3.6-flash"
    # Tried in order after gemini_model when it is overloaded (503); same free tier.
    gemini_fallback_models: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    # Tried first for short JSON jobs (reading a request, interpreting a message), then gemini_model.
    gemini_fast_models: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    # Hard cap on one LLM step across every key and model, then rule-based fallback.
    llm_time_budget_seconds: float = 45.0
    # Cap on one model attempt when lighter models are still queued behind it.
    llm_attempt_seconds: float = 12
    # After a failure, skip the LLM for this long so later requests don't wait again.
    llm_cooldown_seconds: float = 30.0
    # Short requests the rule-based parser reads completely skip the LLM.
    llm_rules_first: bool = True
    llm_rules_first_max_words: int = 30

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    openrouter_api_key: str = ""
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct"

    vendor_source: str = "listed"
    google_places_api_key: str = ""

    max_negotiation_rounds: int = 5
    ask_event_details: bool = True
    render_document_pdfs: bool = True

    pii_key: str = ""
    pii_key_file: str = ".secrets/pii.key"
    pii_db_path: str = "data/pii.sqlite3"
    pii_retention_days: int = 30
    output_dir: str = "output"
    persist_plans: bool = True
    # Retrieval (app/rag): ChromaDB with local embeddings, rebuilt when its source data changes.
    rag_enabled: bool = True
    chroma_dir: str = "chroma_db"
    plans_db_path: str = "data/plans.sqlite3"
    official_forms_dir: str = "data/forms"


settings = Settings()
