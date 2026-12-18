#!/usr/bin/env python3
"""Canonical idempotent bridge builder for Galaxy of AI.

Reads sources/catalogue.json and sources/graph.json, classifies every record's
reading-depth tier from record["verification"] via the shared classify_tier()
helper, writes sources/topic_sources.json, and syncs TOPIC_SOURCES and
RESEARCH_LINKS into galaxy.html and active release/preview bundles.
"""
from __future__ import annotations

import argparse
from datetime import date
import json
import pathlib
import re
import sys
from typing import Any, Dict, Iterable, List, Optional

SRC_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SRC_DIR.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.catalogue_utils import (
    INDEXED_TIERS,
    READ_TIERS,
    TIER_ORDER,
    atomic_write_text,
    classify_tier,
    split_topics,
)

DEFAULT_INSTITUTION_ABSENCES = (
    "DAIR \u00b7 Harvard BKC formal papers \u00b7 ETH AI Center papers \u00b7 "
    "Cambridge LCFI items \u00b7 DeepMind per-paper items \u00b7 Meta AI site papers \u00b7 "
    "Vector Institute index \u00b7 RIKEN AIP \u00b7 Tsinghua KEG beyond GLM \u00b7 "
    "Oxford Ethics items"
)

TOPIC_SOURCES_START = "/* ==TOPIC_SOURCES_START== */"
TOPIC_SOURCES_END = "/* ==TOPIC_SOURCES_END== */"
GALAXY_SLIM_FIELDS = ("id", "title", "url", "tier", "tierLabel", "inst", "date")


def tier(verification: Any):
    """Classify a verification string into (tier_code, tier_label)."""
    return classify_tier(verification)


def encode_for_script(value: Any, *, compact: bool = True) -> str:
    """Serialize JSON safely for embedding inside an HTML <script> block."""
    if compact:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    else:
        encoded = json.dumps(value, ensure_ascii=False)
    # Prevent any literal '</script>' or '<!--' sequence from breaking HTML parsing.
    return encoded.replace("</", "<\\/").replace("<!--", "<\\!--")


def build_bridge_data(
    catalogue: Dict[str, Any],
    graph: Dict[str, Any],
    *,
    built_date: Optional[str] = None,
    institution_absences: str = DEFAULT_INSTITUTION_ABSENCES,
) -> Dict[str, Any]:
    """Build the topic_sources.json structure from catalogue.json and graph.json."""
    topics = {t["id"]: t["title"] for t in graph["topics"]}
    by_topic: Dict[str, List[Dict[str, str]]] = {tid: [] for tid in topics}
    records = catalogue["records"]
    unmapped = []
    mapped_record_ids = set()
    read_mapped = 0
    indexed_only_mapped = 0
    other_or_unknown_mapped = 0

    for record in records:
        tier_key, tier_label = classify_tier(record.get("verification", ""))
        topic_ids = split_topics(record.get("galaxy_topics", ""))
        for tid in topic_ids:
            if tid not in by_topic:
                unmapped.append((record.get("id"), tid))
                continue
            by_topic[tid].append(
                {
                    "id": record["id"],
                    "title": record["title"],
                    "url": record["url"],
                    "tier": tier_key,
                    "tierLabel": tier_label,
                    "inst": record.get("institution", ""),
                    "date": record.get("date", ""),
                    "description": record.get("relevance", ""),
                    "verification": record.get("verification", ""),
                }
            )
            mapped_record_ids.add(record["id"])
            if tier_key in READ_TIERS:
                read_mapped += 1
            elif tier_key in INDEXED_TIERS:
                indexed_only_mapped += 1
            else:
                other_or_unknown_mapped += 1

    if unmapped:
        raise ValueError(f"Unknown topic references in catalogue: {unmapped!r}")

    for rows in by_topic.values():
        rows.sort(key=lambda r: (TIER_ORDER.get(r["tier"], 9), r["title"].casefold(), r["id"]))

    zero = [tid for tid, rows in by_topic.items() if not rows]
    total_links = sum(len(rows) for rows in by_topic.values())

    return {
        "built": built_date or date.today().isoformat(),
        "counts": {
            "records_total": len(records),
            "records_mapped": len(mapped_record_ids),
            "topic_record_links": total_links,
            "read_mapped": read_mapped,
            "indexed_only_mapped": indexed_only_mapped,
            "other_or_unknown_mapped": other_or_unknown_mapped,
            "topics_total": len(topics),
            "topics_with_records": sum(1 for rows in by_topic.values() if rows),
            "topics_without_records": len(zero),
        },
        "zeroRecordTopics": zero,
        "institutionAbsences": institution_absences,
        "byTopic": by_topic,
    }


def slim_bridge_for_galaxy(bridge: Dict[str, Any]) -> Dict[str, Any]:
    """Return a display-only bridge snapshot for root galaxy.html (omitting unused long notes)."""
    return {
        "built": bridge["built"],
        "counts": dict(bridge["counts"]),
        "zeroRecordTopics": list(bridge["zeroRecordTopics"]),
        "institutionAbsences": bridge["institutionAbsences"],
        "byTopic": {
            tid: [{k: row[k] for k in GALAXY_SLIM_FIELDS} for row in rows]
            for tid, rows in bridge["byTopic"].items()
        },
    }


def build_research_links(graph: Dict[str, Any], *, include_note: bool = False) -> List[Dict[str, str]]:
    """Extract RESEARCH_LINKS edges from graph.json."""
    keys = ("from", "to", "relation", "kind", "note") if include_note else ("from", "to", "relation", "kind")
    return [{k: edge.get(k, "") for k in keys} for edge in graph["topic_links"]]


def replace_topic_sources_block(html: str, payload: Dict[str, Any], *, compact: bool = True) -> str:
    """Replace or insert the TOPIC_SOURCES block inside an HTML file."""
    replacement = (
        f"{TOPIC_SOURCES_START}\n"
        f"const TOPIC_SOURCES = {encode_for_script(payload, compact=compact)};\n"
        f"{TOPIC_SOURCES_END}"
    )
    pattern = re.escape(TOPIC_SOURCES_START) + r".*?" + re.escape(TOPIC_SOURCES_END)
    updated, count = re.subn(pattern, lambda _m: replacement, html, count=1, flags=re.S)
    if count == 1:
        return updated
    anchor = '"use strict";\n'
    if html.count(anchor) != 1:
        raise ValueError("Could not locate TOPIC_SOURCES markers or unique '\"use strict\";' anchor")
    return html.replace(anchor, anchor + "\n" + replacement + "\n", 1)


def replace_research_links_const(html: str, edges: List[Dict[str, str]]) -> str:
    """Replace the single-line `const RESEARCH_LINKS = [...];` snapshot in an HTML file."""
    encoded = encode_for_script(edges, compact=True)
    pattern = r"(^const RESEARCH_LINKS\s*=\s*)\[[^\n]*\](;\s*$)"
    updated, count = re.subn(
        pattern,
        lambda m: m.group(1) + encoded + m.group(2),
        html,
        count=1,
        flags=re.M,
    )
    if count != 1:
        raise ValueError("Could not locate single-line `const RESEARCH_LINKS = [...];` declaration")
    return updated


def sync_html_snapshot(
    html_path: pathlib.Path,
    bridge: Dict[str, Any],
    graph: Dict[str, Any],
    *,
    slim_sources: bool = False,
    include_link_notes: bool = False,
) -> None:
    """Sync TOPIC_SOURCES and RESEARCH_LINKS into an HTML snapshot file."""
    html = html_path.read_text(encoding="utf-8")
    payload = slim_bridge_for_galaxy(bridge) if slim_sources else bridge
    html = replace_topic_sources_block(html, payload, compact=True)
    edges = build_research_links(graph, include_note=include_link_notes)
    html = replace_research_links_const(html, edges)
    atomic_write_text(html_path, html)


def sync_redesign_preview(
    repo_root: pathlib.Path,
    bridge: Dict[str, Any],
    graph: Dict[str, Any],
) -> None:
    """Refresh redesign-preview data.js, galaxy.html, and connection-evidence.js without overwriting editorial notes."""
    preview_dir = repo_root / "redesign-preview"
    data_path = preview_dir / "data.js"
    galaxy_path = preview_dir / "galaxy.html"
    if not data_path.exists() or not galaxy_path.exists():
        return

    raw = data_path.read_text(encoding="utf-8")
    prefix = "window.DATA="
    if not raw.startswith(prefix):
        raise ValueError(f"Unexpected prefix in {data_path}")
    data = json.loads(raw[len(prefix) :].rstrip(";\r\n"))

    # Prefer hand-written notes from public-release/index.html if present and not already customised.
    public_path = repo_root / "public-release/index.html"
    if public_path.exists():
        public_html = public_path.read_text(encoding="utf-8")
        by_id = {
            record["id"]: record
            for entries in bridge["byTopic"].values()
            for record in entries
        }
        for name in ("READING_NOTES", "AUDIT_NOTES"):
            match = re.search(r"^const " + name + r"\s*=\s*(\{.*\});\s*$", public_html, flags=re.M)
            if match:
                field = "description" if name == "READING_NOTES" else "verification"
                for rid, note in json.loads(match.group(1)).items():
                    rec = by_id.get(rid)
                    if not data[name].get(rid) or (rec is not None and data[name][rid] == rec.get(field)):
                        data[name][rid] = note

    # Fill remaining note gaps from catalogue bridge; preserve existing hand-written notes.
    for entries in bridge["byTopic"].values():
        for record in entries:
            rid = record["id"]
            if not data["READING_NOTES"].get(rid) and record.get("description"):
                data["READING_NOTES"][rid] = record["description"]
            if not data["AUDIT_NOTES"].get(rid) and record.get("verification"):
                data["AUDIT_NOTES"][rid] = record["verification"]

    data["TOPIC_SOURCES"] = bridge
    atomic_write_text(data_path, prefix + encode_for_script(data, compact=True) + ";\n")

    galaxy = galaxy_path.read_text(encoding="utf-8")
    galaxy = replace_topic_sources_block(galaxy, bridge, compact=True)
    galaxy = replace_research_links_const(galaxy, build_research_links(graph, include_note=True))
    for name in ("READING_NOTES", "AUDIT_NOTES"):
        pattern = r"(^const " + name + r"\s*=\s*).*?(;\s*$)"
        encoded_notes = encode_for_script(data[name], compact=True)
        galaxy, count = re.subn(
            pattern,
            lambda m, enc=encoded_notes: m.group(1) + enc + m.group(2),
            galaxy,
            count=1,
            flags=re.M,
        )
        if count != 1:
            raise ValueError(f"Could not locate {name} in {galaxy_path}")
    atomic_write_text(galaxy_path, galaxy)

    evidence_path = preview_dir / "connection-evidence.js"
    if evidence_path.exists():
        edges = build_research_links(graph, include_note=True)
        atomic_write_text(
            evidence_path,
            "window.CONNECTION_EVIDENCE=" + encode_for_script(edges, compact=True) + ";\n",
        )


def sync_all(
    repo_root: pathlib.Path = REPO_ROOT,
    *,
    built_date: Optional[str] = None,
    sync_html: bool = True,
    sync_previews: bool = True,
) -> Dict[str, Any]:
    """Run the full idempotent bridge build and sync across repository targets."""
    src_dir = repo_root / "sources"
    catalogue = json.loads((src_dir / "catalogue.json").read_text(encoding="utf-8"))
    graph = json.loads((src_dir / "graph.json").read_text(encoding="utf-8"))

    # Preserve existing institutionAbsences text if topic_sources.json already defines it.
    bridge_path = src_dir / "topic_sources.json"
    absences = DEFAULT_INSTITUTION_ABSENCES
    if bridge_path.exists():
        existing = json.loads(bridge_path.read_text(encoding="utf-8"))
        if isinstance(existing.get("institutionAbsences"), str) and existing["institutionAbsences"].strip():
            absences = existing["institutionAbsences"]

    bridge = build_bridge_data(
        catalogue,
        graph,
        built_date=built_date,
        institution_absences=absences,
    )
    atomic_write_text(bridge_path, json.dumps(bridge, indent=1, ensure_ascii=False) + "\n")

    if sync_html:
        galaxy_path = repo_root / "galaxy.html"
        if galaxy_path.exists():
            sync_html_snapshot(galaxy_path, bridge, graph, slim_sources=True, include_link_notes=False)

    if sync_previews:
        public_path = repo_root / "public-release/index.html"
        if public_path.exists():
            sync_html_snapshot(public_path, bridge, graph, slim_sources=False, include_link_notes=False)
        sync_redesign_preview(repo_root, bridge, graph)

    return bridge


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild topic_sources.json and sync HTML/preview snapshots.")
    parser.add_argument("--root", type=pathlib.Path, default=REPO_ROOT, help="Repository root directory")
    parser.add_argument("--date", dest="built_date", default=None, help="Override built ISO date (YYYY-MM-DD)")
    parser.add_argument("--no-html", action="store_true", help="Skip syncing root galaxy.html")
    parser.add_argument("--no-previews", action="store_true", help="Skip syncing public-release and redesign-preview")
    args = parser.parse_args(list(argv) if argv is not None else None)

    bridge = sync_all(
        args.root.resolve(),
        built_date=args.built_date,
        sync_html=not args.no_html,
        sync_previews=not args.no_previews,
    )
    c = bridge["counts"]
    print(
        f"records={c['records_mapped']}/{c['records_total']}  "
        f"topic_record_links={c['topic_record_links']}  "
        f"read={c['read_mapped']}  indexed={c['indexed_only_mapped']}  "
        f"unknown={c['other_or_unknown_mapped']}  "
        f"topics={c['topics_with_records']}/{c['topics_total']}  "
        f"zero={bridge['zeroRecordTopics'] or 'none'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
