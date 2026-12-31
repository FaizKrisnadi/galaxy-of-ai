#!/usr/bin/env python3
"""Tests that the README counts and domain list match the data, and that the topic graph is consistent."""
from __future__ import annotations
import csv
import json
import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCES = REPO_ROOT / "sources"


def _load_graph():
    return json.loads((SOURCES / "graph.json").read_text(encoding="utf-8"))


def _load_topics_csv():
    with (SOURCES / "topics.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_catalogue_csv():
    with (SOURCES / "catalogue.csv").open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class TestReadmeMatchesData(unittest.TestCase):
    def setUp(self):
        self.readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.graph = _load_graph()

    def test_badge_counts_match_source_files(self):
        records = len(_load_catalogue_csv())
        topics = len(_load_topics_csv())
        domains = len(self.graph["domains"])
        links = len(self.graph["topic_links"])

        record_badge = re.search(r"source_records-([\d,]+)-", self.readme)
        topic_badge = re.search(r"topics-(\d+)_\u00b7_(\d+)_domains", self.readme)
        link_badge = re.search(r"topic_links-(\d+)-", self.readme)

        self.assertIsNotNone(record_badge, "README is missing the source records badge")
        self.assertIsNotNone(topic_badge, "README is missing the topics badge")
        self.assertIsNotNone(link_badge, "README is missing the topic links badge")

        self.assertEqual(int(record_badge.group(1).replace(",", "")), records)
        self.assertEqual(int(topic_badge.group(1)), topics)
        self.assertEqual(int(topic_badge.group(2)), domains)
        self.assertEqual(int(link_badge.group(1)), links)

    def test_domain_list_names_every_graph_domain(self):
        labels = list(self.graph["domains"].values())
        self.assertEqual(len(labels), 7)
        missing = [label for label in labels if f"**{label}**" not in self.readme]
        self.assertEqual(missing, [])

    def test_domain_list_has_one_bullet_per_domain(self):
        section = self.readme.split("The map has seven domains", 1)
        self.assertEqual(len(section), 2, "README is missing the domain list intro")
        block = section[1].split("These areas overlap", 1)[0]
        bullets = [line for line in block.splitlines() if line.startswith("- ")]
        self.assertEqual(len(bullets), len(self.graph["domains"]))


class TestTopicGraph(unittest.TestCase):
    def setUp(self):
        self.graph = _load_graph()
        self.topics = self.graph["topics"]
        self.links = self.graph["topic_links"]

    def test_topics_csv_matches_graph_topics(self):
        rows = _load_topics_csv()
        self.assertEqual(len(rows), len(self.topics))
        by_id = {row["id"]: row for row in rows}
        self.assertEqual(len(by_id), len(rows), "topics.csv has duplicate ids")
        for topic in self.topics:
            with self.subTest(topic=topic["id"]):
                row = by_id[topic["id"]]
                self.assertEqual(row["title"], topic["title"])
                self.assertEqual(row["world"], topic["world"])
                self.assertEqual(row["domains"].split(";"), topic["domains"])

    def test_topic_domains_and_worlds_are_known(self):
        domains = set(self.graph["domains"])
        ids = [topic["id"] for topic in self.topics]
        self.assertEqual(len(ids), len(set(ids)), "graph has duplicate topic ids")
        for topic in self.topics:
            with self.subTest(topic=topic["id"]):
                self.assertTrue(topic["domains"], "topic has no domain")
                self.assertTrue(set(topic["domains"]) <= domains)
                self.assertIn(topic["world"], domains)
                self.assertIn(topic["world"], topic["domains"])

    def test_links_are_well_formed(self):
        ids = {topic["id"] for topic in self.topics}
        seen = set()
        for link in self.links:
            with self.subTest(link=(link["from"], link["to"])):
                self.assertIn(link["from"], ids)
                self.assertIn(link["to"], ids)
                self.assertNotEqual(link["from"], link["to"])
                self.assertIn(link["kind"], {"sourced", "association"})
                self.assertTrue(link["relation"].strip())
                self.assertTrue(link["note"].strip())
                pair = (link["from"], link["to"])
                self.assertNotIn(pair, seen, "duplicate link")
                seen.add(pair)


if __name__ == "__main__":
    unittest.main()
