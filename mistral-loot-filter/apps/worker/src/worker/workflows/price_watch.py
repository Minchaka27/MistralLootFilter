"""Price watch: refresh poe.ninja prices and recompute the value tiers.

Meant to run on a schedule (poe.ninja PoE 2 data refreshes roughly hourly;
polling every few hours is plenty). The output is the tier table and the
high-value list other steps consume; detection problems come back as warnings.
"""

from datetime import timedelta

import mistralai.workflows as workflows

from worker.lootfilter.fetch import fetch_all_prices
from worker.lootfilter.models import PriceInfo, PriceWatchInput, PriceWatchOutput
from worker.lootfilter.prices import compute_tiers, high_value_items

HIGH_VALUE_THRESHOLD = 50.0


@workflows.activity(start_to_close_timeout=timedelta(minutes=5))
async def fetch_market(league: str) -> dict:
    prices, warnings = await fetch_all_prices(league)
    return {
        "prices": [p.model_dump(mode="json") for p in prices],
        "warnings": warnings,
    }


@workflows.workflow.define(name="price_watch")
class PriceWatchWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: PriceWatchInput) -> PriceWatchOutput:
        data = await fetch_market(input.league)
        prices = [PriceInfo(**p) for p in data["prices"]]
        high_value = high_value_items(prices, HIGH_VALUE_THRESHOLD)
        return PriceWatchOutput(
            league=input.league,
            prices=prices,
            tiers=compute_tiers(prices, HIGH_VALUE_THRESHOLD),
            high_value=[p.name for p in high_value],
            warnings=data["warnings"],
        )
