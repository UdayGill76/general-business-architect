"""The shape of an answer to a question typed in the chat. Every answer says which agent
gave it and where it came from, so a reader can tell a figure from the plan, a vendor's
own page, a GBA estimate, a permit rule and general guidance apart."""

from typing import Literal, Optional

from pydantic import BaseModel, Field

SourceKind = Literal["plan", "vendor_page", "estimate", "permits", "price_data", "guest_list", "guidance", "help"]
Group = Literal["plan", "vendor", "quantities", "permits", "timing", "savings", "compare", "guests", "weather",
                "etiquette", "help"]

SOURCE_LABELS = {
    "plan": "From your plan",
    "vendor_page": "From the vendor's own page",
    "estimate": "GBA estimate, worked out from the assumptions shown",
    "permits": "From GBA's permit rules",
    "price_data": "From listed prices GBA collected",
    "guest_list": "From your guest list",
    "guidance": "General guidance, not checked against a source",
    "help": "How GBA works",
}


class AnswerRow(BaseModel):
    label: str
    value: str
    note: Optional[str] = None


class AnswerAssumption(BaseModel):
    """One input a calculator used. The card lets the reader change it and recompute."""

    key: str
    label: str
    value: float
    unit: str = ""
    min: float = 0
    max: float = 100000
    step: float = 1


class AnswerAction(BaseModel):
    """A follow-up the answer can start. Changes still go through the normal flow
    (Logistics offers options, Financial checks them), never straight into the plan."""

    kind: Literal["message", "change_category", "open_tab", "approve"]
    label: str
    message: Optional[str] = None
    category: Optional[str] = None
    tab: Optional[str] = None


class Answer(BaseModel):
    question: str
    group: Group
    agent: str
    text: str
    source_kind: SourceKind
    source_label: str = ""
    source_url: Optional[str] = None
    checked_on: Optional[str] = None
    rows: list[AnswerRow] = Field(default_factory=list)
    assumptions: list[AnswerAssumption] = Field(default_factory=list)
    calculator: Optional[str] = None
    actions: list[AnswerAction] = Field(default_factory=list)
    used_llm: bool = False

    def model_post_init(self, _context) -> None:
        if not self.source_label:
            self.source_label = SOURCE_LABELS[self.source_kind]
