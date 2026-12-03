import pytest

from app.config import settings


@pytest.fixture(autouse=True)
def force_mock_llm_provider():
    """Design requirement: budget validation (and the rest of this suite) must be
    deterministic and testable in isolation from any LLM call. Settings reads
    backend/.env unconditionally, so a developer's real LLM_PROVIDER (needed to run
    the app against Gemini/Groq/OpenRouter) would otherwise leak into test runs and
    make them flaky/non-deterministic. Force mock mode for the duration of the suite
    regardless of what's configured locally, then restore it."""
    original = settings.llm_provider
    original_details = settings.ask_event_details
    original_vendor_source = settings.vendor_source
    original_rag = settings.rag_enabled
    settings.vendor_source = "mock"
    settings.rag_enabled = False
    settings.llm_provider = "mock"
    settings.ask_event_details = False
    original_pdfs = settings.render_document_pdfs
    settings.render_document_pdfs = False
    yield
    settings.render_document_pdfs = original_pdfs
    settings.llm_provider = original
    settings.ask_event_details = original_details
    settings.vendor_source = original_vendor_source
    settings.rag_enabled = original_rag


@pytest.fixture(autouse=True)
def isolated_private_storage(tmp_path):
    from cryptography.fernet import Fernet

    from app.pii.vault import PiiVault, set_vault

    original_output = settings.output_dir
    original_plans_db = settings.plans_db_path
    settings.output_dir = str(tmp_path / "output")
    settings.plans_db_path = str(tmp_path / "plans.sqlite3")
    set_vault(PiiVault(db_path=tmp_path / "pii.sqlite3", key=Fernet.generate_key(), output_dir=tmp_path / "output"))
    yield
    set_vault(None)
    settings.output_dir = original_output
    settings.plans_db_path = original_plans_db


@pytest.fixture(autouse=True)
def offline_official_forms(monkeypatch, tmp_path):
    from pathlib import Path

    from app.documents import official

    fixtures = Path(__file__).parent / "fixtures" / "forms"
    names = {"anx16.pdf": "dl.anx16", "marraff.pdf": "dl.marraff",
             "identificationcertificate.pdf": "dl.idcert", "anx18_2.pdf": "dl.anx18_2"}

    def fixture_fetch(url):
        return (fixtures / f"{names[url.rsplit('/', 1)[1]]}.pdf").read_bytes()

    original_dir = settings.official_forms_dir
    settings.official_forms_dir = str(tmp_path / "official_forms")
    monkeypatch.setattr(official.fill_official, "__defaults__", (None, fixture_fetch))
    yield
    settings.official_forms_dir = original_dir
