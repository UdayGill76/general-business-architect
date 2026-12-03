"""Rupee amounts as people in India write them: ₹4,05,000 (lakh grouping, no paise)."""

import re


def inr(amount: float) -> str:
    sign = "-" if amount < 0 else ""
    digits = f"{abs(round(amount)):d}"
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        head = ",".join(re.findall(r"\d{1,2}(?=(?:\d{2})*$)", head))
        digits = f"{head},{tail}"
    return f"{sign}₹{digits}"


# "₹405,000.0", "INR 1,200,000.00", "Rs. 840.0", "₹ 120000": any rupee amount an LLM
# wrote in another style, so it can be rewritten in the one above.
_AMOUNT = re.compile(r"(?:₹|\bINR|\bRs\.?)\s?(\d[\d,]*(?:\.\d+)?)(?![\d,]*\s?(?:lakh|crore|k\b))", re.I)


def tidy_rupees(text: str) -> str:
    def fix(m: re.Match) -> str:
        try:
            return inr(float(m.group(1).replace(",", "")))
        except ValueError:
            return m.group(0)

    return _AMOUNT.sub(fix, text)
