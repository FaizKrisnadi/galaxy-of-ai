#!/usr/bin/env python3
"""Merge subagent candidate JSON files into the Galaxy of AI catalogue.

Deduplicates against existing records AND within the batch by:
  - record id
  - exact URL (normalised: lowercase, trailing slash stripped)
  - DOI (from doi.org URLs and from any DOI-looking strings in url)
  - normalised title (case/punctuation-insensitive)

Input: research-500/agent-outputs/<glob>.json — each file a JSON array of records with fields:
  id, title, authors, date, institution, type, url, galaxy_topics, access, verification, relevance
Records flagged "lead": true are integrated with their stated metadata-only depth.

Usage: python3 research-500/scripts/merge_batch.py 'research-500/agent-outputs/batch1-*.json'
"""
import glob
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "sources"
CAT = SRC / "catalogue.json"
CSVF = SRC / "catalogue.csv"
GRAPH = SRC / "graph.json"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sources.catalogue_utils import split_topics, write_catalogue

REQUIRED_FIELDS = (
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


def load_valid_topics(graph_path=GRAPH):
    graph = json.loads(pathlib.Path(graph_path).read_text(encoding="utf-8"))
    return {t["id"] for t in graph["topics"]}


VALID_TOPICS = load_valid_topics() if GRAPH.exists() else set()


def norm_title(t):
    t = str(t).lower()
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def norm_url(u):
    return str(u).strip().rstrip("/").lower()


def extract_dois(u):
    u = str(u)
    dois = set()
    if "doi.org/" in u:
        dois.add(u.split("doi.org/")[-1].rstrip("/").lower())
    for m in re.findall(r"10\.\d{4,9}/[^\s\",]+", u):
        dois.add(m.rstrip("./").lower())
    return dois


def coerce_field(value, field_name):
    """Validate and normalise a candidate field to a stripped string, or return None if invalid."""
    if value is None or isinstance(value, bool):
        return None
    if field_name == "authors" and isinstance(value, (list, tuple)):
        parts = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                return None
            parts.append(item.strip())
        text = ", ".join(parts)
        return text or None
    if field_name == "date" and isinstance(value, int):
        return str(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text or None


def load(cat_path=CAT):
    cat = json.loads(pathlib.Path(cat_path).read_text(encoding="utf-8"))
    recs = cat["records"]
    have_ids = {r["id"] for r in recs}
    have_urls = {norm_url(r["url"]) for r in recs}
    have_titles = {norm_title(r["title"]) for r in recs}
    have_dois = set()
    for r in recs:
        have_dois |= extract_dois(r["url"])
    return cat, recs, have_ids, have_urls, have_titles, have_dois


def slugify(title):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:60]


def main(pattern, cat_path=CAT, csv_path=CSVF, graph_path=GRAPH):
    cat, recs, have_ids, have_urls, have_titles, have_dois = load(cat_path)
    valid_topics = load_valid_topics(graph_path)
    before = len(recs)
    files = sorted(glob.glob(pattern))
    if not files:
        print("no files matched", pattern)
        return 1
    stats = {"files": 0, "candidates": 0, "integrated": 0, "dup_url": 0, "dup_title": 0,
             "dup_doi": 0, "dup_id": 0, "invalid": 0, "leads": 0, "bad_topic": []}
    for fp in files:
        try:
            cands = json.loads(pathlib.Path(fp).read_text(encoding="utf-8"))
        except Exception as e:
            print(f"!! {fp}: unparseable JSON: {e}")
            stats["invalid"] += 1
            continue
        if not isinstance(cands, list):
            print(f"!! {fp}: not a JSON array")
            stats["invalid"] += 1
            continue
        stats["files"] += 1
        for c in cands:
            stats["candidates"] += 1
            if not isinstance(c, dict):
                print(f"   invalid (not an object): {str(c)[:60]}")
                stats["invalid"] += 1
                continue
            missing = [k for k in REQUIRED_FIELDS if not c.get(k)]
            if missing:
                print(f"   invalid (missing {missing}): {str(c.get('title'))[:60]}")
                stats["invalid"] += 1
                continue
            cleaned = {}
            bad_fields = []
            for k in ("title", "authors", "date", "institution", "type",
                      "url", "access", "verification", "relevance"):
                val = coerce_field(c.get(k), k)
                if val is None:
                    bad_fields.append(k)
                else:
                    cleaned[k] = val
            if bad_fields:
                print(f"   invalid (bad field types/empty {bad_fields}): {str(c.get('title'))[:60]}")
                stats["invalid"] += 1
                continue
            url = cleaned["url"]
            if not url.lower().startswith(("http://", "https://")):
                print(f"   invalid (url not http): {cleaned['title'][:60]}")
                stats["invalid"] += 1
                continue
            try:
                topics = split_topics(c["galaxy_topics"])
            except TypeError:
                print(f"   invalid (bad galaxy_topics type): {cleaned['title'][:60]}")
                stats["invalid"] += 1
                continue
            if not topics:
                print(f"   invalid (empty galaxy_topics): {cleaned['title'][:60]}")
                stats["invalid"] += 1
                continue
            bad = [t for t in topics if t not in valid_topics]
            if bad:
                stats["bad_topic"].append((cleaned["title"][:50], bad))
                stats["invalid"] += 1
                continue
            nu, nt = norm_url(url), norm_title(cleaned["title"])
            nd = extract_dois(url)
            if nu in have_urls:
                stats["dup_url"] += 1
                continue
            if nt in have_titles:
                stats["dup_title"] += 1
                continue
            if nd & have_dois:
                stats["dup_doi"] += 1
                continue
            raw_id = c.get("id")
            if raw_id is not None and not isinstance(raw_id, str):
                raw_id = str(raw_id)
            rid = (raw_id or "").strip() or slugify(cleaned["title"])
            rid = re.sub(r"[^a-z0-9-]", "-", rid.lower()).strip("-") or "record"
            base = rid
            n = 2
            while rid in have_ids:
                rid = f"{base}-{n}"
                n += 1
            rec = dict(
                id=rid,
                title=cleaned["title"],
                authors=cleaned["authors"],
                date=cleaned["date"],
                institution=cleaned["institution"],
                type=cleaned["type"],
                url=url,
                galaxy_topics=", ".join(topics),
                access=cleaned["access"],
                verification=cleaned["verification"],
                relevance=cleaned["relevance"],
            )
            recs.append(rec)
            have_ids.add(rid)
            have_urls.add(nu)
            have_titles.add(nt)
            have_dois |= nd
            stats["integrated"] += 1
            if c.get("lead"):
                stats["leads"] += 1
    write_catalogue(cat_path, csv_path, cat)
    print(f"\nfiles: {stats['files']}  candidates: {stats['candidates']}")
    print(f"integrated: {stats['integrated']}  (leads: {stats['leads']})")
    print(f"excluded: dup_url {stats['dup_url']}, dup_title {stats['dup_title']}, "
          f"dup_doi {stats['dup_doi']}, invalid {stats['invalid']}, dup_id-recycled (n/a)")
    if stats["bad_topic"]:
        print("bad topics:", stats["bad_topic"][:10])
    print(f"catalogue: {before} -> {len(recs)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "research-500/agent-outputs/*.json"))
