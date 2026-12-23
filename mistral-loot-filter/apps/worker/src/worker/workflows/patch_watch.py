"""Patch watch: fetch the official news and flag suspected item renames.

Detection only. A suspected rename lands in the output for review; nothing
rewrites a filter automatically on the back of a heuristic match.
"""

from datetime import timedelta

import mistralai.workflows as workflows

from worker.lootfilter.fetch import DEFAULT_PATCH_NOTES_URL, fetch_text
from worker.lootfilter.models import PatchWatchInput, PatchWatchOutput
from worker.lootfilter.patches import detect_new_mentions, detect_renames


@workflows.activity(start_to_close_timeout=timedelta(minutes=2))
async def fetch_notes(url: str) -> dict:
    import httpx

    try:
        return {"text": await fetch_text(url), "error": ""}
    except (httpx.HTTPError, ValueError) as error:
        return {"text": "", "error": str(error)}


@workflows.workflow.define(name="patch_watch")
class PatchWatchWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, input: PatchWatchInput) -> PatchWatchOutput:
        url = input.notes_url or DEFAULT_PATCH_NOTES_URL
        result = await fetch_notes(url)
        if result["error"]:
            return PatchWatchOutput(
                fetched_url=url,
                warnings=[f"could not fetch patch notes: {result['error']}"],
            )
        text = result["text"]
        renames = detect_renames(text)
        new_mentions = detect_new_mentions(text, input.known_base_types)
        warnings: list[str] = []
        if renames:
            warnings.append(
                f"{len(renames)} suspected rename(s) detected; review before touching filters"
            )
        return PatchWatchOutput(
            fetched_url=url,
            suspected_renames=renames,
            new_mentions=new_mentions,
            warnings=warnings,
        )
