"""Rupee amounts in the proposal read the Indian way (₹4,05,000), whoever wrote them."""

from app.money import inr, tidy_rupees


def test_indian_grouping_without_paise():
    assert inr(405000) == "₹4,05,000"
    assert inr(12000000) == "₹1,20,00,000"
    assert inr(840) == "₹840"
    assert inr(-35500) == "-₹35,500"
    assert inr(1349.6) == "₹1,350"


def test_llm_amounts_in_other_styles_are_rewritten():
    text = "Venue (₹405,000.0) and a buffer of INR 120,000.00 within Rs. 1,200,000; budget 12 lakh, ₹2.5 lakh decor."
    assert tidy_rupees(text) == "Venue (₹4,05,000) and a buffer of ₹1,20,000 within ₹12,00,000; budget 12 lakh, ₹2.5 lakh decor."
