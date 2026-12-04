from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class VendorCategory(str, Enum):
    VENUE = "venue"
    CATERING = "catering"
    DECOR = "decor"
    ENTERTAINMENT = "entertainment"
    PHOTOGRAPHY = "photography"
    AV_SOUND = "av_sound"
    CAKE = "cake"
    PANDIT = "pandit"
    SECURITY = "security"
    PRINTING = "printing"


class EventType(str, Enum):
    WEDDING = "wedding"
    CORPORATE = "corporate"
    PRIVATE_PARTY = "private_party"
    OTHER = "other"


class VenueType(str, Enum):
    HOTEL = "hotel"
    BANQUET_HALL = "banquet_hall"
    FARMHOUSE = "farmhouse"
    RESIDENCE = "residence"
    OPEN_GROUND = "open_ground"
    COMMUNITY_CENTRE = "community_centre"
    OTHER = "other"


class LineItemKind(str, Enum):
    VENDOR = "vendor"
    COMPLIANCE = "compliance"
    GIFTING = "gifting"
    HOSPITALITY = "hospitality"
    BUFFER = "buffer"


class FundingParty(str, Enum):
    BRIDE_FAMILY = "bride_family"
    GROOM_FAMILY = "groom_family"
    SHARED = "shared"
    HOST = "host"


class MusicKind(str, Enum):
    DJ = "dj"
    LIVE_BAND = "live_band"
    RECORDED = "recorded"


class EventFunction(BaseModel):
    id: str
    name: str
    date: Optional[str] = None
    venue_type: Optional[VenueType] = None
    guest_count: Optional[int] = None
    serves_alcohol: Optional[bool] = None
    music: list[MusicKind] = Field(default_factory=list)
    public_road_procession: Optional[bool] = None
    temporary_structure: Optional[bool] = None
    generator: Optional[bool] = None
    drone: Optional[bool] = None
    ticketed: Optional[bool] = None
    funded_by: FundingParty = FundingParty.HOST


class MarriageAct(str, Enum):
    HINDU = "hindu"
    SPECIAL = "special"
    ANAND = "anand"
    OTHER = "other"


class Vendor(BaseModel):
    """A candidate venue/caterer/vendor. Sourced from the mock catalog today;
    the same shape is what a real Google Places-backed source would need to fill in
    (see app/data/vendor_service.py)."""

    id: str
    name: str
    category: VendorCategory
    city: str
    rating: float = Field(ge=0, le=5)
    tags: list[str] = Field(default_factory=list)

    # Pricing basis differs by category: venues are typically flat-fee, catering/decor
    # are typically per-guest. unit_cost is interpreted together with pricing_unit.
    unit_cost: float
    pricing_unit: str  # "flat" | "per_guest"
    capacity: Optional[int] = None  # relevant for venues only
    venue_type: Optional[VenueType] = None
    licences: list[str] = Field(default_factory=list)

    # Where the price came from. "listed": the vendor's own published price, with its
    # source and the date it was read. "range": no price found for this vendor, so only
    # a cited low-high range is known and unit_cost is its midpoint, which is what the
    # plan uses; the range is shown alongside it. "mock": the demo catalog.
    price_basis: Literal["listed", "range", "mock"] = "mock"
    unit_cost_low: Optional[float] = None
    unit_cost_high: Optional[float] = None
    price_note: Optional[str] = None
    price_source: Optional[str] = None
    price_source_url: Optional[str] = None
    price_checked_on: Optional[str] = None
    # A per-plate banquet price that already covers food, so catering is not bought separately.
    includes_catering: bool = False
    non_veg_unit_cost: Optional[float] = None
    state: Optional[str] = None

    def cost_for(self, guest_count: int) -> float:
        if self.pricing_unit == "per_guest":
            return round(self.unit_cost * guest_count, 2)
        return round(self.unit_cost, 2)

    def cost_range_for(self, guest_count: int) -> tuple[float, float]:
        low = self.unit_cost_low if self.unit_cost_low is not None else self.unit_cost
        high = self.unit_cost_high if self.unit_cost_high is not None else self.unit_cost
        factor = guest_count if self.pricing_unit == "per_guest" else 1
        return round(low * factor, 2), round(high * factor, 2)


class TaskSpec(BaseModel):
    """Structured task spec the Orchestrator extracts from the raw natural-language
    request. This is the contract every downstream agent operates against."""

    raw_request: str
    occasion: str = "event"
    event_type: EventType = EventType.OTHER
    # Which vendor template applies (app/planning/templates.py EventKind); event_type
    # above stays the compliance family.
    event_kind: str = "other"
    guest_count: int = 100
    budget: float
    currency: str = "INR"
    city: Optional[str] = None
    state: Optional[str] = None
    city_tier: Optional[int] = Field(default=None, ge=1, le=3)
    date: Optional[str] = None
    venue_type: Optional[VenueType] = None
    marriage_act: Optional[MarriageAct] = None
    buffer_pct: float = Field(default=0.10, ge=0.10, le=0.15)
    preferences: list[str] = Field(default_factory=list)
    # Services the client already has ("venue": "Thapar University") or doesn't want
    # ("decor": "not needed"); Logistics skips them. See app/planning/provided.py.
    provided: dict[str, str] = Field(default_factory=dict)
    functions: list[EventFunction] = Field(default_factory=list)

    @model_validator(mode="after")
    def _ensure_at_least_one_function(self) -> "TaskSpec":
        if not self.functions:
            self.functions = [main_function(self.occasion, self.date, self.venue_type, self.guest_count)]
        return self


def main_function(occasion: str, date: Optional[str], venue_type: Optional[VenueType], guest_count: int, **facts) -> EventFunction:
    return EventFunction(id="main", name=occasion, date=date, venue_type=venue_type, guest_count=guest_count, **facts)


class ProposalLineItem(BaseModel):
    kind: LineItemKind = LineItemKind.VENDOR
    category: Optional[VendorCategory] = None
    vendor_id: Optional[str] = None
    vendor_name: Optional[str] = None
    label: Optional[str] = None
    unit_cost: float
    pricing_unit: str
    quantity: int
    subtotal: float
    negotiable: bool = True
    function_id: Optional[str] = None
    funded_by: Optional[FundingParty] = None
    source_ref: Optional[str] = None
    price_basis: Optional[str] = None
    subtotal_low: Optional[float] = None
    subtotal_high: Optional[float] = None
    price_note: Optional[str] = None
    price_source_url: Optional[str] = None
    includes_catering: bool = False

    @property
    def low(self) -> float:
        return self.subtotal if self.subtotal_low is None else self.subtotal_low

    @property
    def high(self) -> float:
        return self.subtotal if self.subtotal_high is None else self.subtotal_high

    @model_validator(mode="after")
    def _vendor_items_need_vendor_fields(self) -> "ProposalLineItem":
        if self.kind == LineItemKind.VENDOR and (self.category is None or self.vendor_id is None or self.vendor_name is None):
            raise ValueError("vendor line items require category, vendor_id and vendor_name")
        if self.kind != LineItemKind.VENDOR and not self.label:
            raise ValueError("non-vendor line items require a label")
        return self

    @property
    def is_vendor(self) -> bool:
        return self.kind == LineItemKind.VENDOR

    @property
    def display_name(self) -> str:
        return self.vendor_name if self.is_vendor else self.label

    @property
    def group_key(self) -> str:
        return self.category.value if self.is_vendor else self.kind.value


class GuestSide(str, Enum):
    BRIDE = "bride"
    GROOM = "groom"
    HOST = "host"
    SHARED = "shared"


class GuestTier(str, Enum):
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    T4 = "T4"


class InviteMode(str, Enum):
    IN_PERSON = "in_person"
    DIGITAL = "digital"


class DietaryCounts(BaseModel):
    veg: int = Field(default=0, ge=0)
    jain: int = Field(default=0, ge=0)
    halal: int = Field(default=0, ge=0)
    non_veg: int = Field(default=0, ge=0)
    non_alcoholic: int = Field(default=0, ge=0)


class Household(BaseModel):
    id: str
    name: str
    salutation: Optional[str] = None
    salutation_hi: Optional[str] = None
    side: GuestSide = GuestSide.HOST
    tier: GuestTier = GuestTier.T3
    members: int = Field(default=1, ge=1)
    functions: list[str] = Field(default_factory=list)
    invite_mode: InviteMode = InviteMode.IN_PERSON
    dietary: DietaryCounts = Field(default_factory=DietaryCounts)
    vip: bool = False
    elder: bool = False
    point_person: Optional[str] = None
    out_of_town: bool = False
    arrival: Optional[str] = None

    def invited_to(self, function_id: str) -> bool:
        return not self.functions or function_id in self.functions


class GiftItem(BaseModel):
    key: str
    label: str
    unit_cost: float = Field(ge=0)
    per: Literal["household", "attendee"] = "household"
    estimate: bool = True


class ShagunEntry(BaseModel):
    recipient: str
    amount: float = Field(ge=0)
    funded_by: FundingParty = FundingParty.HOST


class GiftPlan(BaseModel):
    catalog: dict[str, GiftItem] = Field(default_factory=dict)
    tier_items: dict[GuestTier, list[str]] = Field(default_factory=dict)
    return_gift_item: Optional[str] = None
    return_gift_functions: list[str] = Field(default_factory=list)
    shagun: list[ShagunEntry] = Field(default_factory=list)


class CardLanguage(str, Enum):
    ENGLISH = "en"
    HINDI = "hi"
    BILINGUAL = "bilingual"


class CardHost(str, Enum):
    BRIDE = "bride"
    GROOM = "groom"
    BOTH = "both"


class CardFunctionDetail(BaseModel):
    date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: Optional[str] = None
    name_hi: Optional[str] = None
    venue: Optional[str] = None
    note: Optional[str] = None


class CardDetails(BaseModel):
    template_id: str = "marigold"
    language: CardLanguage = CardLanguage.BILINGUAL
    hosted_by: CardHost = CardHost.BRIDE
    # Weddings name the couple; every other event names itself (title) and its host.
    # Which of the two is required is checked per event kind in app/cards/service.validate.
    bride_name: Optional[str] = Field(default=None, max_length=60)
    groom_name: Optional[str] = Field(default=None, max_length=60)
    title: Optional[str] = Field(default=None, max_length=90)
    title_hi: Optional[str] = Field(default=None, max_length=90)
    host_line: Optional[str] = Field(default=None, max_length=120)
    featuring: Optional[str] = Field(default=None, max_length=90)
    tagline: Optional[str] = Field(default=None, max_length=120)
    highlights: Optional[str] = Field(default=None, max_length=200)
    bride_name_hi: Optional[str] = Field(default=None, max_length=60)
    groom_name_hi: Optional[str] = Field(default=None, max_length=60)
    bride_parents: Optional[str] = Field(default=None, max_length=120)
    groom_parents: Optional[str] = Field(default=None, max_length=120)
    bride_parents_hi: Optional[str] = Field(default=None, max_length=120)
    groom_parents_hi: Optional[str] = Field(default=None, max_length=120)
    invocation: Optional[str] = Field(default=None, max_length=80)
    venue_name: Optional[str] = Field(default=None, max_length=120)
    venue_address: Optional[str] = Field(default=None, max_length=200)
    rsvp: Optional[str] = Field(default=None, max_length=120)
    functions: dict[str, CardFunctionDetail] = Field(default_factory=dict)


class CardState(BaseModel):
    details: CardDetails
    approved: bool = False
    approved_at: Optional[str] = None
    files: list[str] = Field(default_factory=list)


class CardTemplateInfo(BaseModel):
    id: str
    name: str
    style: str
    description: str
    kinds: list[str] = Field(default_factory=list)
    palette: list[str]


class ComplianceStatus(str, Enum):
    REQUIRED = "required"
    EXEMPT = "exempt"
    UNDETERMINED = "undetermined"
    ADVISORY = "advisory"


class SourceCitation(BaseModel):
    title: str
    url: str
    official: bool = True
    page_updated: Optional[str] = None


class ConflictingValue(BaseModel):
    value: str
    source: SourceCitation


class Conflict(BaseModel):
    field: str
    values: list[ConflictingValue]
    contact: str


class ComplianceItem(BaseModel):
    entry_id: str
    name: str
    purpose: str
    authority: str
    jurisdiction: str
    function_id: Optional[str] = None
    function_name: Optional[str] = None
    status: ComplianceStatus
    reason: str
    verification: str
    registry_status: str = "verified"
    verified_on: Optional[str] = None
    review_after: Optional[str] = None
    stale: bool = False
    fee_low: Optional[float] = None
    fee_high: Optional[float] = None
    fee_reserved: float = 0.0
    fee_reserve_kind: str = "none"
    fee_basis: str = "official"
    no_cost: bool = False
    fee_note: Optional[str] = None
    deadline: Optional[str] = None
    lead_time_note: Optional[str] = None
    format: str
    official_url: Optional[str] = None
    attachments: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)
    conflicts: list[Conflict] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    avoidable_by: Optional[str] = None
    sources: list[SourceCitation] = Field(default_factory=list)


class ComplianceQuestion(BaseModel):
    fact: str
    question: str
    assumed: Optional[str] = None
    kind: Literal["boolean", "choice", "multi", "date"] = "boolean"
    choices: list[str] = Field(default_factory=list)


class NotNeededPermit(BaseModel):
    """A permit GEP checked for this kind of event that the plan, as described, does not
    need, with what keeps it that way. Listed in the permit pack so a pack with nothing
    to file still shows what was checked."""

    name: str
    authority: str
    jurisdiction: str
    avoided_by: Optional[str] = None


class ComplianceReport(BaseModel):
    jurisdiction: Optional[str] = None
    jurisdiction_name: Optional[str] = None
    coverage_note: Optional[str] = None
    items: list[ComplianceItem] = Field(default_factory=list)
    questions: list[ComplianceQuestion] = Field(default_factory=list)
    reserved_total: float = 0.0
    notice: str
    evaluated_on: str
    not_needed: list[NotNeededPermit] = Field(default_factory=list)


class Proposal(BaseModel):
    line_items: list[ProposalLineItem] = Field(default_factory=list)
    total_cost: float = 0.0
    total_low: Optional[float] = None
    total_high: Optional[float] = None
    high_end_over_budget: bool = False
    budget: float = 0.0
    within_budget: bool = False
    overage: float = 0.0


class CategoryOption(BaseModel):
    """One of the (up to 3) choices offered for a category during interactive
    selection — a vendor plus its templated, deterministic description (see
    app/llm/descriptions.py; never LLM-generated, so offering options never adds
    per-option latency)."""

    vendor: Vendor
    description: str


class PlanStatus(str, Enum):
    DRAFTING = "drafting"
    NEEDS_CLARIFICATION = "needs_clarification"
    NEEDS_DETAILS = "needs_details"
    CHOOSING_VENDOR = "choosing_vendor"
    NEGOTIATING = "negotiating"
    AWAITING_APPROVAL = "awaiting_approval"
    NEGOTIATION_FAILED = "negotiation_failed"
    APPROVED = "approved"
    FINALIZED = "finalized"
    REJECTED = "rejected"


class HistoryEvent(BaseModel):
    round: int
    actor: str  # "orchestrator" | "logistics" | "financial" | "documentation" | "user"
    message: str


class ProfileRequest(BaseModel):
    values: dict[str, str]


class EventDetailsRequest(BaseModel):
    answers: dict[str, bool | str | list[str]] = Field(default_factory=dict)
    guests_csv: Optional[str] = None
    # Several functions (Haldi, Sangeet, Wedding...; Day 1, Day 2): name, date, guest_count,
    # venue_type each. Left out, the event stays a single function.
    functions: Optional[list[dict]] = None


class GuestListRequest(BaseModel):
    households: list[Household]


class GuestCsvRequest(BaseModel):
    csv: str


class FunctionsRequest(BaseModel):
    functions: list[EventFunction] = Field(min_length=1)


class PlanRequest(BaseModel):
    request_text: str


class ClarificationReply(BaseModel):
    reply: str


class ChooseVendorRequest(BaseModel):
    category: str
    vendor_id: str
    # Book the same vendor for every other function still waiting on this category.
    apply_to_all: bool = False


class SkipCategoryRequest(BaseModel):
    category: str


class AdjustBudgetRequest(BaseModel):
    direction: Literal["raise", "lower"]


class ChangeCategoryRequest(BaseModel):
    """Reopens one already-decided category directly, bypassing message
    classification entirely — the awaiting-approval screen's per-line-item "Change"
    button. Zero ambiguity by construction: the button already knows exactly which
    category it means, so there's nothing to guess."""

    category: str


class ComposerMessageRequest(BaseModel):
    """A free-text message typed either mid-picker or while reviewing an
    awaiting-approval plan — interpreted by ComposerReply (see llm/provider.py) into
    a question, a change request, or (when it's genuinely unclear) a follow-up
    question of its own."""

    message: str


class PlanResponse(BaseModel):
    """API-facing view of a GBAState. Kept separate from GBAState (the internal
    LangGraph state dict) so the API contract is stable even if internal state grows."""

    request_id: str
    status: PlanStatus
    task_spec: Optional[TaskSpec] = None
    proposal: Optional[Proposal] = None
    negotiation_round: int = 0
    max_negotiation_rounds: int = 0
    financial_feedback: Optional[str] = None
    clarifying_question: Optional[str] = None
    missing_fields: list[str] = Field(default_factory=list)
    budget_suggestion: Optional[float] = None
    budget_suggestion_tier: Optional[str] = None
    used_mock_llm: bool = False
    failure_reason: Optional[str] = None
    choosing_category: Optional[str] = None
    category_options: Optional[list[CategoryOption]] = None
    planned_categories: list[str] = Field(default_factory=list)
    # The stop on screen is priced for this many guests and days (a function's own guest
    # count; a photographer's day rate times the event's days).
    choosing_guests: Optional[int] = None
    choosing_days: int = 1
    essential_categories: list[str] = Field(default_factory=list)
    final_document: Optional[str] = None
    compliance_report: Optional[ComplianceReport] = None
    guests: list[Household] = Field(default_factory=list)
    gift_plan: Optional[GiftPlan] = None
    family_totals: dict[str, float] = Field(default_factory=dict)
    documents: list[str] = Field(default_factory=list)
    documents_index: list[dict] = Field(default_factory=list)
    card: Optional[CardState] = None
    history: list[HistoryEvent] = Field(default_factory=list)
    # Set only for a "question" or "unclear" ComposerReply — a direct textual reply
    # to what the client just typed, with everything else in the plan completely
    # unchanged (no new line item, no status change). None whenever the message
    # actually did something (a category reopen, a fresh plan, an approval, etc.).
    assistant_reply: Optional[str] = None
    # Set when a chat message was a question answered by the question system (app/qa).
    answer: Optional[Any] = None
