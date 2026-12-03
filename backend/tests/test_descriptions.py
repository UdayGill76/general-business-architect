from app.llm.descriptions import describe_vendor
from app.models.schemas import Vendor


def test_describes_a_flat_fee_venue_with_capacity():
    vendor = Vendor(
        id="v-1", name="Test Hall", category="venue", city="Patiala",
        rating=4.6, tags=["indoor", "luxury"], unit_cost=350000, pricing_unit="flat", capacity=500,
    )
    desc = describe_vendor(vendor)
    assert "4.6★" in desc
    assert "indoor, luxury" in desc
    assert "seats up to 500" in desc
    assert "₹3,50,000 flat" in desc


def test_describes_a_per_guest_vendor_without_capacity():
    vendor = Vendor(
        id="c-1", name="Test Caterers", category="catering", city="Delhi",
        rating=4.0, tags=["vegetarian"], unit_cost=550, pricing_unit="per_guest",
    )
    desc = describe_vendor(vendor)
    assert "4.0★" in desc
    assert "vegetarian" in desc
    assert "seats up to" not in desc
    assert "₹550/guest" in desc


def test_handles_a_vendor_with_no_tags():
    vendor = Vendor(
        id="p-1", name="Test Photography", category="photography", city="Any",
        rating=3.8, tags=[], unit_cost=18000, pricing_unit="flat",
    )
    desc = describe_vendor(vendor)
    assert "3.8★" in desc
    assert "₹18,000 flat" in desc
