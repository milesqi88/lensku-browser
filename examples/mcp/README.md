# MCP Server Setup (AI Agent Integration)

Lensku Browser includes a zero-MCP-SDK **Model Context Protocol (MCP)** stdio server (`src/mcp_server.py`) so AI coding and browser agents (Claude Desktop, Cursor, Antigravity, Codex, Claude Code) can manage isolated browser profiles, test proxies, verify identity consistency, and perform per-seed human-like clicks, typing, IME input, and scrolling.

## Why Pair with `chrome-devtools` MCP?

- Use **`chrome-devtools` MCP** (`--browserUrl http://127.0.0.1:9222`) for read-heavy inspection: navigation, DOM snapshots, screenshots, console, and network requests.
- Use **`lensku-browser` MCP** for isolated profile lifecycle (`list_profiles`, `create_profile`, `update_profile`, `test_proxy`, `open_profile`, `close_profile`, `verify_identity`) and human-like write interactions (`human_click`, `human_type`, `human_type_ime`, `human_scroll`, `human_press_key`).

## Available Tools (13)

| Category | Tools |
|---|---|
| Profile Lifecycle & Proxy | `list_profiles`, `create_profile`, `update_profile`, `test_proxy`, `open_profile`, `close_profile` |
| Inspection & Verification | `list_pages`, `verify_identity` |
| Human-Like Input (Per-Seed) | `human_click`, `human_type`, `human_type_ime`, `human_scroll`, `human_press_key` |

## Client Configuration

### Linux / macOS (Claude Desktop, Cursor, Antigravity, Claude Code)

```json
{
  "mcpServers": {
    "lensku-browser": {
      "command": "/path/to/lensku-browser/.venv/bin/python3",
      "args": ["/path/to/lensku-browser/tools/mcp-server.py"],
      "env": {
        "LENSKU_BROWSER_BIN": "/path/to/chrome"
      }
    }
  }
}
```

Or if installed via `pip install -e .`:

```json
{
  "mcpServers": {
    "lensku-browser": {
      "command": "lensku-browser",
      "args": ["mcp"]
    }
  }
}
```

### Windows

```json
{
  "mcpServers": {
    "lensku-browser": {
      "command": "python",
      "args": ["C:\\path\\to\\lensku-browser\\tools\\mcp-server.py"]
    }
  }
}
```

> Environment variable `LENSKU_MCP_PORT` overrides the default CDP port (`9222`). All proxy passwords are automatically redacted from MCP tool responses.
