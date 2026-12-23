"""Generate a build-adapted loot filter.

Pipeline: fetch the build (activity, network) -> structure it with the LLM
(activity) -> fetch market prices (activity, network) -> deterministic
baseline plan -> LLM rule suggestions (activity) -> deterministic merge and
high-value invariant enforcement -> render and validate. Every guarantee the
product makes (valid syntax, high-value items always shown) is checked by the
deterministic validator, never trusted to the model.

Every external step degrades instead of failing the run: a broken build input
returns an output carrying an error issue, an unavailable LLM falls back to
heuristic parsing or the deterministic baseline, and the caller always gets an
exploitable message.
"""

from datetime import timedelta

import mistralai.workflows as workflows
from mistralai.workflows.plugins.mistralai import (
    ChatCompletionRequest,
    UserMessage,
    chat_parse_to_model,
)

from worker.lootfilter.builds import parse_build_content
from worker.lootfilter.fetch import fetch_all_prices, fetch_build_raw
from worker.lootfilter.generate import (
    STRUCTURING_CONTENT_LIMIT,
    apply_suggestions,
    build_structuring_prompt,
    build_suggestion_prompt,
    enforce_high_value,
    generate_baseline_plan,
    summarize_plan,
    summarize_prices,
)
from worker.lootfilter.models import (
    BuildInfo,
    FilterPlan,
    GenerateFilterInput,
    GenerateFilterOutput,
    PriceInfo,
    RuleSuggestions,
    ValidationIssue,
)
from worker.lootfilter.prices import high_value_items
from worker.lootfilter.syntax import render_plan
from worker.lootfilter.validate import validate_plan

LLM_MODEL = "mistral-large-latest"


@workflows.activity(start_to_close_timeout=timedelta(minutes=2))
async def fetch_build_content(input_data: dict) -> str:
    return await fetch_build_raw(GenerateFilterInput(**input_data))


@workflows.activity(start_to_close_timeout=timedelta(minutes=3))
async def structure_build(content: str, locale: str) -> dict:
    request = ChatCompletionRequest(
        model=LLM_MODEL,
        messages=[UserMessage(content=build_structuring_prompt(content, locale))],
    )
    build = await chat_parse_to_model(BuildInfo, request)
    return build.model_dump(mode="json")


@workflows.activity(start_to_close_timeout=timedelta(minutes=5))
async def fetch_prices(league: str) -> dict:
    prices, warnings = await fetch_all_prices(league)
    return {
        "prices": [p.model_dump(mode="json") for p in prices],
        "warnings": warnings,
    }


@workflows.activity(start_to_close_timeout=timedelta(minutes=3))
async def suggest_rules(build_data: dict, plan_summary: str, prices_summary: str, locale: str) -> dict:
    request = ChatCompletionRequest(
        model=LLM_MODEL,
        messages=[
            UserMessage(
                content=build_suggestion_prompt(
                    BuildInfo(**build_data), plan_summary, prices_summary, locale
                )
            )
        ],
    )
    suggestions = await chat_parse_to_model(RuleSuggestions, request)
    return suggestions.model_dump(mode="json")


def _failed_output(message: str, warnings: list[str]) -> GenerateFilterOutput:
    return GenerateFilterOutput(
        filter_text="",
        plan=FilterPlan(),
        issues=[ValidationIssue(severity="error", message=message)],
        build=BuildInfo(),
        high_value_count=0,
        warnings=[*warnings, "no filter was generated; fix the input and retry"],
    )


@workflows.workflow.define(name="generate_filter")
class GenerateFilterWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: GenerateFilterInput) -> GenerateFilterOutput:
        warnings: list[str] = []
        try:
            raw = await fetch_build_content(input.model_dump(mode="json"))
        except Exception as error:
            return _failed_output(f"could not read the build input: {error}", warnings)
        if len(raw) > STRUCTURING_CONTENT_LIMIT:
            warnings.append(
                f"build content truncated to {STRUCTURING_CONTENT_LIMIT} characters for LLM structuring"
            )

        try:
            build = BuildInfo(**await structure_build(raw, input.locale))
        except Exception as error:
            warnings.append(f"LLM structuring unavailable ({error}); fell back to heuristic parsing")
            build = parse_build_content(raw)
        if not build.character_class and not build.main_skills and not build.key_items:
            warnings.append("no build facts could be extracted; the filter is generic")

        try:
            prices_data = await fetch_prices(input.league)
            prices = [PriceInfo(**p) for p in prices_data["prices"]]
            warnings.extend(prices_data["warnings"])
        except Exception as error:
            prices = []
            warnings.append(f"price fetch failed ({error}); the high-value invariant is vacuous")

        high_value = high_value_items(prices, input.high_value_threshold)
        plan = generate_baseline_plan(build, prices, input.strictness, input.high_value_threshold)

        try:
            suggestions = RuleSuggestions(
                **await suggest_rules(
                    build.model_dump(mode="json"),
                    summarize_plan(plan),
                    summarize_prices(prices),
                    input.locale,
                )
            )
        except Exception as error:
            warnings.append(f"LLM suggestions unavailable ({error}); kept the deterministic baseline")
            suggestions = RuleSuggestions()
        plan, merge_warnings = apply_suggestions(plan, suggestions, {p.name for p in high_value})
        warnings.extend(merge_warnings)

        plan = enforce_high_value(plan, high_value)
        issues = validate_plan(plan, high_value)
        errors = [issue for issue in issues if issue.severity == "error"]
        if errors:
            warnings.append(
                f"{len(errors)} validation error(s) remain after generation; "
                "the filter was NOT exported as valid"
            )
        return GenerateFilterOutput(
            filter_text=render_plan(plan),
            plan=plan,
            issues=issues,
            build=build,
            high_value_count=len(high_value),
            warnings=warnings,
        )
