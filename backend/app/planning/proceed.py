"""Recognises a message that accepts the plan as it is ("looks good", "nothing anymore
proceed", "oh then its cool bro"), typed while the plan waits for approval.

Deterministic on purpose: such a message is not a change request, and a model asked
"which category does this change?" can only answer badly. Accepting is not approving:
GBA replies with an Approve button and the person still presses it (the human-approval
checkpoint in the SRS stays explicit)."""

import re

_ACCEPT = [
    r"\bproceed\b", r"\bgo ahead\b", r"\bgo for it\b", r"\bapprove\b", r"\bconfirm(?:ed)?\b", r"\bfinali[sz]e\b",
    r"\blooks? (?:good|great|fine|perfect|ok(?:ay)?)\b", r"\bsounds? (?:good|great|fine)\b", r"\ball good\b",
    r"\ball set\b", r"\b(?:it'?s|its|that'?s|thats) (?:fine|cool|ok(?:ay)?|good|great|perfect|alright)\b",
    r"\bcool\b", r"\bfine\b", r"\bperfect\b", r"\bgreat\b", r"\bok(?:ay)?\b", r"\balright\b", r"\blgtm\b",
    r"\bno (?:more |further |other )?changes?\b", r"\bnothing (?:anymore|else|more|to change)\b", r"^\s*nothing\b", r"\bthat works\b",
    r"\bdone\b", r"\byes\b", r"\byep\b", r"\byeah\b", r"\bsure\b", r"\blet'?s go\b", r"\bkeep it\b",
    r"\bhappy with (?:it|this|the plan)\b", r"\bthat'?s it\b",
]
# Anything that asks for a change, or negates the acceptance, means it is not acceptance.
_CHANGE = [
    r"\bchange\b", r"\bswap\b", r"\breplace\b", r"\bdifferent\b", r"\binstead\b", r"\bcheaper\b", r"\bpricier\b",
    r"\bremove\b", r"\badd\b", r"\bmore\b(?! *(?:changes?|to change))", r"\bless\b", r"\bincrease\b", r"\breduce\b",
    r"\bnot (?:fine|good|happy|ok(?:ay)?|great|cool|sure)\b", r"\bdon'?t like\b", r"\bdo not like\b", r"\bbut\b",
    r"\bhate\b", r"\bwrong\b", r"\bredo\b", r"\bstart over\b", r"\?",
]


def wants_to_proceed(message: str) -> bool:
    lower = message.lower().strip()
    if not lower or len(lower.split()) > 14:
        return False
    if any(re.search(p, lower) for p in _CHANGE):
        return False
    return any(re.search(p, lower) for p in _ACCEPT)
