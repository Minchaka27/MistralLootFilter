import io
import json
import zipfile

import pytest

from worker.lootfilter.builds import (
    extract_zip_content,
    parse_build_content,
    parse_build_json,
    parse_build_text,
)
from worker.lootfilter.generate import (
    apply_suggestions,
    enforce_high_value,
    generate_baseline_plan,
)
from worker.lootfilter.models import (
    BuildInfo,
    Condition,
    FilterRule,
    PriceInfo,
    RuleSuggestions,
)
from worker.lootfilter.prices import (
    compute_tiers,
    high_value_items,
    parse_currency_overview,
    parse_item_overview,
)
from worker.lootfilter.syntax import parse_filter, render_plan
from worker.lootfilter.validate import (
    check_high_value_invariant,
    validate_filter_text,
    validate_plan,
)


def sample_prices() -> list[PriceInfo]:
    return [
        PriceInfo(name="Exalted Orb", chaos_value=620.0, kind="currency"),
        PriceInfo(name="Divine Orb", chaos_value=180.0, kind="currency"),
        PriceInfo(name="Chaos Orb", chaos_value=12.0, kind="currency"),
        PriceInfo(name="Headhunter", chaos_value=1500.0, kind="unique"),
        PriceInfo(name="Goldrim", chaos_value=15.0, kind="unique"),
    ]


def test_render_parse_round_trip() -> None:
    plan = generate_baseline_plan(BuildInfo(character_class="Witch"), sample_prices(), "standard", 50.0)
    text = render_plan(plan)
    parsed, notes = parse_filter(text)
    assert notes == []
    assert len(parsed.rules) == len(plan.rules)
    assert parsed.rules[0].effect == "Show"
    assert parsed.rules[0].conditions[0].field == "BaseType"


def test_validate_accepts_generated_filter() -> None:
    plan = generate_baseline_plan(BuildInfo(), sample_prices(), "standard", 50.0)
    issues = validate_plan(plan, high_value_items(sample_prices(), 50.0))
    assert [i for i in issues if i.severity == "error"] == []


def test_validate_rejects_unknown_action() -> None:
    issues = validate_filter_text('Show\n\tBaseType == "Chaos Orb"\n\tSetSparkles 1 2 3\n')
    assert any(i.severity == "error" and "unknown action" in i.message for i in issues)


def test_validate_rejects_bad_color() -> None:
    issues = validate_filter_text('Show\n\tBaseType == "Chaos Orb"\n\tSetBorderColor 999 0 0\n')
    assert any(i.severity == "error" and "0-255" in i.message for i in issues)


def test_validate_rejects_hide_everything() -> None:
    issues = validate_filter_text("Hide\n")
    assert any(i.severity == "error" and "hides everything" in i.message for i in issues)


def test_invariant_flags_high_value_hidden() -> None:
    plan = generate_baseline_plan(BuildInfo(), sample_prices(), "very_strict", 50.0)
    plan.rules = [
        r
        for r in plan.rules
        if not (r.effect == "Show" and r.conditions and r.conditions[0].value == "Exalted Orb")
    ]
    plan.rules.append(
        FilterRule(
            effect="Hide",
            conditions=[Condition(field="BaseType", op="==", value="Exalted Orb")],
        )
    )
    issues = check_high_value_invariant(plan, high_value_items(sample_prices(), 50.0))
    assert any(i.severity == "error" and "Exalted Orb" in i.message for i in issues)


def test_enforce_high_value_prepends_show() -> None:
    plan = generate_baseline_plan(BuildInfo(), sample_prices(), "very_strict", 50.0)
    plan.rules = [r for r in plan.rules if r.effect == "Hide"]
    plan = enforce_high_value(plan, high_value_items(sample_prices(), 50.0))
    assert plan.rules[0].effect == "Show"
    issues = check_high_value_invariant(plan, high_value_items(sample_prices(), 50.0))
    assert [i for i in issues if i.severity == "error"] == []


def test_apply_suggestions_refuses_hiding_high_value() -> None:
    plan = generate_baseline_plan(BuildInfo(), sample_prices(), "standard", 50.0)
    suggestions = RuleSuggestions(
        show_base_types=["Iron Ring"],
        hide_base_types=["Exalted Orb", "Rusty Sword"],
    )
    plan, warnings = apply_suggestions(plan, suggestions, {"Exalted Orb", "Divine Orb", "Headhunter"})
    assert any("Exalted Orb" in w for w in warnings)
    hidden = {
        str(c.value)
        for r in plan.rules
        if r.effect == "Hide"
        for c in r.conditions
        if c.field == "BaseType"
    }
    assert "Exalted Orb" not in hidden
    assert "Rusty Sword" in hidden


def test_parse_build_text_extracts_facts() -> None:
    build = parse_build_text(
        "Class: Witch\nAscendancy: Infernalist\nLevel: 87\nMain skills: Ignite, Flame Wall\nKey items: The Three Dragons, Kaom's Heart"
    )
    assert build.character_class == "Witch"
    assert build.ascendancy == "Infernalist"
    assert build.level == 87
    assert "Ignite" in build.main_skills
    assert "Kaom's Heart" in build.key_items


def test_parse_build_json() -> None:
    build = parse_build_json(
        {"class": "Monk", "ascendancy": "Invoker", "level": 90, "skills": ["Tempest Flurry"]}
    )
    assert build.character_class == "Monk"
    assert build.main_skills == ["Tempest Flurry"]


def test_parse_build_content_json_and_text() -> None:
    as_json = parse_build_content(json.dumps({"class": "Ranger"}))
    assert as_json.character_class == "Ranger"
    as_text = parse_build_content("Class: Druid\nLevel: 64")
    assert as_text.character_class == "Druid"
    assert as_text.level == 64


def test_extract_zip_content() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("build.json", json.dumps({"class": "Mercenary"}))
        archive.writestr("notes.txt", "Level: 72")
        archive.writestr("image.png", b"\x89PNG")
    content = extract_zip_content(buffer.getvalue())
    assert "Mercenary" in content
    assert "Level: 72" in content
    assert "PNG" not in content


def test_extract_zip_rejects_empty() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("image.png", b"\x89PNG")
    with pytest.raises(ValueError):
        extract_zip_content(buffer.getvalue())


def test_parse_currency_overview() -> None:
    payload = {
        "lines": [
            {"currencyTypeName": "Divine Orb", "chaosEquivalent": 180.5},
            {"currencyTypeName": "Chaos Orb", "chaosEquivalent": 1.0},
        ]
    }
    prices = parse_currency_overview(payload, league="Standard")
    assert len(prices) == 2
    assert prices[0].name == "Divine Orb"
    assert prices[0].chaos_value == 180.5
    assert prices[0].kind == "currency"


def test_parse_item_overview() -> None:
    payload = {"lines": [{"name": "Headhunter", "chaosValue": 1500}]}
    prices = parse_item_overview(payload, kind="unique")
    assert prices[0].name == "Headhunter"
    assert prices[0].kind == "unique"


def test_compute_tiers_brackets() -> None:
    tiers = compute_tiers(sample_prices(), high_value_threshold=50.0)
    by_name = {t.tier: t for t in tiers}
    assert "Headhunter" in by_name["S"].items
    assert "Exalted Orb" in by_name["S"].items
    assert "Divine Orb" in by_name["A"].items
    assert "Chaos Orb" in by_name["C"].items
    assert "Goldrim" in by_name["C"].items


def test_high_value_items_sorted() -> None:
    high = high_value_items(sample_prices(), 50.0)
    assert [p.name for p in high] == ["Headhunter", "Exalted Orb", "Divine Orb"]
