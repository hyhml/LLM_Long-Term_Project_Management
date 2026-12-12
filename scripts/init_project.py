#!/usr/bin/env python3
"""Compatibility entry point for the bootstrap module."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.bootstrap.init_project import SKILL_RE, TEMPLATE_ROOT, discovery_result, main, render


if __name__ == "__main__":
    raise SystemExit(main())
