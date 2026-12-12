#!/usr/bin/env python3
"""Compatibility entry point for the handoff module."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.handoff.handoff import main


if __name__ == "__main__":
    raise SystemExit(main())
