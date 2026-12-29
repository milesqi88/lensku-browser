#!/usr/bin/env python3
"""Lensku Browser MCP Server launcher (stdio JSON-RPC 2.0).

Equivalent to `python3 lensku_browser.py mcp` or `lensku-browser mcp`.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.mcp_server import main

if __name__ == "__main__":
    main()
