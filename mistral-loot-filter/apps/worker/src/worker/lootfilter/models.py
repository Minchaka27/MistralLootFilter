"""Domain models for loot filter generation."""

from typing import Literal

from pydantic import BaseModel, Field

Strictness = Literal["lenient", "standard", "strict", "very_strict"]
Locale = Literal["fr", "en"]


class BuildInfo(BaseModel):
    """What we know about the player's build."""

    character_class: str = ""
    ascendancy: str = ""
    level: int | None = None
    main_skills: list[str] = Field(default_factory=list)
    key_items: list[str] = Field(default_factory=list)
    notes: str = ""
    source: str = ""


class PriceInfo(BaseModel):
    """One priced item, in chaos orbs."""

    name: str
    chaos_value: float
    kind: Literal["currency", "unique", "item"] = "currency"
    league: str = ""


class Condition(BaseModel):
    field: str
    op: Literal["==", "!=", ">=", "<=", ">", "<"]
    value: str | int | float


class Action(BaseModel):
    key: str
    params: list[str | int | float] = Field(default_factory=list)


class FilterRule(BaseModel):
    effect: Literal["Show", "Hide"]
    conditions: list[Condition] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    comment: str = ""


class FilterPlan(BaseModel):
    version: str = "1"
    strictness: Strictness = "standard"
    rules: list[FilterRule] = Field(default_factory=list)
    build: BuildInfo | None = None


class ValidationIssue(BaseModel):
    severity: Literal["error", "warning"]
    message: str
    rule_index: int | None = None


class RuleSuggestions(BaseModel):
    """Structured output asked from the LLM for build-specific rule changes."""

    show_base_types: list[str] = Field(default_factory=list)
    hide_base_types: list[str] = Field(default_factory=list)
    notes: str = ""


class GenerateFilterInput(BaseModel):
    build_url: str | None = None
    build_zip_base64: str | None = None
    build_text: str | None = None
    strictness: Strictness = "standard"
    high_value_threshold: float = Field(default=50.0, gt=0)
    locale: Locale = "en"
    league: str = "Standard"


class GenerateFilterOutput(BaseModel):
    filter_text: str
    plan: FilterPlan
    issues: list[ValidationIssue] = Field(default_factory=list)
    build: BuildInfo
    high_value_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class PriceWatchInput(BaseModel):
    league: str = "Standard"


class TierInfo(BaseModel):
    tier: str
    min_chaos: float
    items: list[str] = Field(default_factory=list)


class PriceWatchOutput(BaseModel):
    league: str
    prices: list[PriceInfo] = Field(default_factory=list)
    tiers: list[TierInfo] = Field(default_factory=list)
    high_value: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class PatchWatchInput(BaseModel):
    notes_url: str = ""
    known_base_types: list[str] = Field(default_factory=list)


class PatchWatchOutput(BaseModel):
    fetched_url: str
    suspected_renames: list[str] = Field(default_factory=list)
    new_mentions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
