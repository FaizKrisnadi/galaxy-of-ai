#!/usr/bin/env python3
"""Compatibility entry point that delegates to sources/build_topic_sources.py."""
from __future__ import annotations

import pathlib
import sys

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.build_topic_sources import main


if __name__ == "__main__":
    sys.exit(main())
