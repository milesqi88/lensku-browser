#!/usr/bin/env python3
"""Lensku Browser local Profile Manager WebUI launcher.

Equivalent to `python3 lensku_browser.py webui [--port 8760] [--open]`.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.webui import main

if __name__ == "__main__":
    main()
