from dataclasses import dataclass
from typing import Literal, Optional

Kind = Literal["text", "date", "choice"]

MARITAL_STATUS = ["unmarried", "widower", "widow", "divorcee"]
ID_TYPES = ["voter_id", "driving_licence", "passport", "pan"]


@dataclass(frozen=True)
class FieldSpec:
    path: str
    label: str
    kind: Kind = "text"
    sensitive: bool = False
    choices: Optional[tuple[str, ...]] = None


def _person(role: str, title: str, extra: bool = True) -> list[FieldSpec]:
    fields = [
        FieldSpec(f"{role}.full_name", f"{title}: full name"),
        FieldSpec(f"{role}.father_name", f"{title}: father's name"),
    ]
    if extra:
        fields += [
            FieldSpec(f"{role}.dob", f"{title}: date of birth (YYYY-MM-DD)", "date", True),
            FieldSpec(f"{role}.occupation", f"{title}: occupation"),
            FieldSpec(f"{role}.present_address", f"{title}: present address", sensitive=True),
            FieldSpec(f"{role}.permanent_address", f"{title}: permanent address", sensitive=True),
            FieldSpec(f"{role}.marital_status", f"{title}: marital status before this marriage", "choice", False, tuple(MARITAL_STATUS)),
            FieldSpec(f"{role}.residence_in_delhi", f"{title}: length of residence in Delhi"),
            FieldSpec(f"{role}.id_type", f"{title}: ID document type", "choice", False, tuple(ID_TYPES)),
            FieldSpec(f"{role}.id_number", f"{title}: ID document number", sensitive=True),
        ]
    return fields


PROFILE_FIELDS: list[FieldSpec] = [
    *_person("groom", "Groom / husband"),
    *_person("bride", "Bride / wife"),
    FieldSpec("marriage.date", "Date of the marriage ceremony (YYYY-MM-DD)", "date"),
    FieldSpec("marriage.place", "Place where the marriage was / will be solemnised"),
    FieldSpec("marriage.relation_before", "Relation between the parties before marriage (write 'None' if none)"),
    FieldSpec("marriage.guardian_consent", "Guardians' names and relationship, only if the form's guardian clause applies"),
    FieldSpec("application.station", "Station (place of signing)"),
    FieldSpec("application.date", "Date of signing (YYYY-MM-DD)", "date"),
    FieldSpec("officer.full_name", "Gazetted Officer: full name"),
    FieldSpec("officer.address", "Gazetted Officer: residential address", sensitive=True),
    FieldSpec("officer.designation", "Gazetted Officer: designation and office"),
    FieldSpec("officer.pay_scale", "Gazetted Officer: pay scale"),
    FieldSpec("officer.years_known", "Gazetted Officer: years they have known the couple"),
    FieldSpec("officer.pay_amount", "Gazetted Officer: pay (Rs.)"),
    FieldSpec("officer.phone", "Gazetted Officer: telephone number", sensitive=True),
    FieldSpec("officer.id_number", "Gazetted Officer: identity card / PAN number", sensitive=True),
    FieldSpec("officer.id_issued_by", "Gazetted Officer: identity card issued by"),
    FieldSpec("witness_1.full_name", "Witness 1: full name"),
    FieldSpec("witness_1.address", "Witness 1: address", sensitive=True),
    FieldSpec("witness_2.full_name", "Witness 2: full name"),
    FieldSpec("witness_2.address", "Witness 2: address", sensitive=True),
    FieldSpec("witness_3.full_name", "Witness 3: full name"),
    FieldSpec("witness_3.address", "Witness 3: address", sensitive=True),
    FieldSpec("host.full_name", "Host / applicant: full name"),
    FieldSpec("host.phone", "Host / applicant: phone", sensitive=True),
    FieldSpec("host.address", "Host / applicant: address", sensitive=True),
    FieldSpec("venue.address", "Venue address"),
    FieldSpec("rwa.name", "Name of your RWA / society"),
]

FIELDS_BY_PATH = {f.path: f for f in PROFILE_FIELDS}


class ProfileValidationError(ValueError):
    pass


def validate_values(values: dict[str, str]) -> dict[str, str]:
    from datetime import date

    clean = {}
    for path, raw in values.items():
        spec = FIELDS_BY_PATH.get(path)
        if spec is None:
            raise ProfileValidationError(f"Unknown field {path!r}.")
        value = (raw or "").strip()
        if not value:
            clean[path] = ""
            continue
        if spec.kind == "date":
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ProfileValidationError(f"{spec.label}: use the format YYYY-MM-DD.")
        if spec.kind == "choice" and value not in (spec.choices or ()):
            raise ProfileValidationError(f"{spec.label}: choose one of {', '.join(spec.choices or ())}.")
        if path.endswith("id_number") and len(value) > 40:
            raise ProfileValidationError(f"{spec.label}: too long.")
        clean[path] = value
    return clean


def mask(path: str, value: str) -> str:
    if not value:
        return ""
    spec = FIELDS_BY_PATH.get(path)
    if spec is None or not spec.sensitive:
        return value
    if path.endswith("id_number") or path.endswith("phone"):
        return "•" * max(0, len(value) - 4) + value[-4:]
    if spec.kind == "date":
        return "••••-••-" + value[-2:]
    return value[:1] + "•" * min(12, max(3, len(value) - 1))
