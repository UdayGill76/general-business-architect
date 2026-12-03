from app.core.financial_validator import validate_budget
from app.models.schemas import ProposalLineItem, VendorCategory


def _item(category: VendorCategory, subtotal: float, vendor_id: str = "x") -> ProposalLineItem:
    return ProposalLineItem(
        category=category,
        vendor_id=vendor_id,
        vendor_name="Test Vendor",
        unit_cost=subtotal,
        pricing_unit="flat",
        quantity=1,
        subtotal=subtotal,
    )


def test_within_budget_is_approved():
    items = [_item(VendorCategory.VENUE, 100_000), _item(VendorCategory.CATERING, 50_000)]
    result = validate_budget(items, budget=200_000)

    assert result.within_budget is True
    assert result.total_cost == 150_000
    assert result.overage == 0.0


def test_over_budget_is_rejected_with_overage():
    items = [_item(VendorCategory.VENUE, 150_000), _item(VendorCategory.CATERING, 100_000)]
    result = validate_budget(items, budget=200_000)

    assert result.within_budget is False
    assert result.total_cost == 250_000
    assert result.overage == 50_000


def test_exactly_at_budget_is_approved():
    items = [_item(VendorCategory.VENUE, 200_000)]
    result = validate_budget(items, budget=200_000)

    assert result.within_budget is True
    assert result.overage == 0.0


def test_identifies_costliest_category():
    items = [
        _item(VendorCategory.VENUE, 300_000),
        _item(VendorCategory.CATERING, 50_000),
        _item(VendorCategory.DECOR, 10_000),
    ]
    result = validate_budget(items, budget=200_000)

    assert result.costliest_category == "venue"
    assert result.category_subtotals["venue"] == 300_000


def test_no_line_items():
    result = validate_budget([], budget=100_000)

    assert result.within_budget is True
    assert result.total_cost == 0.0
    assert result.costliest_category is None


def test_multiple_items_same_category_are_summed():
    items = [
        _item(VendorCategory.CATERING, 40_000, vendor_id="a"),
        _item(VendorCategory.CATERING, 10_000, vendor_id="b"),
    ]
    result = validate_budget(items, budget=100_000)

    assert result.category_subtotals["catering"] == 50_000
