"""Tests for the review hardening: SSRF guard, zip bounds, ordering, validator."""

import io
import zipfile

import pytest

from worker.lootfilter.builds import extract_zip_content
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
from worker.lootfilter.urlguard import host_allowed, is_public_ip, validate_url
from worker.lootfilter.validate import check_high_value_invariant, validate_filter_text
from worker.workflows import generate_filter


def test_validate_url_rejects_non_https() -> None:
    with pytest.raises(ValueError, match="https"):
        validate_url("http://poeplanner.com/build/1")


def test_validate_url_rejects_private_ip_literals() -> None:
    for url in (
        "https://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/admin",
        "https://10.0.0.5/internal",
        "https://192.168.1.1/",
        "https://[::1]/",
    ):
        with pytest.raises(ValueError, match="public"):
            validate_url(url)


def test_validate_url_accepts_public_ip_literal() -> None:
    assert validate_url("https://8.8.8.8/" ) == "https://8.8.8.8/"


def test_validate_url_enforces_allowlist() -> None:
    assert validate_url("https://poeplanner.com/build/1", ("poeplanner.com",))
    assert validate_url("https://www.poeplanner.com/build/1", ("poeplanner.com",))
    with pytest.raises(ValueError, match="allowlist"):
        validate_url("https://evil.example.com/", ("poeplanner.com",))


def test_host_allowed_matches_subdomains_only() -> None:
    assert host_allowed("a.b.poeplanner.com", ("poeplanner.com",))
    assert not host_allowed("notpoeplanner.com", ("poeplanner.com",))
    assert host_allowed("anything.example.com", None)


def test_is_public_ip() -> None:
    assert is_public_ip("8.8.8.8")
    assert not is_public_ip("169.254.169.254")
    assert not is_public_ip("127.0.0.1")
    assert not is_public_ip("not-an-ip")


def _zip_with(entries: list[tuple[str, bytes]], compress: bool = False) -> bytes:
    buffer = io.BytesIO()
    compression = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
        for name, data in entries:
            archive.writestr(name, data)
    return buffer.getvalue()


def test_zip_bomb_too_many_entries() -> None:
    data = _zip_with([(f"entry-{i}.txt", b"x") for i in range(100)])
    with pytest.raises(ValueError, match="too many entries"):
        extract_zip_content(data)


def test_zip_bomb_too_much_uncompressed() -> None:
    chunk = b"x" * (1024 * 1024)
    data = _zip_with([(f"big-{i}.txt", chunk) for i in range(10)], compress=True)
    assert len(data) < 5 * 1024 * 1024  # compressed under the cap, uncompressed over it
    with pytest.raises(ValueError, match="too much data"):
        extract_zip_content(data)


def test_enforce_high_value_puts_most_valuable_on_top() -> None:
    plan = generate_baseline_plan(BuildInfo(), [], "very_strict", 50.0)
    plan.rules = [rule for rule in plan.rules if rule.effect == "Hide"]
    high_value = [
        PriceInfo(name="Cheap", chaos_value=60.0),
        PriceInfo(name="Pricey", chaos_value=900.0),
        PriceInfo(name="Mid", chaos_value=200.0),
    ]
    plan = enforce_high_value(plan, high_value)
    first_three = [str(rule.conditions[0].value) for rule in plan.rules[:3]]
    assert first_three == ["Pricey", "Mid", "Cheap"]


def test_apply_suggestions_keeps_high_value_shows_on_top() -> None:
    prices = [PriceInfo(name="Exalted Orb", chaos_value=600.0, kind="currency")]
    plan = generate_baseline_plan(BuildInfo(), prices, "standard", 50.0)
    plan, _ = apply_suggestions(
        plan,
        RuleSuggestions(show_base_types=["Iron Ring"], hide_base_types=[]),
        {"Exalted Orb"},
    )
    effects = [rule.effect for rule in plan.rules]
    exalted_index = next(
        i for i, rule in enumerate(plan.rules) if rule.conditions and rule.conditions[0].value == "Exalted Orb"
    )
    ring_index = next(
        i for i, rule in enumerate(plan.rules) if rule.conditions and rule.conditions[0].value == "Iron Ring"
    )
    first_hide = effects.index("Hide")
    assert exalted_index < ring_index < first_hide


def test_invariant_uncertain_show_is_not_flagged() -> None:
    plan = generate_baseline_plan(BuildInfo(), [], "standard", 50.0)
    plan.rules = [
        FilterRule(
            effect="Show",
            conditions=[
                Condition(field="BaseType", op="==", value="Exalted Orb"),
                Condition(field="ItemLevel", op=">=", value=60),
            ],
        ),
        FilterRule(effect="Hide", conditions=[Condition(field="Rarity", op="==", value="Normal")]),
    ]
    issues = check_high_value_invariant(plan, [PriceInfo(name="Exalted Orb", chaos_value=600.0)])
    assert issues == []


def test_invariant_still_flags_definite_hide() -> None:
    plan = generate_baseline_plan(BuildInfo(), [], "standard", 50.0)
    plan.rules = [
        FilterRule(effect="Hide", conditions=[Condition(field="BaseType", op="==", value="Exalted Orb")])
    ]
    issues = check_high_value_invariant(plan, [PriceInfo(name="Exalted Orb", chaos_value=600.0)])
    assert any(issue.severity == "error" for issue in issues)


def test_string_field_rejects_numeric_operator() -> None:
    issues = validate_filter_text('Show\n\tBaseType >= "Chaos Orb"\n')
    assert any(issue.severity == "error" and "operator" in issue.message for issue in issues)


async def test_workflow_returns_exploitable_error_when_build_fetch_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def failing_fetch(input_data: dict) -> str:
        raise ValueError("zip export too large")

    monkeypatch.setattr(generate_filter, "fetch_build_content", failing_fetch)
    from worker.lootfilter.models import GenerateFilterInput, GenerateFilterOutput

    result = GenerateFilterOutput(
        **await generate_filter.GenerateFilterWorkflow().run(
            GenerateFilterInput(build_text="Class: Witch")
        )
    )
    assert result.filter_text == ""
    assert any(issue.severity == "error" and "build input" in issue.message for issue in result.issues)
    assert any("no filter was generated" in warning for warning in result.warnings)


async def test_workflow_falls_back_when_llm_structuring_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_fetch(input_data: dict) -> str:
        return "Class: Witch\nLevel: 87"

    async def failing_structure(content: str, locale: str) -> dict:
        raise RuntimeError("model unavailable")

    async def fake_prices(league: str) -> dict:
        return {"prices": [], "warnings": []}

    async def fake_suggest(build_data: dict, plan_summary: str, prices_summary: str, locale: str) -> dict:
        return RuleSuggestions().model_dump(mode="json")

    monkeypatch.setattr(generate_filter, "fetch_build_content", fake_fetch)
    monkeypatch.setattr(generate_filter, "structure_build", failing_structure)
    monkeypatch.setattr(generate_filter, "fetch_prices", fake_prices)
    monkeypatch.setattr(generate_filter, "suggest_rules", fake_suggest)

    from worker.lootfilter.models import GenerateFilterInput, GenerateFilterOutput

    result = GenerateFilterOutput(
        **await generate_filter.GenerateFilterWorkflow().run(
            GenerateFilterInput(build_text="Class: Witch")
        )
    )
    assert result.build.character_class == "Witch"
    assert result.build.level == 87
    assert any("heuristic parsing" in warning for warning in result.warnings)


async def test_workflow_warns_about_truncated_build_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_fetch(input_data: dict) -> str:
        return "x" * 20000

    async def fake_structure(content: str, locale: str) -> dict:
        return BuildInfo(character_class="Witch").model_dump(mode="json")

    async def fake_prices(league: str) -> dict:
        return {"prices": [], "warnings": []}

    async def fake_suggest(build_data: dict, plan_summary: str, prices_summary: str, locale: str) -> dict:
        return RuleSuggestions().model_dump(mode="json")

    monkeypatch.setattr(generate_filter, "fetch_build_content", fake_fetch)
    monkeypatch.setattr(generate_filter, "structure_build", fake_structure)
    monkeypatch.setattr(generate_filter, "fetch_prices", fake_prices)
    monkeypatch.setattr(generate_filter, "suggest_rules", fake_suggest)

    from worker.lootfilter.models import GenerateFilterInput, GenerateFilterOutput

    result = GenerateFilterOutput(
        **await generate_filter.GenerateFilterWorkflow().run(
            GenerateFilterInput(build_text="Class: Witch")
        )
    )
    assert any("truncated" in warning for warning in result.warnings)
