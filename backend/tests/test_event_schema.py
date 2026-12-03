import json
from datetime import date

import pytest
from pydantic import ValidationError

from app.core.financial_validator import validate_budget
from app.llm.heuristics import event_type_for, parse_date, parse_task_spec_or_missing, parse_venue_type
from app.llm.provider import _JSONChatLLMProvider
from app.models.schemas import (
    EventFunction,
    EventType,
    LineItemKind,
    ProposalLineItem,
    TaskSpec,
    VendorCategory,
    VenueType,
)

TODAY = date(2026, 11, 15)


def _vendor(category: VendorCategory, subtotal: float) -> ProposalLineItem:
    return ProposalLineItem(
        category=category,
        vendor_id=f"{category.value}-1",
        vendor_name=f"{category.value} vendor",
        unit_cost=subtotal,
        pricing_unit="flat",
        quantity=1,
        subtotal=subtotal,
    )


def _fee(label: str, subtotal: float) -> ProposalLineItem:
    return ProposalLineItem(
        kind=LineItemKind.COMPLIANCE,
        label=label,
        unit_cost=subtotal,
        pricing_unit="flat",
        quantity=1,
        subtotal=subtotal,
        negotiable=False,
        source_ref="delhi.liquor.p10",
    )


def test_task_spec_without_functions_gets_one_main_function():
    spec = TaskSpec(raw_request="", occasion="wedding", guest_count=300, budget=1_000_000,
                    date="2026-12-12", venue_type=VenueType.FARMHOUSE)

    assert len(spec.functions) == 1
    main = spec.functions[0]
    assert main.id == "main"
    assert main.date == "2026-12-12"
    assert main.venue_type == VenueType.FARMHOUSE
    assert main.guest_count == 300


def test_task_spec_keeps_explicit_functions():
    functions = [EventFunction(id="sangeet", name="Sangeet"), EventFunction(id="pheras", name="Pheras")]
    spec = TaskSpec(raw_request="", budget=1, functions=functions)

    assert [f.id for f in spec.functions] == ["sangeet", "pheras"]


def test_vendor_line_item_requires_vendor_fields():
    with pytest.raises(ValidationError):
        ProposalLineItem(unit_cost=1, pricing_unit="flat", quantity=1, subtotal=1)


def test_non_vendor_line_item_requires_label():
    with pytest.raises(ValidationError):
        ProposalLineItem(kind=LineItemKind.COMPLIANCE, unit_cost=1, pricing_unit="flat", quantity=1, subtotal=1)


def test_line_item_display_and_grouping():
    vendor = _vendor(VendorCategory.VENUE, 100)
    fee = _fee("P-10 liquor permit", 15_000)

    assert vendor.display_name == "venue vendor"
    assert vendor.group_key == "venue"
    assert fee.display_name == "P-10 liquor permit"
    assert fee.group_key == "compliance"


def test_validator_splits_mandatory_and_flexible_totals():
    items = [_vendor(VendorCategory.VENUE, 200_000), _vendor(VendorCategory.CATERING, 100_000), _fee("P-10", 15_000)]
    result = validate_budget(items, budget=400_000)

    assert result.total_cost == 315_000
    assert result.mandatory_total == 15_000
    assert result.flexible_total == 300_000
    assert result.category_subtotals["compliance"] == 15_000


def test_costliest_category_ignores_mandatory_items():
    items = [_vendor(VendorCategory.CATERING, 50_000), _fee("Large mandatory fee", 500_000)]
    result = validate_budget(items, budget=100_000)

    assert result.within_budget is False
    assert result.costliest_category == "catering"


def test_costliest_category_is_none_when_only_mandatory_items():
    result = validate_budget([_fee("P-10", 15_000)], budget=10_000)

    assert result.costliest_category is None
    assert result.overage == 5_000


@pytest.mark.parametrize(
    "text, expected",
    [
        ("wedding on 2026-12-12", "2026-12-12"),
        ("wedding on 12/12/2026", "2026-12-12"),
        ("wedding on 12th December 2026", "2026-12-12"),
        ("wedding on December 12, 2026", "2026-12-12"),
        ("wedding on 12 Dec", "2026-12-12"),
        ("wedding on 3 March", "2027-03-03"),
        ("wedding on 31/02/2026", None),
        ("wedding for 300 guests, budget 20 lakh", None),
    ],
)
def test_parse_date(text, expected):
    assert parse_date(text, today=TODAY) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("at a farmhouse in Delhi", VenueType.FARMHOUSE),
        ("at the Taj hotel", VenueType.HOTEL),
        ("in a banquet hall", VenueType.BANQUET_HALL),
        ("at a marriage palace in Patiala", VenueType.BANQUET_HALL),
        ("party at home", VenueType.RESIDENCE),
        ("in the sector community centre", VenueType.COMMUNITY_CENTRE),
        ("somewhere nice", None),
    ],
)
def test_parse_venue_type(text, expected):
    assert parse_venue_type(text) == expected


@pytest.mark.parametrize(
    "occasion, expected",
    [
        ("wedding", EventType.WEDDING),
        ("sangeet", EventType.WEDDING),
        ("product launch", EventType.CORPORATE),
        ("corporate event", EventType.CORPORATE),
        ("birthday", EventType.PRIVATE_PARTY),
        ("party", EventType.PRIVATE_PARTY),
        ("festival", EventType.OTHER),
        (None, EventType.OTHER),
    ],
)
def test_event_type_for(occasion, expected):
    assert event_type_for(occasion) == expected


def test_mock_parse_fills_event_type_date_and_venue_type():
    spec, missing = parse_task_spec_or_missing(
        "Wedding for 300 guests at a farmhouse in Delhi on 2026-12-12, budget 25 lakh"
    )

    assert missing == []
    assert spec.event_type == EventType.WEDDING
    assert spec.date == "2026-12-12"
    assert spec.venue_type == VenueType.FARMHOUSE
    assert spec.functions[0].venue_type == VenueType.FARMHOUSE


class _CannedLLM(_JSONChatLLMProvider):
    def __init__(self, payload: dict):
        self.payload = payload

    def _chat(self, system_prompt: str, user_prompt: str) -> str:
        return json.dumps(self.payload)


def test_llm_parse_uses_valid_date_and_venue_type():
    provider = _CannedLLM({"occasion": "birthday", "guest_count": 50, "budget": 200000, "city": "Chandigarh",
                           "date": "2027-01-20", "venue_type": "residence", "preferences": []})
    spec = provider.parse_intent("birthday party").task_spec

    assert spec.event_type == EventType.PRIVATE_PARTY
    assert spec.date == "2027-01-20"
    assert spec.venue_type == VenueType.RESIDENCE


def test_llm_parse_discards_invalid_date_and_venue_type():
    provider = _CannedLLM({"occasion": "conference", "guest_count": 80, "budget": 500000,
                           "date": "next Friday", "venue_type": "spaceship", "preferences": []})
    spec = provider.parse_intent("conference for 80").task_spec

    assert spec.event_type == EventType.CORPORATE
    assert spec.date is None
    assert spec.venue_type is None
