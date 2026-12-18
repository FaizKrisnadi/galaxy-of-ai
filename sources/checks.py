#!/usr/bin/env python3
"""Integrity checks for the Galaxy of AI research foundation and UI snapshots."""
from __future__ import annotations

from collections import Counter
import csv
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

SRC_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SRC_DIR.parent

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.build_topic_sources import (
    TOPIC_SOURCES_END,
    TOPIC_SOURCES_START,
    build_bridge_data,
    build_research_links,
    slim_bridge_for_galaxy,
)
from sources.catalogue_utils import CATALOGUE_CSV_FIELDS, classify_tier, split_topics


def _extract_topic_sources(html: str) -> Optional[Dict[str, Any]]:
    pattern = (
        re.escape(TOPIC_SOURCES_START)
        + r"\s*const TOPIC_SOURCES\s*=\s*(\{.*?\});\s*"
        + re.escape(TOPIC_SOURCES_END)
    )
    match = re.search(pattern, html, flags=re.S)
    if not match:
        return None
    return json.loads(match.group(1))


def _extract_research_links(html: str) -> Optional[List[Dict[str, Any]]]:
    match = re.search(r"^const RESEARCH_LINKS\s*=\s*(\[[^\n]*\]);\s*$", html, flags=re.M)
    if not match:
        return None
    return json.loads(match.group(1))


def _bridge_without_date(bridge: Dict[str, Any]) -> Dict[str, Any]:
    copy = dict(bridge)
    copy.pop("built", None)
    return copy


def _check_html_snapshot(
    path: pathlib.Path,
    expected_bridge: Dict[str, Any],
    expected_links: List[Dict[str, str]],
) -> Tuple[bool, str]:
    if not path.exists():
        return False, "missing file"
    html = path.read_text(encoding="utf-8")
    actual_ts = _extract_topic_sources(html)
    if actual_ts is None:
        return False, "missing TOPIC_SOURCES block"
    ts_ok = _bridge_without_date(actual_ts) == _bridge_without_date(expected_bridge)
    actual_rl = _extract_research_links(html)
    if actual_rl is None:
        return False, "missing RESEARCH_LINKS block"
    rl_ok = actual_rl == expected_links
    if ts_ok and rl_ok:
        return True, f"TOPIC_SOURCES ({actual_ts['counts']['topic_record_links']} links) & RESEARCH_LINKS ({len(actual_rl)} edges) fresh"
    issues = []
    if not ts_ok:
        issues.append("TOPIC_SOURCES stale/mismatched")
    if not rl_ok:
        issues.append(f"RESEARCH_LINKS stale ({len(actual_rl)} vs {len(expected_links)})")
    return False, "; ".join(issues)


def run_checks(repo_root: pathlib.Path = REPO_ROOT, *, quiet: bool = False) -> bool:
    """Run all structural, tier, bridge, and HTML snapshot checks."""
    out = (lambda *_a, **_kw: None) if quiet else print
    ok = True
    src = pathlib.Path(repo_root) / "sources"
    cat = json.loads((src / "catalogue.json").read_text(encoding="utf-8"))
    g = json.loads((src / "graph.json").read_text(encoding="utf-8"))
    recs, topics = cat["records"], {t["id"] for t in g["topics"]}

    # 1 duplicate ids / urls
    id_counts = Counter(r["id"] for r in recs)
    dups = sorted(i for i, n in id_counts.items() if n > 1)
    out(f"1. records: {len(recs)}; duplicate ids: {dups or 'none'}")
    ok &= not dups

    url_counts = Counter(r["url"] for r in recs)
    du = sorted(u for u, n in url_counts.items() if n > 1)
    out(f"2. duplicate urls: {du or 'none'}")
    ok &= not du

    # 2 broken topic refs in links
    bad = [e for e in g["topic_links"] if e["from"] not in topics or e["to"] not in topics]
    out(f"3. topic_links: {len(g['topic_links'])}; broken refs: {len(bad)}")
    ok &= not bad

    # 3 topics have >=1 domain; domains valid
    doms = set(g["domains"])
    bad2 = [t["id"] for t in g["topics"] if not t["domains"] or set(t["domains"]) - doms]
    out(f"4. topics: {len(g['topics'])}; topics w/o valid domain: {bad2 or 'none'}")
    ok &= not bad2
    multi = [t["id"] for t in g["topics"] if len(t["domains"]) > 1]
    out(f"   multi-domain topics: {len(multi)}/{len(g['topics'])}")

    # 4 sources: url + date + verification present; stripped galaxy_topics valid
    miss_url = [r["id"] for r in recs if not str(r.get("url", "")).lower().startswith(("http://", "https://"))]
    miss_date = [r["id"] for r in recs if not str(r.get("date", "")).strip()]
    miss_ver = [r["id"] for r in recs if not str(r.get("verification", "")).strip()]
    badt = []
    empty_topics = []
    for r in recs:
        try:
            tids = split_topics(r.get("galaxy_topics", ""))
        except TypeError:
            badt.append((r["id"], repr(r.get("galaxy_topics"))))
            continue
        if not tids:
            empty_topics.append(r["id"])
        for tid in tids:
            if tid not in topics:
                badt.append((r["id"], tid))
    out(
        f"5. sources missing url: {miss_url or 'none'}; "
        f"missing date: {miss_date or 'none'}; missing verification: {miss_ver or 'none'}"
    )
    out(f"6. source->topic refs broken: {badt or 'none'}; unmapped sources: {empty_topics or 'none'}")
    ok &= not (miss_url or miss_date or miss_ver or badt or empty_topics)

    # 5 access-tier counts via shared classifier
    tiers: Counter = Counter()
    unknown_ids: List[str] = []
    for r in recs:
        code, _label = classify_tier(r.get("verification", ""))
        tiers[code] += 1
        if code == "?":
            unknown_ids.append(r["id"])
    tier_summary = ", ".join(f"{k}={tiers[k]}" for k in ("F", "V", "O", "D", "H", "S", "L", "?") if tiers[k])
    out(f"7. reading-depth tiers: {tier_summary}; unclassified (OTHER/?): {len(unknown_ids)}")
    if unknown_ids:
        out(f"   unclassified record ids: {unknown_ids[:10]}")
    ok &= not unknown_ids

    # 6 csv consistency
    with (src / "catalogue.csv").open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    expected = [{k: str(r.get(k, "")) for k in CATALOGUE_CSV_FIELDS} for r in recs]
    match = fields == list(CATALOGUE_CSV_FIELDS) and rows == expected
    out(f"8. catalogue.csv rows: {len(rows)}; fields match json: {match}")
    ok &= match

    # 7 topic_sources.json parity
    bridge_path = src / "topic_sources.json"
    expected_bridge = None
    if not bridge_path.exists():
        out("9. topic_sources.json: MISSING")
        ok = False
    else:
        actual_bridge = json.loads(bridge_path.read_text(encoding="utf-8"))
        absences = actual_bridge.get("institutionAbsences", "")
        try:
            expected_bridge = build_bridge_data(
                cat,
                g,
                built_date=actual_bridge.get("built"),
                institution_absences=absences,
            )
        except ValueError as exc:
            out(f"9. topic_sources.json parity: False ({exc})")
            ok = False
        else:
            bridge_ok = _bridge_without_date(actual_bridge) == _bridge_without_date(expected_bridge)
            unknown_links = actual_bridge.get("counts", {}).get("other_or_unknown_mapped", 0)
            out(
                f"9. topic_sources.json parity: {bridge_ok}; "
                f"links={actual_bridge.get('counts', {}).get('topic_record_links')}; "
                f"unknown_tier_links={unknown_links}"
            )
            ok &= bridge_ok and unknown_links == 0

    # 8 HTML & preview snapshot freshness
    if expected_bridge is not None:
        links_basic = build_research_links(g, include_note=False)
        links_full = build_research_links(g, include_note=True)
        slim_expected = slim_bridge_for_galaxy(expected_bridge)

        checks = [
            ("galaxy.html", pathlib.Path(repo_root) / "galaxy.html", slim_expected, links_basic),
            ("public-release/index.html", pathlib.Path(repo_root) / "public-release/index.html", expected_bridge, links_basic),
            ("redesign-preview/galaxy.html", pathlib.Path(repo_root) / "redesign-preview/galaxy.html", expected_bridge, links_full),
        ]
        snapshot_ok = True
        details = []
        for label, path, exp_bridge, exp_links in checks:
            if not path.exists():
                continue
            item_ok, msg = _check_html_snapshot(path, exp_bridge, exp_links)
            snapshot_ok &= item_ok
            details.append(f"{label}: {'OK' if item_ok else 'FAIL'} ({msg})")

        data_js = pathlib.Path(repo_root) / "redesign-preview/data.js"
        if data_js.exists():
            raw = data_js.read_text(encoding="utf-8")
            prefix = "window.DATA="
            if raw.startswith(prefix):
                parsed = json.loads(raw[len(prefix) :].rstrip(";\r\n"))
                data_ok = _bridge_without_date(parsed.get("TOPIC_SOURCES", {})) == _bridge_without_date(expected_bridge)
                snapshot_ok &= data_ok
                details.append(f"redesign-preview/data.js: {'OK' if data_ok else 'FAIL'}")
            else:
                snapshot_ok = False
                details.append("redesign-preview/data.js: FAIL (unexpected prefix)")

        evidence_js = pathlib.Path(repo_root) / "redesign-preview/connection-evidence.js"
        if evidence_js.exists():
            raw = evidence_js.read_text(encoding="utf-8")
            prefix = "window.CONNECTION_EVIDENCE="
            if raw.startswith(prefix):
                parsed_edges = json.loads(raw[len(prefix) :].rstrip(";\r\n"))
                ev_ok = parsed_edges == links_full
                snapshot_ok &= ev_ok
                details.append(f"redesign-preview/connection-evidence.js: {'OK' if ev_ok else 'FAIL'}")
            else:
                snapshot_ok = False
                details.append("redesign-preview/connection-evidence.js: FAIL (unexpected prefix)")

        out(f"10. HTML & preview snapshots fresh: {snapshot_ok}")
        for line in details:
            out(f"    - {line}")
        ok &= snapshot_ok

    out("\nRESULT:", "STRUCTURAL CHECKS PASS (source claims not verified)" if ok else "CHECKS FAILED")
    return ok


if __name__ == "__main__":
    sys.exit(0 if run_checks() else 1)
