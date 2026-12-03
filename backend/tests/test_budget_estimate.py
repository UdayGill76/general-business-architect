from app.agents.logistics import BUDGET_TIERS, estimate_starting_budget, shift_tier


def test_estimate_scales_with_guest_count():
    small = estimate_starting_budget(guest_count=20, city="Patiala")
    large = estimate_starting_budget(guest_count=200, city="Patiala")
    assert large > small


def test_estimate_tiers_are_non_decreasing():
    amounts = [estimate_starting_budget(guest_count=50, city="Patiala", tier=t) for t in BUDGET_TIERS]
    assert amounts[0] <= amounts[1] <= amounts[2]


def test_estimate_falls_back_gracefully_for_an_unrecognized_city():
    # vendor_service.get_candidates falls back to the full pool when a city filter
    # would empty it out entirely — the estimate should still be a real positive
    # number, not zero or an error.
    amount = estimate_starting_budget(guest_count=50, city="Nowhereville")
    assert amount > 0


def test_shift_tier_moves_up_and_down_and_clamps_at_the_ends():
    assert shift_tier("mid", "raise") == "premium"
    assert shift_tier("mid", "lower") == "budget"
    assert shift_tier("premium", "raise") == "premium"
    assert shift_tier("budget", "lower") == "budget"
