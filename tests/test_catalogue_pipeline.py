#!/usr/bin/env python3
"""Unit tests for catalogue tier classification, merge_batch, bridge sync, and checks."""
from __future__ import annotations

import csv
from datetime import date
import importlib.util
import json
import pathlib
import sys
import tempfile
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.build_topic_sources import (
    TOPIC_SOURCES_END,
    TOPIC_SOURCES_START,
    build_bridge_data,
    sync_all,
)
from sources.catalogue_utils import (
    CATALOGUE_CSV_FIELDS,
    classify_tier,
    split_topics,
    write_catalogue,
)
from sources.checks import run_checks


def _load_merge_batch():
    script_path = REPO_ROOT / "research-500/scripts/merge_batch.py"
    spec = importlib.util.spec_from_file_location("merge_batch", script_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


MERGE_BATCH = _load_merge_batch()


def _sample_graph():
    return {
        "domains": {"how": "How AI works", "governance": "Governance"},
        "topics": [
            {"id": "how/models", "title": "Models", "domains": ["how"], "world": "how"},
            {"id": "governance/rules", "title": "Rules", "domains": ["governance"], "world": "governance"},
        ],
        "topic_links": [
            {
                "from": "how/models",
                "to": "governance/rules",
                "relation": "models meet rules",
                "kind": "sourced",
                "note": "Grounded in test record.",
            }
        ],
    }


def _sample_record(**overrides):
    rec = {
        "id": "rec-1",
        "title": "Sample Study",
        "authors": "A. Author",
        "date": "2026-01-01",
        "institution": "Test Institute",
        "type": "paper",
        "url": "https://doi.org/10.1234/sample.1",
        "galaxy_topics": "how/models, governance/rules",
        "access": "open",
        "verification": "Abstract read via OpenAlex API record 2026-11-05 (publisher abstract); full text not read.",
        "relevance": "Relevant to models and rules.",
    }
    rec.update(overrides)
    return rec


def _make_html_fixture(include_notes: bool = False) -> str:
    notes = ""
    if include_notes:
        notes = "\nconst AUDIT_NOTES = {};\nconst READING_NOTES = {};\n"
    return (
        "<!doctype html><html><body><script>\n"
        '"use strict";\n'
        f"{TOPIC_SOURCES_START}\n"
        "const TOPIC_SOURCES = {};\n"
        f"{TOPIC_SOURCES_END}\n"
        "const RESEARCH_LINKS = [];\n"
        f"{notes}"
        "</script></body></html>\n"
    )


class TestClassifyTier(unittest.TestCase):
    def test_known_tier_categories(self):
        cases = [
            ("FULL TEXT read (HTML) 2026-11-02", "F"),
            ("full PDF obtained", "F"),
            ("Full veto message read 2026-11-05", "F"),
            ("official statistics page supplied by Faiz", "O"),
            ("Abstract read via OpenAlex API record 2026-11-05 (publisher abstract); full text not read.", "V"),
            ("ABSTRACT (first ~600 characters as delivered by the Crossref API) read 2026-11-05", "V"),
            ("verified at origin 2026-11-01", "V"),
            ("Discovery Engine snapshot 2026-10-31", "D"),
            ("handoff-verified metadata (2026-10-31); publication page blocked", "H"),
            ("located via targeted web search 2026-11-01", "S"),
            ("metadata from institution list, read 2026-11-01 (abstract not read)", "L"),
            ("Metadata only (lead): publisher returned 403; title read on index", "L"),
            ("Lead: primary page blocked; secondary summary read in full", "L"),
            ("ACCESS FAILURE 2026-11-02: PDF timed out", "L"),
            ("", "?"),
            ("completely unrecognized note", "?"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                code, _label = classify_tier(text)
                self.assertEqual(code, expected)

    def test_live_catalogue_has_zero_unknown_tiers(self):
        cat = json.loads((REPO_ROOT / "sources/catalogue.json").read_text(encoding="utf-8"))
        unknown = [r["id"] for r in cat["records"] if classify_tier(r.get("verification", ""))[0] == "?"]
        self.assertEqual(unknown, [])


class TestMergeBatch(unittest.TestCase):
    def test_extract_dois_handles_caret_and_trailing_dot(self):
        # Regression test: stray '^' in negated class previously split DOIs containing '^'.
        dois = MERGE_BATCH.extract_dois("https://example.org/ref/10.1000/abc^def.1.")
        self.assertIn("10.1000/abc^def.1", dois)
        dois2 = MERGE_BATCH.extract_dois("https://doi.org/10.1109/TPAMI.2024.3367329/")
        self.assertEqual(dois2, {"10.1109/tpami.2024.3367329"})

    def test_dedup_validation_coercion_and_atomic_csv_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            src = root / "sources"
            src.mkdir()
            cat_path = src / "catalogue.json"
            csv_path = src / "catalogue.csv"
            graph_path = src / "graph.json"
            graph_path.write_text(json.dumps(_sample_graph()), encoding="utf-8")

            existing = _sample_record()
            write_catalogue(cat_path, csv_path, {"project": "test", "records": [existing], "counts": {"total": 1}})

            batch_path = root / "batch.json"
            candidates = [
                # Duplicate URL (trailing slash + uppercase)
                _sample_record(id="dup-url", title="Different Title", url="HTTPS://DOI.ORG/10.1234/SAMPLE.1/"),
                # Duplicate DOI embedded in non-doi.org URL
                _sample_record(id="dup-doi", title="Another Title", url="https://publisher.example/article/10.1234/sample.1"),
                # Duplicate normalised title
                _sample_record(id="dup-title", title="sample, study!", url="https://example.org/unique-url"),
                # Non-dict item and bad non-string field types must not raise AttributeError
                "not-a-dict",
                _sample_record(id="bad-title", title=12345, url="https://example.org/bad-title"),
                _sample_record(id="bad-url", title="Bad URL Type", url=["https://example.org/list"]),
                _sample_record(id="bad-topic", title="Bad Topic", url="https://example.org/bad-topic", galaxy_topics="how/models,no/such"),
                # Valid record: list authors, int date, comma-without-space topics, colliding id
                _sample_record(
                    id="rec-1",
                    title="Fresh Paper",
                    authors=["Ada Lovelace", "Grace Hopper"],
                    date=2026,
                    url="https://example.org/fresh-paper",
                    galaxy_topics="how/models,governance/rules",
                ),
            ]
            batch_path.write_text(json.dumps(candidates), encoding="utf-8")

            rc = MERGE_BATCH.main(str(batch_path), cat_path=cat_path, csv_path=csv_path, graph_path=graph_path)
            self.assertEqual(rc, 0)

            updated_cat = json.loads(cat_path.read_text(encoding="utf-8"))
            self.assertEqual(updated_cat["counts"]["total"], 2)
            self.assertEqual(len(updated_cat["records"]), 2)
            added = updated_cat["records"][1]
            self.assertEqual(added["id"], "rec-1-2")
            self.assertEqual(added["authors"], "Ada Lovelace, Grace Hopper")
            self.assertEqual(added["date"], "2026")
            self.assertEqual(added["galaxy_topics"], "how/models, governance/rules")

            with csv_path.open(encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)
            self.assertEqual(list(rows[0].keys()), list(CATALOGUE_CSV_FIELDS))
            self.assertEqual(rows[1]["id"], "rec-1-2")
            self.assertEqual(list(src.glob("*.tmp")), [])


class TestBridgeSyncAndChecks(unittest.TestCase):
    def test_split_topics_strips_without_requiring_spaces(self):
        self.assertEqual(split_topics("how/models,governance/rules , "), ["how/models", "governance/rules"])
        self.assertEqual(split_topics([" how/models ", ""]), ["how/models"])

    def test_build_bridge_data_fields_date_and_unknown_topic_error(self):
        graph = _sample_graph()
        rec = _sample_record(galaxy_topics="how/models,governance/rules")
        bridge = build_bridge_data({"records": [rec]}, graph)
        self.assertEqual(bridge["built"], date.today().isoformat())
        self.assertEqual(bridge["counts"]["topic_record_links"], 2)
        self.assertEqual(bridge["counts"]["read_mapped"], 2)
        self.assertEqual(bridge["counts"]["other_or_unknown_mapped"], 0)
        entry = bridge["byTopic"]["how/models"][0]
        self.assertEqual(entry["tier"], "V")
        self.assertEqual(entry["description"], rec["relevance"])
        self.assertEqual(entry["verification"], rec["verification"])

        bad_rec = _sample_record(galaxy_topics="how/models,invalid/topic")
        with self.assertRaises(ValueError):
            build_bridge_data({"records": [bad_rec]}, graph)

    def test_sync_all_idempotency_script_escaping_and_checks_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            src = root / "sources"
            pub = root / "public-release"
            prev = root / "redesign-preview"
            for d in (src, pub, prev):
                d.mkdir()

            graph = _sample_graph()
            (src / "graph.json").write_text(json.dumps(graph), encoding="utf-8")
            rec = _sample_record(
                title="Testing </script> Escaping",
                galaxy_topics="how/models,governance/rules",
            )
            write_catalogue(src / "catalogue.json", src / "catalogue.csv", {"project": "test", "records": [rec], "counts": {"total": 1}})

            (root / "galaxy.html").write_text(_make_html_fixture(), encoding="utf-8")
            (pub / "index.html").write_text(_make_html_fixture(), encoding="utf-8")
            (prev / "galaxy.html").write_text(_make_html_fixture(include_notes=True), encoding="utf-8")
            (prev / "data.js").write_text(
                "window.DATA=" + json.dumps({"READING_NOTES": {}, "AUDIT_NOTES": {}, "TOPIC_SOURCES": {}}) + ";\n",
                encoding="utf-8",
            )
            (prev / "connection-evidence.js").write_text("window.CONNECTION_EVIDENCE=[];\n", encoding="utf-8")

            sync_all(root, built_date="2026-12-17")
            galaxy_html_1 = (root / "galaxy.html").read_text(encoding="utf-8")
            self.assertNotIn("Testing </script>", galaxy_html_1)
            self.assertIn("Testing <\\/script>", galaxy_html_1)

            # Second run must be byte-for-byte identical
            sync_all(root, built_date="2026-12-17")
            self.assertEqual(galaxy_html_1, (root / "galaxy.html").read_text(encoding="utf-8"))

            # Structural and snapshot checks must pass
            self.assertTrue(run_checks(root, quiet=True))

            # Drift in RESEARCH_LINKS must be caught by checks.py
            (root / "galaxy.html").write_text(
                galaxy_html_1.replace("models meet rules", "stale relation"),
                encoding="utf-8",
            )
            self.assertFalse(run_checks(root, quiet=True))

            # Restore and verify comma-without-space bad topic is caught by checks.py
            sync_all(root, built_date="2026-12-17")
            bad_cat = json.loads((src / "catalogue.json").read_text(encoding="utf-8"))
            bad_cat["records"][0]["galaxy_topics"] = "how/models,typo/topic"
            write_catalogue(src / "catalogue.json", src / "catalogue.csv", bad_cat)
            self.assertFalse(run_checks(root, quiet=True))

            # Verify unclassified '?' tier is caught by checks.py
            bad_cat["records"][0]["galaxy_topics"] = "how/models, governance/rules"
            bad_cat["records"][0]["verification"] = "mystery note with no tier keywords"
            write_catalogue(src / "catalogue.json", src / "catalogue.csv", bad_cat)
            sync_all(root, built_date="2026-12-17")
            self.assertFalse(run_checks(root, quiet=True))

            # Verify catalogue.csv drift is caught by checks.py
            bad_cat["records"][0]["verification"] = rec["verification"]
            write_catalogue(src / "catalogue.json", src / "catalogue.csv", bad_cat)
            sync_all(root, built_date="2026-12-17")
            self.assertTrue(run_checks(root, quiet=True))
            (src / "catalogue.csv").write_text("id,title\n", encoding="utf-8")
            self.assertFalse(run_checks(root, quiet=True))

    def test_live_repository_checks_pass(self):
        self.assertTrue(run_checks(REPO_ROOT, quiet=True))


if __name__ == "__main__":
    unittest.main()
