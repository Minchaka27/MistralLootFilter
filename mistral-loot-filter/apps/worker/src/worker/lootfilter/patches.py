"""Patch-notes change detection (pure, heuristic).

Detection only: a suspected rename goes to a review queue, it never rewrites
a filter by itself. The patterns target the phrasing GGG patch notes use for
renames; anything ambiguous stays a warning for a human.
"""

import re

_RENAME_PATTERNS = (
    re.compile(
        r"([A-Z][A-Za-z0-9' \-]{2,40}?)\s+(?:has been|was|were|have been)?\s*renamed\s+(?:to|into|as)\s+([A-Z][A-Za-z0-9' \-]{2,40})"
    ),
    re.compile(r"([A-Z][A-Za-z0-9' \-]{2,40}?)\s+is now\s+([A-Z][A-Za-z0-9' \-]{2,40})"),
)

_NEW_PATTERNS = (
    re.compile(r"[Nn]ew\s+(?:item|currency|unique|base)\s*[:\-]?\s*([A-Z][A-Za-z0-9' \-]{2,40})"),
    re.compile(r"[Aa]dded\s+([A-Z][A-Za-z0-9' \-]{2,40})"),
)


def _clean(name: str) -> str:
    return name.strip().strip(".,;:")


def detect_renames(text: str) -> list[str]:
    """Suspected renames as 'Old -> New' strings, deduplicated."""
    found: list[str] = []
    for pattern in _RENAME_PATTERNS:
        for match in pattern.finditer(text):
            old, new = _clean(match.group(1)), _clean(match.group(2))
            pair = f"{old} -> {new}"
            if old != new and pair not in found:
                found.append(pair)
    return found


def detect_new_mentions(text: str, known_base_types: list[str]) -> list[str]:
    """New item names mentioned in the notes that are not already known."""
    known = {name.lower() for name in known_base_types}
    found: list[str] = []
    for pattern in _NEW_PATTERNS:
        for match in pattern.finditer(text):
            name = _clean(match.group(1))
            if name.lower() not in known and name not in found:
                found.append(name)
    return found
