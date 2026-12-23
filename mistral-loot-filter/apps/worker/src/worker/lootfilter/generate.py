"""Filter generation: deterministic baseline, LLM suggestion merge, invariant.

The baseline plan is pure rules from the build and the prices. The LLM only
proposes adjustments (``RuleSuggestions``); merging them and enforcing the
high-value invariant are deterministic, so the promise "high-value items are
always shown" never depends on the model's mood.
"""

from .models import (
    Action,
    BuildInfo,
    Condition,
    FilterPlan,
    FilterRule,
    PriceInfo,
    RuleSuggestions,
    Strictness,
)

# Value brackets in chaos orbs: tier name -> (min value, border RGB, font size).
TIER_BRACKETS: list[tuple[str, float, tuple[int, int, int], int]] = [
    ("S", 500.0, (180, 80, 255), 45),
    ("A", 100.0, (255, 140, 0), 42),
    ("B", 50.0, (255, 220, 0), 38),
    ("C", 10.0, (255, 255, 255), 36),
]

STRICTNESS_HIDES: dict[Strictness, list[FilterRule]] = {
    "lenient": [],
    "standard": [
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Normal")],
            comment="Hide normal items",
        ),
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Magic")],
            comment="Hide magic items",
        ),
    ],
    "strict": [
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Normal")],
            comment="Hide normal items",
        ),
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Magic")],
            comment="Hide magic items",
        ),
        FilterRule(
            effect="Hide",
            conditions=[
                Condition(field="Rarity", op="==", value="Rare"),
                Condition(field="ItemLevel", op="<", value=60),
            ],
            comment="Hide low-level rare items",
        ),
    ],
    "very_strict": [
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Normal")],
            comment="Hide normal items",
        ),
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Magic")],
            comment="Hide magic items",
        ),
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="Rarity", op="==", value="Rare")],
            comment="Hide rare items",
        ),
    ],
}


def tier_for_value(chaos_value: float) -> tuple[str, tuple[int, int, int], int] | None:
    """The style bracket of a priced item. Callers pass high-value items only."""
    for name, minimum, color, size in TIER_BRACKETS:
        if chaos_value >= minimum:
            return name, color, size
    return None


def _show_rule(name: str, color: tuple[int, int, int], size: int, comment: str) -> FilterRule:
    return FilterRule(
        effect="Show",
        conditions=[Condition(field="BaseType", op="==", value=name)],
        actions=[
            Action(key="SetBorderColor", params=[*color, 255]),
            Action(key="SetTextColor", params=[*color, 255]),
            Action(key="SetFontSize", params=[size]),
        ],
        comment=comment,
    )


def generate_baseline_plan(
    build: BuildInfo,
    prices: list[PriceInfo],
    strictness: Strictness,
    high_value_threshold: float,
) -> FilterPlan:
    """The deterministic starting point: high-value shows, build shows, strictness hides."""
    plan = FilterPlan(strictness=strictness, build=build)
    high_value = [p for p in prices if p.chaos_value >= high_value_threshold]
    for item in sorted(high_value, key=lambda p: -p.chaos_value):
        tier = tier_for_value(item.chaos_value)
        if tier is None:
            continue
        name, color, size = tier
        plan.rules.append(
            _show_rule(item.name, color, size, f"High value ({item.chaos_value:g} chaos, tier {name})")
        )
    for key_item in build.key_items:
        if any(
            rule.conditions
            and rule.conditions[0].field == "BaseType"
            and rule.conditions[0].value == key_item
            for rule in plan.rules
        ):
            continue
        plan.rules.append(_show_rule(key_item, (80, 200, 255), 38, "Build key item"))
    if strictness in ("lenient", "standard"):
        plan.rules.append(
            FilterRule(
                effect="Show",
                conditions=[Condition(field="Rarity", op="==", value="Unique")],
                actions=[
                    Action(key="SetBorderColor", params=[150, 75, 0, 255]),
                    Action(key="SetFontSize", params=[36]),
                ],
                comment="Uniques",
            )
        )
    plan.rules.extend(STRICTNESS_HIDES[strictness])
    return plan


def apply_suggestions(
    plan: FilterPlan,
    suggestions: RuleSuggestions,
    high_value_names: set[str],
) -> tuple[FilterPlan, list[str]]:
    """Merge LLM suggestions. High-value items can never be hidden: skipped + warning.

    Suggested Show rules go above the Hide rules but below the deterministic
    high-value Shows, so the model never outranks the items of value.
    """
    warnings: list[str] = []
    existing_shows = {
        str(c.value)
        for rule in plan.rules
        if rule.effect == "Show"
        for c in rule.conditions
        if c.field == "BaseType"
    }
    insert_at = next(
        (index for index, rule in enumerate(plan.rules) if rule.effect == "Hide"),
        len(plan.rules),
    )
    offset = 0
    for name in suggestions.show_base_types:
        if name in existing_shows:
            continue
        plan.rules.insert(insert_at + offset, _show_rule(name, (80, 200, 255), 38, "Suggested for this build"))
        offset += 1
        existing_shows.add(name)
    for name in suggestions.hide_base_types:
        if name in high_value_names:
            warnings.append(f"suggested hide of high-value item {name!r} was refused")
            continue
        plan.rules.append(
            FilterRule(
                effect="Hide",
                conditions=[Condition(field="BaseType", op="==", value=name)],
                comment="Suggested hide for this build",
            )
        )
    return plan, warnings


def enforce_high_value(plan: FilterPlan, high_value: list[PriceInfo]) -> FilterPlan:
    """Prepend a Show rule for every high-value item not already explicitly shown.

    Prepending wins over any Hide below it, because the game applies the first
    matching block. Runs after every merge, so the invariant holds by
    construction, not by prompt wording. Items are inserted lowest value first
    so the most valuable item ends up on top of the stack.
    """
    shown = {
        str(c.value)
        for rule in plan.rules
        if rule.effect == "Show"
        for c in rule.conditions
        if c.field == "BaseType" and c.op == "=="
    }
    missing = [item for item in high_value if item.name not in shown]
    for item in sorted(missing, key=lambda p: p.chaos_value):
        tier = tier_for_value(item.chaos_value)
        color, size = (tier[1], tier[2]) if tier else ((255, 220, 0), 38)
        plan.rules.insert(0, _show_rule(item.name, color, size, "High value (invariant)"))
    return plan


STRUCTURING_CONTENT_LIMIT = 12000


def build_structuring_prompt(raw_content: str, locale: str) -> str:
    language = "French" if locale == "fr" else "English"
    return (
        "You structure Path of Exile 2 build data. Extract the character class, "
        "ascendancy, level, main skills, key items (unique items or base types the "
        "build needs to function) and any notes. Answer in "
        f"{language}. Raw content:\n\n{raw_content[:STRUCTURING_CONTENT_LIMIT]}"
    )


def build_suggestion_prompt(
    build: BuildInfo,
    plan_summary: str,
    prices_summary: str,
    locale: str,
) -> str:
    language = "French" if locale == "fr" else "English"
    return (
        "You advise on a Path of Exile 2 loot filter for a specific build. "
        "Suggest base types to SHOW (items this build wants to pick up) and base "
        "types to HIDE (items this build can never use, like weapon types it does "
        "not wield). Never suggest hiding currency or unique items. "
        f"Answer in {language}.\n\nBuild: {build.model_dump_json()}\n\n"
        f"Current filter rules:\n{plan_summary}\n\nMarket prices:\n{prices_summary}"
    )


def summarize_plan(plan: FilterPlan) -> str:
    lines = []
    for rule in plan.rules[:40]:
        conditions = ", ".join(f"{c.field} {c.op} {c.value}" for c in rule.conditions)
        lines.append(f"{rule.effect}: {conditions}")
    return "\n".join(lines)


def summarize_prices(prices: list[PriceInfo], limit: int = 40) -> str:
    top = sorted(prices, key=lambda p: -p.chaos_value)[:limit]
    return "\n".join(f"{p.name}: {p.chaos_value:g} chaos ({p.kind})" for p in top)
