"""Works out what kind of question a chat message is, so it can be answered from the
right source. Plain patterns first (no LLM call); only a message they cannot place goes
to the LLM for classification."""

import json
import re

from app.qa.calculators import CALCULATORS

GROUPS = ("plan", "vendor", "quantities", "permits", "timing", "savings", "compare", "guests", "weather",
          "etiquette", "help")

_QUESTION_START = re.compile(
    r"^\s*(how|what|whats|what's|which|who|whom|whose|when|where|why|is|are|am|was|were|do|does|did|can|could|"
    r"should|shall|will|would|may|might|has|have|had|tell me|explain|any idea|estimate|calculate|compare|"
    r"describe|list|summari[sz]e)\b", re.I)
# Phrases that ask for a different plan rather than information. They go to the existing
# change flow (Logistics offers new options, Financial checks them).
_CHANGE = re.compile(
    r"\b(show|give|find|get|offer|suggest|switch|swap|change|replace|remove|drop|add|use|book|lock|pick|choose)\b"
    r"[^?]*\b(cheaper|pricier|different|another|other|instead|better|more expensive|less expensive|options?|venue|"
    r"caterer|dj|photographer|decorator|vendor)\b|^\s*(cheaper|different|other|another)\b", re.I)
# "Can you show cheaper options?" is phrased as a question but asks for a change.
_POLITE_CHANGE = re.compile(r"^\s*(can|could|would|will)\s+(you|we|i)\s+(please\s+)?"
                            r"(show|give|find|get|swap|switch|change|replace|remove|drop|add|use|pick|suggest|"
                            r"recommend|offer|look for|see)\b", re.I)
# Asking for other options is a change, however it is phrased ("any cheaper ones?",
# "are there other decorators?"): Logistics re-offers the category, Financial checks it.
_WANTS_OPTIONS = re.compile(
    r"\b(cheaper|less expensive|lower[- ]priced|affordable|budget|pricier|more expensive|premium|better|different|"
    r"other|another|more)\s+(options?|ones?|choices?|venues?|caterers?|decorators?|djs?|bands?|photographers?|"
    r"vendors?|places?|halls?)\b", re.I)
_WHAT_IF = re.compile(r"\bwhat if\b|\bif (we|i) (drop|remove|skip|cut|add|had|have|invite|go)\b", re.I)


def looks_like_question(message: str) -> bool:
    text = message.strip()
    if not text:
        return False
    if _WHAT_IF.search(text):
        return True
    if _POLITE_CHANGE.search(text) or _WANTS_OPTIONS.search(text):
        return False
    if _CHANGE.search(text) and not text.endswith("?"):
        return False
    return text.endswith("?") or bool(_QUESTION_START.search(text))


_HELP = re.compile(r"\bhow (do|can) i\b.*\b(change|approve|download|upload|add|delete|rename|start|open|find|export|"
                   r"edit|undo|share|print)\b|\bwhere (are|is|do i find) (my|the)\b|\bhow does (gba|gep)\b|\bwhat does\b.*"
                   r"\b(mean|do)\b|\bwhat is (the )?(running total|buffer|contingency|ticket)\b", re.I)
_QUANTITY = re.compile(r"\bhow (much|many)\b|\bquantit|\benough\b|\bkgs?\b|\blitres?\b|\bbottles?\b|"
                       r"\bwhat size\b|\bhow big\b", re.I)
_VENDOR_FACT = re.compile(r"\b(indoor|outdoor|lawn|terrace|rooftop|parking|valet|rooms?|ac|air[- ]?condition|"
                          r"capacity|accommodat|allow(ed|s)?|permit(ted|s)? outside|outside (catering|dj|decor|alcohol)|"
                          r"in-?house|menu|jain|non[- ]?veg|includes?|included|video|album|drone|pool|wheelchair|"
                          r"changing room|bridal room|spaces?|halls?|floors?|lift|elevator)\b", re.I)
_VENDOR_WORD = re.compile(r"\b(venue|hall|banquet|hotel|resort|lawn|farm|caterer|catering|photographer|photography|"
                          r"decorator|decor|dj|band|it|they|this place|that place)\b", re.I)
_PERMIT = re.compile(r"\b(licen[cs]es?|permits?|permissions?|nocs?|legal|legally|police|registration|register|fine|"
                     r"allowed (by law|after)|after 10|10 ?pm|loudspeaker|fire safety|fssai|copyright|ppl|iprs)\b", re.I)
_SAVINGS = re.compile(r"\b(save|saving|savings|cut costs?|reduce (the )?(cost|budget|spend)|lower (the )?cost|"
                      r"cheaper (if|to|on)|weekday|off[- ]season|discount|bargain|negotiat)\b", re.I)
_COMPARE = re.compile(r"\b(compare|comparison|fair price|too (high|expensive|much)|overpriced|reasonable|good price|"
                      r"worth it|value for money|versus|vs\.?|which (one|is) (better|cheaper)|is .* (expensive|cheap))\b",
                      re.I)
_TIMING = re.compile(r"\b(when should|how early|how long before|book by|deadline|timeline|schedule|order of|"
                     r"how long (does|do|will)|run of show|itinerary|auspicious|muhurat|muhurtham|shubh|panchang|"
                     r"how many (days|weeks|months) before)\b", re.I)
_WEATHER = re.compile(r"\b(weather|rain|rains|monsoon|hot|heat|cold|winter|summer|temperature|season|climate|"
                      r"humid|fog)\b", re.I)
_GUESTS = re.compile(r"\b(guest list|out[- ]of[- ]town|households?|seat(ing)? (plan|the families)|which side|"
                     r"bride'?s side|groom'?s side|how many (guests|people) (are|from|on)|jain guests|"
                     r"vegetarian guests|non[- ]veg guests|vip)\b", re.I)
_PLAN = re.compile(r"\b(total|budget|spent|left|remaining|biggest|largest|most expensive|cost of|my plan|"
                   r"breakdown|what if|without the|drop the|if (we|i) (drop|remove|skip)|guests? (go|goes) up|"
                   r"if .* guests)\b", re.I)
_WHY = re.compile(r"\bwhy\b.*\b(skip|skipped|not|no|missing|left out|removed|chosen|picked|included|excluded|"
                  r"cost|costs|so (high|much|expensive)|buffer)\b", re.I)
_ETIQUETTE = re.compile(r"\b(shagun|custom|customs|tradition|traditional|etiquette|who pays|usually pay|"
                        r"samagri|rituals?|vidhi|dress code|what to wear|how much to give|gift amount|"
                        r"order of (functions|ceremonies)|pheras?|varmala|haldi|mehendi|sangeet)\b", re.I)


def calculator_for(message: str) -> str | None:
    lower = message.lower()
    best, hits = None, 0
    for calc in CALCULATORS.values():
        n = sum(1 for k in calc.keywords if re.search(rf"\b{re.escape(k)}\b", lower))
        if n > hits:
            best, hits = calc.id, n
    return best


def route(message: str, vendor_named: bool = False) -> str | None:
    """The group for a message by pattern, or None when no pattern is sure."""
    if _HELP.search(message):
        return "help"
    if _QUANTITY.search(message) and calculator_for(message):
        return "quantities"
    if _VENDOR_FACT.search(message) and not _PERMIT.search(message) and (
            vendor_named or _VENDOR_WORD.search(message) or re.search(r"\bis there\b|\bdo(es)? (it|they) have\b", message, re.I)):
        return "vendor"
    if _PERMIT.search(message):
        return "permits"
    if _SAVINGS.search(message):
        return "savings"
    if _COMPARE.search(message):
        return "compare"
    if _TIMING.search(message):
        return "timing"
    if _WEATHER.search(message):
        return "weather"
    if _GUESTS.search(message):
        return "guests"
    if _PLAN.search(message) or _WHY.search(message):
        return "plan"
    if _ETIQUETTE.search(message):
        return "etiquette"
    if calculator_for(message) and re.search(r"\b(need|order|arrange|get|buy)\b", message, re.I):
        return "quantities"
    if vendor_named:
        return "vendor"
    return None


CLASSIFY_PROMPT = (
    "You sort questions asked while planning an event in India. Reply with JSON only: "
    '{"group": one of ' + json.dumps(list(GROUPS)) + ', "calculator": one of '
    + json.dumps(list(CALCULATORS)) + ' or null}. '
    "plan = about this plan's costs or totals; vendor = facts about a named or chosen vendor (spaces, policies, "
    "menu, what is included); quantities = how much or how many of something to arrange; permits = licences and "
    "legal rules; timing = when to book or schedule, auspicious dates; savings = how to spend less; compare = whether "
    "a price is fair or which option is better; guests = about the guest list; weather = climate or season; "
    "etiquette = customs, rituals and who pays; help = how to use this app. Choose calculator only for quantities."
)


def classify_with_llm(message: str, provider) -> tuple[str | None, str | None]:
    raw = provider.complete(CLASSIFY_PROMPT, message, json_mode=True)
    if not raw:
        return None, None
    try:
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip()).strip())
    except (ValueError, TypeError):
        return None, None
    group = data.get("group") if data.get("group") in GROUPS else None
    calc = data.get("calculator") if data.get("calculator") in CALCULATORS else None
    return group, calc
