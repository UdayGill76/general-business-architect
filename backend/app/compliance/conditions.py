from typing import Optional

from app.compliance.models import Condition

Tri = Optional[bool]


def _and(values: list[Tri]) -> Tri:
    if any(v is False for v in values):
        return False
    if any(v is None for v in values):
        return None
    return True


def _or(values: list[Tri]) -> Tri:
    if any(v is True for v in values):
        return True
    if any(v is None for v in values):
        return None
    return False


def _normalise(value):
    return value.value if hasattr(value, "value") else value


def evaluate(condition: Condition, facts: dict) -> Tri:
    if condition.all is not None:
        return _and([evaluate(c, facts) for c in condition.all])
    if condition.any is not None:
        return _or([evaluate(c, facts) for c in condition.any])
    if condition.fact is None:
        return True

    value = facts.get(condition.fact)
    if value is None:
        return None
    if isinstance(value, (list, tuple, set)):
        items = {_normalise(v) for v in value}
        if condition.not_empty is not None:
            return bool(items) == condition.not_empty
        if condition.contains_any is not None:
            return bool(items & set(condition.contains_any))
        return None

    value = _normalise(value)
    if condition.eq is not None:
        return value == condition.eq
    if condition.is_in is not None:
        return value in condition.is_in
    if condition.not_in is not None:
        return value not in condition.not_in
    return None
