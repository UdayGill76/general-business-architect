import json
import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, TextStringObject

from app import store
from app.compliance.registry import load_registry
from app.documents.forms import fill_acroform, fill_form, read_acroform
from app.documents.pack import output_dir
from app.main import app
from app.models.schemas import Household, InviteMode, GuestTier
from app.pii.logmask import PiiMaskingFilter, mask_text
from app.pii.profile import ProfileValidationError, mask, validate_values
from app.pii.vault import get_vault
from tests.helpers import walk_to_approval

SMA_WEDDING = ("Wedding for 150 guests in Delhi on 2027-02-14, budget 60 lakh, alcohol will be served. "
               "Special Marriage Act.")
HMA_WEDDING = "Wedding for 150 guests in Delhi on 2027-02-14, budget 60 lakh. Hindu Marriage Act."

PROFILE = {
    "groom.full_name": "Arjun Mehta",
    "groom.father_name": "Rakesh Mehta",
    "groom.dob": "1997-05-20",
    "groom.occupation": "Engineer",
    "groom.present_address": "12 Lodhi Road, New Delhi",
    "groom.marital_status": "unmarried",
    "groom.residence_in_delhi": "3 years",
    "bride.full_name": "Simran Kaur",
    "bride.father_name": "Harjeet Singh",
    "bride.dob": "1998-11-02",
    "bride.occupation": "Architect",
    "bride.present_address": "7 Model Town, Delhi",
    "bride.marital_status": "unmarried",
    "bride.residence_in_delhi": "26 years",
    "groom.id_number": "ABCDE1234F",
    "application.date": "2026-12-20",
}


def _form(form_id):
    for jurisdiction in load_registry().values():
        for entry in jurisdiction.entries:
            for spec in entry.forms:
                if spec.id == form_id:
                    return spec
    raise KeyError(form_id)


def test_vault_encrypts_at_rest_and_round_trips():
    vault = get_vault()
    vault.put("r1", {"groom.id_number": "ABCDE1234F", "groom.full_name": "Arjun"})

    assert vault.get_all("r1") == {"groom.id_number": "ABCDE1234F", "groom.full_name": "Arjun"}
    for _, blob in vault.raw_rows("r1"):
        assert b"ABCDE1234F" not in blob and b"Arjun" not in blob
    vault.put("r1", {"groom.full_name": ""})
    assert "groom.full_name" not in vault.get_all("r1")


def test_retention_purges_data_and_generated_files():
    vault = get_vault()
    vault.put("old", {"groom.full_name": "X"})
    vault.set_retention("old", date(2026, 1, 1))
    (vault.output_dir / "old").mkdir(parents=True)
    (vault.output_dir / "old" / "sheet.md").write_text("X")

    assert vault.purge_expired(date(2026, 11, 15)) == ["old"]
    assert vault.get_all("old") == {}
    assert not (vault.output_dir / "old").exists()


def test_profile_validation_and_masking():
    with pytest.raises(ProfileValidationError, match="YYYY-MM-DD"):
        validate_values({"groom.dob": "20/05/1997"})
    with pytest.raises(ProfileValidationError, match="choose one of"):
        validate_values({"bride.marital_status": "single"})
    with pytest.raises(ProfileValidationError, match="Unknown field"):
        validate_values({"groom.aadhaar": "1"})

    assert mask("groom.id_number", "ABCDE1234F") == "••••••234F"
    assert mask("groom.dob", "1997-05-20") == "••••-••-20"
    assert mask("groom.full_name", "Arjun") == "Arjun"


def test_log_masking():
    assert mask_text("aadhaar 1234 5678 9012 pan ABCDE1234F phone 9876543210") == \
        "aadhaar [id-number] pan [pan] phone [phone]"
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "id %s", ("ABCDE1234F",), None)
    PiiMaskingFilter().filter(record)
    assert record.getMessage() == "id [pan]"


def test_golden_sma_notice_fill_reads_back_values():
    forms = fill_form(_form("dl.anx18_2"), PROFILE, {"date": "2027-02-14"})
    groom, bride = forms
    values = {f.label: f.value for f in groom.fields}

    assert values["Name with parentage"] == "Arjun Mehta, S/o Rakesh Mehta"
    assert values["Age"] == "29"
    assert values["Condition (Unmarried / Widower or Widow / Divorcee)"] == "unmarried"
    assert values["Length of residence in Delhi"] == "3 years"
    assert {f.label: f.value for f in bride.fields}["Name with parentage"] == "Simran Kaur, D/o Harjeet Singh"
    assert groom.missing == []


def test_golden_hma_affidavit_swaps_roles_and_reports_missing():
    husband, wife = fill_form(_form("dl.marraff"), PROFILE, {})
    h = {f.label: f.value for f in husband.fields}
    w = {f.label: f.value for f in wife.fields}

    assert h["I, (name)"] == "Arjun Mehta" and h["1. That I got married to Mr/Ms."] == "Simran Kaur"
    assert w["I, (name)"] == "Simran Kaur" and w["1. That I got married to Mr/Ms."] == "Arjun Mehta"
    assert "marriage.date" in husband.missing and "marriage.place" in husband.missing


def _fillable_pdf() -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(300, 200)
    field = DictionaryObject({
        NameObject("/FT"): NameObject("/Tx"),
        NameObject("/T"): TextStringObject("groom_name"),
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/Rect"): ArrayObject([FloatObject(10), FloatObject(10), FloatObject(200), FloatObject(30)]),
        NameObject("/V"): TextStringObject(""),
    })
    ref = writer._add_object(field)
    page[NameObject("/Annots")] = ArrayObject([ref])
    writer._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([ref])})
    from io import BytesIO

    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def test_golden_type_a_fill_then_read_back():
    filled = fill_acroform(_fillable_pdf(), {"groom_name": "Arjun Mehta"})
    assert read_acroform(filled)["groom_name"] == "Arjun Mehta"


def test_type_a_fill_rejects_non_fillable_pdf():
    from io import BytesIO

    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    out = BytesIO()
    writer.write(out)
    with pytest.raises(ValueError, match="no fillable"):
        fill_acroform(out.getvalue(), {"x": "y"})


def test_requirements_ask_only_for_applicable_forms_progressively():
    state = store.create_plan(SMA_WEDDING)
    req = store.document_requirements(state["request_id"])

    assert [f["form_id"] for f in req["forms"]] == ["dl.anx18_2"]
    paths = {q["path"] for q in req["questions"]}
    assert "groom.full_name" in paths and "officer.full_name" not in paths
    assert "host.full_name" in paths

    req = store.save_profile(state["request_id"], PROFILE)
    remaining = {q["path"] for q in req["questions"]}
    assert "groom.full_name" not in remaining
    assert req["profile"]["groom.id_number"] == "••••••234F"
    assert req["delete_after"] == "2027-03-16"


def test_hma_requirements_include_officer_certificate():
    state = store.create_plan(HMA_WEDDING)
    req = store.document_requirements(state["request_id"])
    assert [f["form_id"] for f in req["forms"]] == ["dl.anx16", "dl.marraff", "dl.idcert"]
    assert "officer.full_name" in {q["path"] for q in req["questions"]}


def test_documents_generated_on_approval_with_filled_forms_and_sheets():
    state = store.create_plan(SMA_WEDDING)
    store.set_guests(state["request_id"], [
        Household(id="h1", name="Sharma", tier=GuestTier.T2, members=4, elder=True, out_of_town=True, arrival="Train 13 Feb"),
        Household(id="h2", name="Team", tier=GuestTier.T4, members=6, invite_mode=InviteMode.DIGITAL),
    ])
    store.save_profile(state["request_id"], PROFILE)
    state = walk_to_approval(store.get_plan(state["request_id"]))
    state = store.approve_plan(state["request_id"])

    target = output_dir(state["request_id"])
    names = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
    assert {"01_proposal.md", "02_cost_breakdown.md", "03_roadmap.md", "04_compliance.md", "06_guest_list.csv",
            "07_point_persons.md", "08_hospitality_desk.md", "09_menu_signage.html", "11_vendor_checklist.md",
            "12_thank_you_templates.md", "05_permits/README.md", "05_permits/attachments_checklist.md"} <= names
    notices = sorted(target.glob("05_permits/form_dl_anx18_2_*"))
    assert len(notices) == 2
    notice = "".join(p.read_text(encoding="utf-8") for p in notices)
    assert "Arjun Mehta, S/o Rakesh Mehta" in notice and "not legal advice" in notice
    assert "https://revenue.delhi.gov.in/sites/default/files/revenue/cic/anx18_2.pdf" in notice
    assert any(n.startswith("05_permits/portal_p_10") for n in names)
    roadmap = (target / "03_roadmap.md").read_text(encoding="utf-8")
    assert "2026-12-31" in roadmap and "2026-12-16 to 2026-12-31" in roadmap
    assert "**not assigned**" in (target / "07_point_persons.md").read_text(encoding="utf-8")
    assert "10_rwa_neighbour_notice.md" not in names


def test_rwa_notice_only_for_functions_at_home():
    state = store.create_plan("Birthday party for 40 guests at home in Delhi on 2027-01-10, budget 5 lakh, DJ and a tent")
    store.save_profile(state["request_id"], {"host.full_name": "Neha Gupta", "rwa.name": "Green Park RWA"})
    state = walk_to_approval(store.get_plan(state["request_id"]))
    state = store.approve_plan(state["request_id"])
    letter = (output_dir(state["request_id"]) / "10_rwa_neighbour_notice.md").read_text(encoding="utf-8")

    assert "Green Park RWA" in letter and "Neha Gupta" in letter and "tent/pandal" in letter


def test_pii_is_never_sent_to_the_llm(monkeypatch):
    from app.llm import provider as provider_module

    captured = []

    class Spy(provider_module._JSONChatLLMProvider):
        def _chat(self, system_prompt, user_prompt, json_mode=True):
            captured.append(user_prompt)
            return "narrative"

    state = store.create_plan(SMA_WEDDING)
    store.save_profile(state["request_id"], PROFILE)
    state = walk_to_approval(store.get_plan(state["request_id"]))
    monkeypatch.setattr(provider_module, "get_llm_provider", lambda: Spy())
    store.approve_plan(state["request_id"])

    assert captured
    blob = json.dumps(captured)
    for value in ("Arjun Mehta", "ABCDE1234F", "1997-05-20", "Lodhi Road"):
        assert value not in blob


def test_document_endpoints_and_profile_delete():
    client = TestClient(app)
    created = client.post("/api/requests", json={"request_text": SMA_WEDDING}).json()
    rid = created["request_id"]
    assert client.post(f"/api/requests/{rid}/profile", json={"values": {"groom.dob": "bad"}}).status_code == 422
    assert client.post(f"/api/requests/{rid}/documents").status_code == 409

    state = walk_to_approval(store.get_plan(rid))
    body = client.post(f"/api/requests/{rid}/approve").json()
    assert "03_roadmap.md" in body["documents"]
    doc = client.get(f"/api/requests/{rid}/documents/file", params={"name": "03_roadmap.md"})
    assert doc.status_code == 200 and "Execution roadmap" in doc.text
    assert client.get(f"/api/requests/{rid}/documents/file", params={"name": "../../etc/passwd"}).status_code == 404
    archive = client.get(f"/api/requests/{rid}/documents.zip")
    assert archive.status_code == 200 and archive.content[:2] == b"PK"

    assert client.delete(f"/api/requests/{rid}/profile").status_code == 204
    assert client.get(f"/api/requests/{rid}").json()["documents"] == []
