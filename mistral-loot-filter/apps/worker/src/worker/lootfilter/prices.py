"""poe.ninja PoE 2 economy parsing and tier computation (pure functions).

Real endpoint shapes (verified against https://poe.ninja/docs/api):

- ``GET /poe2/api/economy/leagues`` -> ``[{id, name}]``, first entry is the
  current challenge league.
- ``GET /poe2/api/economy/exchange/current/overview?league=..&type=Currency``
  -> ``{core: {primary, rates, items}, lines: [{id, primaryValue}], items:
  [{id, name}]}``. ``primaryValue`` is the value of one unit in the primary
  reference currency; ``rates[x]`` is how many units of ``x`` one primary unit
  buys, so ``chaos_value = primaryValue * rates["chaos"]``.
- ``GET /poe2/api/economy/stash/current/item/overview?league=..&type=UniqueArmours``
  -> ``{lines: [{name, baseType, primaryValue, ...}]}``, same value unit.

The activities fetch and cache; this module only parses and classifies.
"""

from .models import PriceInfo, TierInfo

POE_NINJA_ECONOMY_BASE = "https://poe.ninja/poe2/api/economy"

EXCHANGE_TYPES: tuple[str, ...] = ("Currency", "Fragments", "Essences")
STASH_UNIQUE_TYPES: tuple[str, ...] = (
    "UniqueWeapons",
    "UniqueArmours",
    "UniqueAccessories",
    "UniqueFlasks",
    "UniqueJewels",
)

USER_AGENT = "MistralLootFilter/0.1 (loot filter generator; github.com/Minchaka27/MistralLootFilter)"


def parse_leagues(data: object) -> list[str]:
    """League ids, current challenge league first."""
    if not isinstance(data, list):
        return []
    return [entry["id"] for entry in data if isinstance(entry, dict) and isinstance(entry.get("id"), str)]


def _chaos_rate(data: object) -> float:
    """How many chaos orbs one primary reference unit buys."""
    if not isinstance(data, dict):
        return 1.0
    core = data.get("core")
    if not isinstance(core, dict):
        return 1.0
    rates = core.get("rates")
    if not isinstance(rates, dict):
        return 1.0
    rate = rates.get("chaos")
    return float(rate) if isinstance(rate, (int, float)) and rate > 0 else 1.0


def _names(data: object) -> dict[str, str]:
    names: dict[str, str] = {}
    if not isinstance(data, dict):
        return names
    for key in ("items",):
        entries = data.get(key)
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("name"), str):
                    names[entry["id"]] = entry["name"]
    core = data.get("core")
    if isinstance(core, dict) and isinstance(core.get("items"), list):
        for entry in core["items"]:
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("name"), str):
                names.setdefault(entry["id"], entry["name"])
    return names


def parse_exchange_overview(data: object, league: str = "") -> tuple[list[PriceInfo], float]:
    """Parse an exchange overview. Returns prices in chaos and the chaos rate."""
    chaos_rate = _chaos_rate(data)
    names = _names(data)
    prices: list[PriceInfo] = []
    lines = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(lines, list):
        return prices, chaos_rate
    for line in lines:
        if not isinstance(line, dict):
            continue
        name = names.get(str(line.get("id")))
        value = line.get("primaryValue")
        if name and isinstance(value, (int, float)):
            prices.append(
                PriceInfo(
                    name=name,
                    chaos_value=float(value) * chaos_rate,
                    kind="currency",
                    league=league,
                )
            )
    return prices, chaos_rate


def parse_stash_item_overview(data: object, league: str = "", chaos_rate: float = 1.0) -> list[PriceInfo]:
    """Parse a stash item overview (uniques). Values convert with the league's chaos rate."""
    prices: list[PriceInfo] = []
    lines = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(lines, list):
        return prices
    for line in lines:
        if not isinstance(line, dict):
            continue
        name = line.get("name")
        value = line.get("primaryValue")
        if isinstance(name, str) and isinstance(value, (int, float)):
            prices.append(
                PriceInfo(
                    name=name,
                    chaos_value=float(value) * chaos_rate,
                    kind="unique",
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
