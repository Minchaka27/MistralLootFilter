"""poe.ninja price parsing and tier computation (pure functions).

The activities fetch the JSON; this module only parses and classifies. The
parsers are tolerant of the payload shapes poe.ninja has used over time, and
return what they can rather than failing the whole generation on one market.
"""

from .models import PriceInfo, TierInfo

POE_NINJA_BASE = "https://poe.ninja/api/data"


def _first_list(data: object, keys: tuple[str, ...]) -> list[object]:
    if isinstance(data, dict):
        for key in keys:
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


def parse_currency_overview(data: object, league: str = "") -> list[PriceInfo]:
    """Parse a currencyoverview-style payload into prices."""
    prices: list[PriceInfo] = []
    for line in _first_list(data, ("lines", "currencyDetails")):
        if not isinstance(line, dict):
            continue
        name = line.get("currencyTypeName") or line.get("name")
        value = line.get("chaosEquivalent", line.get("chaosValue"))
        if isinstance(name, str) and isinstance(value, (int, float)):
            prices.append(
                PriceInfo(name=name, chaos_value=float(value), kind="currency", league=league)
            )
    return prices


def parse_item_overview(data: object, league: str = "", kind: str = "unique") -> list[PriceInfo]:
    """Parse an itemoverview-style payload (uniques, base types...)."""
    prices: list[PriceInfo] = []
    for line in _first_list(data, ("lines",)):
        if not isinstance(line, dict):
            continue
        name = line.get("name") or line.get("baseType")
        value = line.get("chaosValue")
        if isinstance(name, str) and isinstance(value, (int, float)):
            prices.append(
                PriceInfo(
                    name=name,
                    chaos_value=float(value),
                    kind=kind,  # type: ignore[arg-type]
                    league=league,
                )
            )
    return prices


def compute_tiers(prices: list[PriceInfo], high_value_threshold: float) -> list[TierInfo]:
    """Group priced items into value brackets, highest bracket first."""
    b_floor = max(50.0, high_value_threshold)
    brackets = [("S", 500.0), ("A", 100.0), ("B", b_floor), ("C", 10.0)]
    tiers: list[TierInfo] = []
    for index, (name, floor) in enumerate(brackets):
        ceiling = brackets[index - 1][1] if index > 0 else float("inf")
        items = sorted(p.name for p in prices if floor <= p.chaos_value < ceiling)
        tiers.append(TierInfo(tier=name, min_chaos=floor, items=items))
    return tiers


def high_value_items(prices: list[PriceInfo], threshold: float) -> list[PriceInfo]:
    return sorted(
        (p for p in prices if p.chaos_value >= threshold),
        key=lambda p: -p.chaos_value,
    )
