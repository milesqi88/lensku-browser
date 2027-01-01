# Lensku Browser Documentation

Welcome to the technical documentation for **Lensku Browser** (`milesqi88/lensku-browser`, Apache License 2.0) — an open-source, auditable Chromium `149.0.7827.200` anti-detection patch set, cross-platform Profile Manager, local WebUI, authenticated loopback proxy relay, verification suite, and 13-tool MCP server built for data collection engineers, browser automation developers, and AI agents.

---

## Deep Technical Guides (EN & 中文)

| Topic | English (Canonical) | 简体中文 | Scope |
|---|---|---|---|
| **Architecture & Design** | [`architecture.md`](architecture.md) | [`architecture.zh-CN.md`](architecture.zh-CN.md) | Pragmatic engineering rationale, minimal 12-patch model vs JS injection / opaque forks, single-source consistency across browser/renderer/Worker/Canvas/Audio/WebRTC, cross-platform Profile Store & atomic leases, stdin-only proxy relay, loopback WebUI security, 13-tool MCP architecture, and compliant packaging |
| **12 Patches, Fingerprints & Verification** | [`patches-and-fingerprints.md`](patches-and-fingerprints.md) | [`patches-and-fingerprints.zh-CN.md`](patches-and-fingerprints.zh-CN.md) | File-by-file breakdown of all 12 pure-BSD patches (`0001`–`0008`, `0010`–`0012`, `0017`), all 6 device presets & flag invariants, `--disable-field-trial-config` JA4 impact, zero-external-network verification suite (`local-verify`, `fp-regress`, `golden-snapshot`, `lab-server`, `self_verify`), and explicit Wave 1 boundaries |
| **CLI, WebUI, Proxy Relay & 13-Tool MCP** | [`cli-webui-and-mcp.md`](cli-webui-and-mcp.md) | [`cli-webui-and-mcp.zh-CN.md`](cli-webui-and-mcp.zh-CN.md) | Complete reference for all 16 CLI subcommands and `--json` schemas, WebUI workflows & security model, Playwright/Puppeteer/CDP integration, Docker/WSL2 & Windows `.bat` launchers, all 13 MCP tools + `human_input.py`, and troubleshooting |

---

## AI Agent Reference (Single-File)

- [`ai-reference.md`](ai-reference.md) — High-density, zero-fluff English reference designed for LLMs and AI coding agents (published at `https://lensku.com/llms/browser.txt`): capability boundaries, task → CLI/MCP decision table, compact dictionary of all 16 CLI subcommands, 13 MCP tools, 12 patches, and 6 presets, exact `--json` schemas, and standard agent workflows.

---

## Companion Guides & Examples

- [`examples/mcp/README.md`](../examples/mcp/README.md) — Ready-to-paste `mcpServers` configurations for Claude Desktop, Cursor, Antigravity, and Claude Code / Codex (Linux, macOS, and Windows).
- [`examples/automation/README.md`](../examples/automation/README.md) — Minimal Playwright (`connect_over_cdp`), Puppeteer (`puppeteer.connect`), and raw CDP scripts.
- [`examples/local-verify/run_demo.py`](../examples/local-verify/run_demo.py) — 3-minute zero-external-network verification demo comparing two isolated profiles and restart determinism.

---

## Repository Policies & Agent Contracts

- [`README.md`](../README.md) · [`README.zh-CN.md`](../README.zh-CN.md) — Project overview and 1-click AI Agent quick start.
- [`AGENTS.md`](../AGENTS.md) · [`llms.txt`](../llms.txt) · [`skills/lensku-browser/SKILL.md`](../skills/lensku-browser/SKILL.md) — AI agent operating contract and installable skill manifest.
- [`SECURITY.md`](../SECURITY.md) — Vulnerability disclosure policy and local security boundaries.
- [`LICENSE`](../LICENSE) · [`NOTICE`](../NOTICE) · [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md) — Apache-2.0 licensing, upstream BSD-2/BSD-3 patch matrix, and non-distribution notices.
