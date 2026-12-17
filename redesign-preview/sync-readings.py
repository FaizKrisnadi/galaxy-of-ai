#!/usr/bin/env python3
"""Refresh local redesign-preview reading snapshots via the unified bridge builder."""
from __future__ import annotations

import json
import pathlib
import sys

PREVIEW_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = PREVIEW_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.build_topic_sources import sync_redesign_preview


def main() -> int:
    src_dir = REPO_ROOT / "sources"
    bridge = json.loads((src_dir / "topic_sources.json").read_text(encoding="utf-8"))
    graph = json.loads((src_dir / "graph.json").read_text(encoding="utf-8"))
    sync_redesign_preview(REPO_ROOT, bridge, graph)
    print(
        f"Synced {bridge['counts']['records_mapped']} catalogue records "
        f"across {bridge['counts']['topic_record_links']} topic links"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
