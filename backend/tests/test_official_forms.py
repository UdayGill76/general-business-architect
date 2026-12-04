from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader

from app import store
from app.compliance.registry import load_registry
from app.config import settings
from app.documents import official
from app.documents.official import OfficialFormError, fill_official, official_pdf
from app.documents.pack import output_dir
from app.rendering.browser import BrowserSession
from tests.helpers import walk_to_approval

FIXTURES = Path(__file__).parent / "fixtures" / "forms"
FILE_TO_ID = {"anx16.pdf": "dl.anx16", "marraff.pdf": "dl.marraff",
              "identificationcertificate.pdf": "dl.idcert", "anx18_2.pdf": "dl.anx18_2"}

PROFILE = {
    "groom.full_name": "Arjun Mehta", "groom.father_name": "Rakesh Mehta", "groom.dob": "1997-05-20",
    "groom.occupation": "Engineer", "groom.present_address": "12, Lodhi Road, New Delhi 110003",
    "groom.marital_status": "unmarried", "groom.residence_in_delhi": "3 years",
    "bride.full_name": "Simran Kaur", "bride.father_name": "Harjeet Singh", "bride.dob": "1998-11-02",
    "bride.occupation": "Architect", "bride.present_address": "7, Model Town, Delhi 110009",
    "bride.marital_status": "divorcee", "bride.residence_in_delhi": "26 years",
    "marriage.date": "2027-02-14", "marriage.place": "Aravalli Farmhouse, New Delhi", "marriage.relation_before": "None",
    "application.station": "New Delhi", "application.date": "2027-02-20",
    "officer.full_name": "Dr. Meena Arora", "officer.address": "C-14, Pandara Road, New Delhi",
    "officer.designation": "Deputy Secretary", "officer.years_known": "10", "officer.phone": "011-23380000",
}


def fixture_fetch(url: str) -> bytes:
    return (FIXTURES / f"{FILE_TO_ID[url.rsplit('/', 1)[1]]}.pdf").read_bytes()


@pytest.fixture(autouse=True)
def form_cache(tmp_path):
    original = settings.official_forms_dir
    settings.official_forms_dir = str(tmp_path / "forms")
    yield
    settings.official_forms_dir = original


def _spec(form_id):
    return next(f for j in load_registry().values() for e in j.entries for f in e.forms if f.id == form_id)


def _text(pdf: bytes) -> str:
    return "".join(p.extract_text() for p in PdfReader(BytesIO(pdf)).pages).replace(" ", "").replace("\n", "")


@pytest.mark.parametrize("form_id, role, expected", [
    ("dl.anx16", None, ["ArjunMehta", "RakeshMehta", "SimranKaur", "HarjeetSingh", "20-05-1997(age29)", "14-02-2027",
                         "AravalliFarmhouse", "divorcee", "NewDelhi", "20-02-2027"]),
    ("dl.marraff", ("bride", "groom"), ["SimranKaur", "HarjeetSingh", "ArjunMehta", "02-11-1998", "28"]),
    ("dl.idcert", None, ["Dr.MeenaArora", "DR.MEENAARORA", "DeputySecretary", "011-23380000", "14-02-2027"]),
    ("dl.anx18_2", None, ["ArjunMehta,S/oRakeshMehta", "SimranKaur,D/oHarjeetSingh", "Engineer", "26years",
                           "20th", "February", "2027"]),
])
def test_golden_official_fill_reads_back(form_id, role, expected):
    with BrowserSession() as session:
        pdf, thumb = fill_official(_spec(form_id), PROFILE, {"date": "2027-02-14"}, session, role, fetch=fixture_fetch)
    text = _text(pdf)
    for value in expected:
        assert value in text, (form_id, value)
    original = PdfReader(BytesIO(fixture_fetch(_spec(form_id).url)))
    filled = PdfReader(BytesIO(pdf))
    assert len(filled.pages) == len(original.pages)
    assert original.pages[0].extract_text()[:40] in filled.pages[0].extract_text()
    assert thumb[:8] == b"\x89PNG\r\n\x1a\n"


def test_downloads_are_cached_and_pinned():
    calls = []

    def counting_fetch(url):
        calls.append(url)
        return fixture_fetch(url)

    official_pdf(_spec("dl.marraff"), counting_fetch)
    official_pdf(_spec("dl.marraff"), counting_fetch)
    assert len(calls) == 1


def test_changed_official_form_is_refused():
    with pytest.raises(OfficialFormError, match="has changed since GEP mapped it"):
        official_pdf(_spec("dl.marraff"), lambda url: fixture_fetch(url) + b"%changed")


def test_download_failure_is_reported():
    def broken(url):
        raise ConnectionError("offline")

    with pytest.raises(OfficialFormError, match="could not be downloaded"):
        official_pdf(_spec("dl.idcert"), broken)


@pytest.fixture
def render_pdfs():
    settings.render_document_pdfs = True
    yield
    settings.render_document_pdfs = False


def test_pack_includes_filled_official_forms(render_pdfs, monkeypatch):
    monkeypatch.setattr(official, "_download", fixture_fetch)
    monkeypatch.setattr(official.fill_official, "__defaults__", (None, fixture_fetch))
    state = store.create_plan("Wedding for 120 guests in Delhi on 2027-02-14, budget 50 lakh. Hindu Marriage Act.")
    store.save_profile(state["request_id"], PROFILE)
    state = walk_to_approval(store.get_plan(state["request_id"]))
    store.approve_plan(state["request_id"])

    root = output_dir(state["request_id"]) / "05_permits"
    names = {p.name for p in root.iterdir()}
    assert {"official_form_dl_anx16.pdf", "official_form_dl_marraff_groom.pdf", "official_form_dl_marraff_bride.pdf",
            "official_form_dl_idcert.pdf"} <= names
    assert "ArjunMehta" in _text((root / "official_form_dl_anx16.pdf").read_bytes())
    files = {f["form_id"]: f["files"] for f in store.document_requirements(state["request_id"])["forms"]}
    assert files["dl.anx16"][0]["open"] == "05_permits/official_form_dl_anx16.pdf"
    assert files["dl.anx16"][0]["title"].startswith("Official form, filled")


def test_pack_falls_back_with_a_note_when_offline(render_pdfs, monkeypatch):
    def broken(url):
        raise ConnectionError("offline")

    monkeypatch.setattr(official.fill_official, "__defaults__", (None, broken))
    state = walk_to_approval(store.create_plan("Wedding for 120 guests in Delhi, budget 50 lakh. Special Marriage Act."))
    store.approve_plan(state["request_id"])
    root = output_dir(state["request_id"]) / "05_permits"
    assert "could not be downloaded" in (root / "official_forms_notes.md").read_text(encoding="utf-8")
    assert any(p.name.startswith("form_dl_anx18_2") for p in root.iterdir())
