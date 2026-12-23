"""Build parsing: pure functions over content fetched by the activities.

Three input shapes are supported, in decreasing reliability: a zip export
(concatenated text/JSON entries), a build page fetched as text, and free text
typed by the player. Extraction is heuristic and tolerant: the LLM structuring
step in the workflow refines whatever this module finds.
"""

import io
import json
import re
import zipfile

from .models import BuildInfo

KNOWN_CLASSES = (
    "Warrior",
    "Ranger",
    "Witch",
    "Sorceress",
    "Monk",
    "Mercenary",
    "Huntress",
    "Druid",
)

_MAX_ZIP_BYTES = 5 * 1024 * 1024
_MAX_ENTRY_BYTES = 1024 * 1024
_MAX_ENTRIES = 64
_MAX_TOTAL_BYTES = 8 * 1024 * 1024


def extract_zip_content(data: bytes) -> str:
    """Concatenate the text and JSON entries of a build export zip.

    Bounded against zip bombs: compressed size, entry count, per-entry size and
    total uncompressed size are all capped before anything is read.
    """
    if len(data) > _MAX_ZIP_BYTES:
        raise ValueError("zip export too large")
    chunks: list[str] = []
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = [info for info in archive.infolist() if not info.is_dir()]
        if len(entries) > _MAX_ENTRIES:
            raise ValueError(f"zip export has too many entries ({len(entries)} > {_MAX_ENTRIES})")
        for info in entries:
            if info.file_size > _MAX_ENTRY_BYTES:
                continue
            if not info.filename.endswith((".json", ".txt", ".html", ".xml", ".csv")):
                continue
            total += info.file_size
            if total > _MAX_TOTAL_BYTES:
                raise ValueError("zip export uncompresses to too much data")
            chunks.append(archive.read(info).decode("utf-8", errors="replace"))
    if not chunks:
        raise ValueError("no readable entry in the zip export")
    return "\n\n".join(chunks)


def parse_build_text(text: str) -> BuildInfo:
    """Heuristic extraction of build facts from raw text."""
    build = BuildInfo(source="text")
    class_match = re.search(
        r"\b(" + "|".join(KNOWN_CLASSES) + r")\b", text, flags=re.IGNORECASE
    )
    if class_match:
        build.character_class = class_match.group(1).capitalize()
    ascendancy_match = re.search(
        r"ascendancy\s*[:\-]?\s*([A-Z][A-Za-z' ]{2,30})", text, flags=re.IGNORECASE
    )
    if ascendancy_match:
        build.ascendancy = ascendancy_match.group(1).strip()
    level_match = re.search(r"\blevel\s*[:\-]?\s*(\d{1,2})\b", text, flags=re.IGNORECASE)
    if level_match:
        build.level = int(level_match.group(1))
    skills_match = re.search(r"(?:main|key)\s*skills?\s*[:\-]?\s*([^\n]+)", text, flags=re.IGNORECASE)
    if skills_match:
        build.main_skills = [s.strip() for s in skills_match.group(1).split(",") if s.strip()]
    items_match = re.search(r"(?:key|required|core)\s*items?\s*[:\-]?\s*([^\n]+)", text, flags=re.IGNORECASE)
    if items_match:
        build.key_items = [s.strip() for s in items_match.group(1).split(",") if s.strip()]
    return build


def parse_build_json(data: object) -> BuildInfo:
    """Tolerant parsing of a JSON build export (poeplanner-style)."""
    build = BuildInfo(source="json")
    if not isinstance(data, dict):
        return parse_build_text(json.dumps(data))
    for key in ("character_class", "class", "className"):
        value = data.get(key)
        if isinstance(value, str) and value:
            build.character_class = value
            break
    for key in ("ascendancy", "ascendancyName"):
        value = data.get(key)
        if isinstance(value, str) and value:
            build.ascendancy = value
            break
    level = data.get("level")
    if isinstance(level, int):
        build.level = level
    for key in ("main_skills", "skills"):
        value = data.get(key)
        if isinstance(value, list):
            build.main_skills = [str(v) for v in value if isinstance(v, (str, int, float))]
            break
    for key in ("key_items", "items", "uniques"):
        value = data.get(key)
        if isinstance(value, list):
            build.key_items = [str(v) for v in value if isinstance(v, (str, int, float))]
            break
    if not build.character_class and not build.main_skills:
        return parse_build_text(json.dumps(data))
    return build


def parse_build_content(content: str, content_hint: str = "") -> BuildInfo:
    """Parse fetched content: JSON when it looks like JSON, text otherwise."""
    stripped = content.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return parse_build_json(json.loads(stripped))
        except json.JSONDecodeError:
            pass
    build = parse_build_text(content)
    if content_hint:
        build.source = content_hint
    return build
