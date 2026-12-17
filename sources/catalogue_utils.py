#!/usr/bin/env python3
"""Shared helpers for Galaxy of AI catalogue storage, topic parsing, and reading-depth tiers."""
from __future__ import annotations

import csv
import json
import os
import pathlib
import tempfile
from typing import Any, Dict, Iterable, List, Sequence, Tuple

CATALOGUE_CSV_FIELDS: Tuple[str, ...] = (
    "id",
    "title",
    "authors",
    "date",
    "institution",
    "type",
    "url",
    "galaxy_topics",
    "access",
    "verification",
    "relevance",
)

TIER_ORDER: Dict[str, int] = {
    "F": 0,
    "V": 1,
    "O": 2,
    "D": 3,
    "H": 4,
    "S": 5,
    "L": 6,
    "?": 7,
}

READ_TIERS = frozenset({"F", "V", "O"})
INDEXED_TIERS = frozenset({"L", "S", "H", "D"})


def split_topics(raw: Any) -> List[str]:
    """Split a comma-delimited topic string (or list of strings) into stripped topic IDs."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        items: Iterable[Any] = raw
    elif isinstance(raw, str):
        items = raw.split(",")
    else:
        raise TypeError(f"galaxy_topics must be a string or list, got {type(raw).__name__}")
    out: List[str] = []
    for item in items:
        if not isinstance(item, str):
            item = str(item)
        cleaned = item.strip()
        if cleaned:
            out.append(cleaned)
    return out


def classify_tier(verification: Any) -> Tuple[str, str]:
    """Classify a catalogue record's verification note into (tier_code, tier_label)."""
    if not isinstance(verification, str) or not verification.strip():
        return ("?", "provenance unclear")
    vl = verification.strip().lower()

    def has(*pats: str) -> bool:
        return any(p in vl for p in pats)

    # 1. Explicit non-origin / metadata-only / lead prefixes take precedence so
    #    notes mentioning blocked origin pages or secondary summaries are never
    #    overstated as primary-source reads.
    if vl.startswith("handoff"):
        return ("H", "handoff-verified metadata (not read)")
    if vl.startswith("discovery"):
        return ("D", "Discovery Engine snapshot (not human-verified)")
    if vl.startswith("located via"):
        return ("S", "located via search (not read)")
    if vl.startswith(("metadata only", "metadata from", "lead:", "access failure", "secondary-source")):
        return ("L", "indexed only \u2014 not read")

    # 2. Official statistics independently verified
    if has("official statistics page"):
        return ("O", "official statistic (independently checked)")

    # 3. Full or substantive partial text read
    if has(
        "full text (arxiv html) read",
        "partial full text (arxiv html) read",
        "full pdf obtained",
        "full pdf read",
        "full text read",
        "full-text read",
        "full report text read",
        "full 39-page report read",
        "full article read",
        "full veto message read",
        "full bulletin text read",
        "full guidance (",
        "adopted resolution text",
        "read the full",
        "read in full",
        "full note read",
        "full announcement text read",
        "full chinese announcement text read",
        "full english translation",
        "substantive read",
        "selected sections read",
        "partial read",
        "essay read at origin",
        "chapter 2 text read",
        "methods and full findings read",
    ):
        return ("F", "full or partial text read")

    # 4. Verified or read at origin (abstract, summary, landing/dataset/doc page, extracted PDF pages)
    if has(
        "verified at origin",
        "verified-at-origin",
        "executive summary",
        "dataset page read",
        "publication page",
        "abstract read",
        "abstract (first",
        "abstract (structured",
        "abstract and ",
        "abstract, ",
        "abstract verified",
        "page read",
        "read at origin",
        "summary read",
        "press release",
        "news release",
        "methodology page inspected",
        "front matter read",
        "pdf read at origin",
        "report pdf read",
        "launch post",
        "openalex record",
        "webfetch",
        "pypdf",
        "read the ",
        "read on ",
        "read from ",
        "read via ",
        "read in ",
        "overview",
        "announcement read",
        "afiss document",
        "framework pdf",
    ):
        return ("V", "verified/read at origin (not full text)")

    # 5. Fallback non-read provenance markers anywhere in the note
    if has("discovery engine"):
        return ("D", "Discovery Engine snapshot (not human-verified)")
    if has("handoff"):
        return ("H", "handoff-verified metadata (not read)")
    if has("located via"):
        return ("S", "located via search (not read)")
    if has("metadata from", "index", "verified against"):
        return ("L", "indexed only \u2014 not read")

    return ("?", "provenance unclear")


def _target_mode(path: pathlib.Path, default: int = 0o644) -> int:
    try:
        return os.stat(path).st_mode & 0o777
    except FileNotFoundError:
        return default


def atomic_write_text(
    path: pathlib.Path,
    text: str,
    *,
    encoding: str = "utf-8",
    newline: str | None = None,
) -> None:
    """Write text to path atomically via a same-directory temp file and os.replace()."""
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = _target_mode(path)
    if mode == 0o600:
        mode = 0o644
    fd, tmp_name = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline=newline) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def write_catalogue(
    cat_path: pathlib.Path,
    csv_path: pathlib.Path,
    catalogue: Dict[str, Any],
    *,
    csv_fields: Sequence[str] = CATALOGUE_CSV_FIELDS,
) -> None:
    """Atomically write catalogue.json and regenerate catalogue.csv in lockstep."""
    cat_path = pathlib.Path(cat_path)
    csv_path = pathlib.Path(csv_path)
    records = catalogue.get("records", [])
    counts = catalogue.get("counts")
    if not isinstance(counts, dict):
        counts = {}
        catalogue["counts"] = counts
    counts["total"] = len(records)

    json_text = json.dumps(catalogue, indent=1, ensure_ascii=False) + "\n"
    atomic_write_text(cat_path, json_text)

    csv_path.parent.mkdir(parents=True, exist_ok=True)
    mode = _target_mode(csv_path)
    if mode == 0o600:
        mode = 0o644
    fd, tmp_name = tempfile.mkstemp(
        dir=str(csv_path.parent),
        prefix=f".{csv_path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(csv_fields))
            writer.writeheader()
            for record in records:
                writer.writerow({k: str(record.get(k, "")) for k in csv_fields})
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, csv_path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
