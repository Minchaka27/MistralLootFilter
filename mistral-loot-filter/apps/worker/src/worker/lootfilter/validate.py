"""Deterministic validation of a filter: syntax, then the high-value invariant.

The invariant the product promises: every high-value item keeps an explicit
``Show`` rule that wins over any ``Hide`` rule matching it. Because the game
applies the first matching block, a ``Show`` placed above a ``Hide`` protects
the item; this module checks exactly that, conservatively.
"""

from .models import Action, Condition, FilterPlan, FilterRule, PriceInfo, ValidationIssue
from .syntax import ACTION_KEYS, CONDITION_FIELDS, RARITIES, parse_filter, render_plan


def validate_filter_text(text: str) -> list[ValidationIssue]:
    """Syntax-level validation of raw filter text."""
    issues: list[ValidationIssue] = []
    if not text.strip():
        return [ValidationIssue(severity="error", message="empty filter")]
    plan, notes = parse_filter(text)
    for note in notes:
        issues.append(ValidationIssue(severity="error", message=note))
    if not plan.rules:
        issues.append(ValidationIssue(severity="error", message="no Show/Hide block found"))
    for index, rule in enumerate(plan.rules):
        issues.extend(_validate_rule(rule, index))
    return issues


def _validate_rule(rule: FilterRule, index: int) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not rule.conditions:
        issues.append(
            ValidationIssue(
                severity="warning" if rule.effect == "Show" else "error",
                message=f"{rule.effect} block with no condition "
                + ("(shows everything)" if rule.effect == "Show" else "(hides everything)"),
                rule_index=index,
            )
        )
    for condition in rule.conditions:
        if condition.field not in CONDITION_FIELDS:
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=f"unknown condition field {condition.field!r}",
                    rule_index=index,
                )
            )
            continue
        if CONDITION_FIELDS[condition.field] == "string" and condition.op not in ("==", "!="):
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=(
                        f"operator {condition.op!r} is not valid on the string field "
                        f"{condition.field!r} (use == or !=)"
                    ),
                    rule_index=index,
                )
            )
        if condition.field == "Rarity" and condition.value not in RARITIES:
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=f"unknown rarity {condition.value!r}",
                    rule_index=index,
                )
            )
    for action in rule.actions:
        issues.extend(_validate_action(action, index))
    return issues


def _validate_action(action: Action, index: int) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    shape = ACTION_KEYS.get(action.key)
    if shape is None:
        return [
            ValidationIssue(
                severity="error", message=f"unknown action {action.key!r}", rule_index=index
            )
        ]
    if action.key.endswith("Color"):
        values = [p for p in action.params if isinstance(p, (int, float))]
        if not 3 <= len(values) <= 4 or any(not 0 <= v <= 255 for v in values):
            issues.append(
                ValidationIssue(
                    severity="error",
                    message=f"{action.key} expects 3 or 4 channels in 0-255",
                    rule_index=index,
                )
            )
    elif action.key == "SetFontSize":
        size = action.params[0] if action.params else None
        if not isinstance(size, (int, float)) or not 18 <= size <= 45:
            issues.append(
                ValidationIssue(
                    severity="error",
                    message="SetFontSize expects a size in 18-45",
                    rule_index=index,
                )
            )
    elif len(action.params) < len(shape):
        issues.append(
            ValidationIssue(
                severity="error",
                message=f"{action.key} expects at least {len(shape)} parameter(s)",
                rule_index=index,
            )
        )
    return issues


def _condition_matches_item(condition: Condition, item: PriceInfo) -> bool | None:
    """True/False when the condition definitely (not) matches, None when unknown.

    Numeric conditions on item level, stack size and the like are unknown for a
    priced item, so a Hide carrying one is treated as *possibly* matching.
    """
    if condition.field == "BaseType":
        return _compare(str(condition.value), condition.op, item.name)
    if condition.field == "Rarity":
        rarity = "Unique" if item.kind == "unique" else "Normal"
        return _compare(str(condition.value), condition.op, rarity)
    if condition.field == "Class":
        return None
    return None


def _compare(expected: str, op: str, actual: str) -> bool:
    if op == "==":
        return expected == actual
    if op == "!=":
        return expected != actual
    return False


def _rule_match(rule: FilterRule, item: PriceInfo) -> bool | None:
    """First-match semantics need a definite answer; None means 'may match'."""
    verdict: bool | None = True
    for condition in rule.conditions:
        result = _condition_matches_item(condition, item)
        if result is False:
            return False
        if result is None:
            verdict = None
    return verdict


def check_high_value_invariant(plan: FilterPlan, high_value: list[PriceInfo]) -> list[ValidationIssue]:
    """Every high-value item must be explicitly shown before any Hide can match it.

    A Show whose match cannot be decided statically (a condition on item level,
    say) counts as protection: flagging it would only add noise, since the game
    may well match it. Only a Hide that definitely or possibly matches is
    reported.
    """
    issues: list[ValidationIssue] = []
    for item in high_value:
        outcome: str | None = None
        for index, rule in enumerate(plan.rules):
            match = _rule_match(rule, item)
            if match is False:
                continue
            if rule.effect == "Show":
                outcome = "shown" if match is True else "protected"
                break
            if match is True:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        message=f"high-value item {item.name!r} is hidden by rule {index}",
                        rule_index=index,
                    )
                )
            else:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        message=f"high-value item {item.name!r} may be hidden by rule {index}",
                        rule_index=index,
                    )
                )
            outcome = "hidden"
            break
        if outcome is None:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    message=f"high-value item {item.name!r} has no explicit Show rule",
                )
            )
    return issues


def validate_plan(plan: FilterPlan, high_value: list[PriceInfo]) -> list[ValidationIssue]:
    """Full validation of a plan: syntax of its rendered form plus the invariant."""
    issues = validate_filter_text(render_plan(plan))
    issues.extend(check_high_value_invariant(plan, high_value))
    return issues
