from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.schemas import Conflict, EventType, SourceCitation, VenueType


class Condition(BaseModel):
    all: Optional[list["Condition"]] = None
    any: Optional[list["Condition"]] = None
    fact: Optional[str] = None
    eq: Optional[object] = None
    is_in: Optional[list[object]] = Field(default=None, alias="in")
    not_in: Optional[list[object]] = None
    contains_any: Optional[list[str]] = None
    not_empty: Optional[bool] = None

    model_config = {"populate_by_name": True}

    def facts(self) -> set[str]:
        found = {self.fact} if self.fact else set()
        for child in (self.all or []) + (self.any or []):
            found |= child.facts()
        return found


class FeeCandidate(BaseModel):
    amount: float
    source: SourceCitation


class VenueFee(BaseModel):
    venue_types: list[VenueType]
    amount: float


class AttendanceBand(BaseModel):
    max_attendance: Optional[int] = None
    amounts: list[float]


class SeasonalFee(BaseModel):
    from_md: str
    to_md: str
    amount: float


class FeeRule(BaseModel):
    basis: Literal["per_event", "per_function"] = "per_event"
    reserve: Literal["mandatory", "optional", "none"] = "none"
    amount: Optional[float] = None
    candidates: list[FeeCandidate] = Field(default_factory=list)
    by_venue_type: list[VenueFee] = Field(default_factory=list)
    default_amount: Optional[float] = None
    attendance_bands: list[AttendanceBand] = Field(default_factory=list)
    applies_to_venue_types: list[VenueType] = Field(default_factory=list)
    seasonal: list[SeasonalFee] = Field(default_factory=list)
    source: Optional[SourceCitation] = None
    estimate: bool = False
    no_cost: bool = False
    over_max_per_person: Optional[float] = None
    note: Optional[str] = None

    def has_amount(self) -> bool:
        return bool(self.amount is not None or self.candidates or self.by_venue_type or self.attendance_bands
                    or self.seasonal or self.default_amount is not None)


class LeadTime(BaseModel):
    days_before: Optional[int] = None
    recommended_days_before: Optional[int] = None
    after_event: bool = False
    note: Optional[str] = None




class FormField(BaseModel):
    label: str
    source: str
    optional: bool = False
    note: Optional[str] = None


class FormRole(BaseModel):
    self_role: str = Field(alias="self")
    spouse_role: str = Field(alias="spouse")
    title: str

    model_config = {"populate_by_name": True}


class FormSpec(BaseModel):
    id: str
    title: str
    url: str
    format: Literal["A", "B", "C"]
    fillable: bool = False
    read_on: str
    roles: list[FormRole] = Field(default_factory=list)
    fields: list[FormField]
    instructions: list[str] = Field(default_factory=list)


class RegistryEntry(BaseModel):
    id: str
    name: str
    purpose: str
    authority: str
    event_types: list[EventType]
    scope: Literal["event", "function"] = "event"
    outcome: Literal["permit", "checklist", "advisory"] = "permit"
    trigger: Condition
    exempt_if_venue_holds: list[str] = Field(default_factory=list)
    exemption_note: Optional[str] = None
    avoidable_by: Optional[str] = None
    fee: FeeRule = Field(default_factory=FeeRule)
    lead_time: LeadTime = Field(default_factory=LeadTime)
    format: Literal["A", "B", "C", "checklist", "unknown"]
    official_url: Optional[str] = None
    required_fields: list[str] = Field(default_factory=list)
    attachments: list[str] = Field(default_factory=list)
    forms: list[FormSpec] = Field(default_factory=list)
    status: Literal["verified", "conflict", "unverified"]
    verified_on: Optional[str] = None
    review_after: Optional[str] = None
    conflicts: list[Conflict] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    sources: list[SourceCitation] = Field(default_factory=list)


class Jurisdiction(BaseModel):
    code: str
    name: str
    # The state name (as resolve_place spells it) this file covers, for state-level registries.
    state: Optional[str] = None
    # Generic entries this file replaces. None means it replaces all of them (Delhi, Chandigarh and
    # Punjab are fully researched); a list means the other generic entries still apply in that state.
    replaces_generic: Optional[list[str]] = None
    note: Optional[str] = None
    cities: list[str] = Field(default_factory=list)
    entries: list[RegistryEntry] = Field(default_factory=list)
