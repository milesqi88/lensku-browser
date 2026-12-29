#!/usr/bin/env python3
"""Lensku Browser MCP Server (stdio JSON-RPC 2.0, zero MCP SDK dependency).

Exposes profile lifecycle, proxy probing, CDP identity self-verification, and
per-seed human-like input tools for AI agents (Claude Desktop, Cursor,
Antigravity, Codex, etc.).

Design:
  - Pairs naturally with `chrome-devtools` MCP on the same CDP port (default
    9222, configurable via `LENSKU_MCP_PORT`): use `chrome-devtools` MCP for
    read-heavy operations (navigation, snapshots, screenshots, network) and
    Lensku Browser MCP for isolated profile lifecycle, self-verification, and
    human-like write actions (`human_click`, `human_type`, `human_scroll`, etc.).
  - Zero third-party dependencies for profile management and proxy probing;
    `websocket-client` is imported lazily only for live CDP page tools.
  - All proxy credentials are redacted before returning tool output.

Usage:
  python3 lensku_browser.py mcp
  python3 tools/mcp-server.py
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
import urllib.request

from . import profile_store as store
from . import proxy_relay
from . import self_verify
from .device_profiles import PRESETS
from .human_input import HumanInput

PROTOCOL_VERSION = "2025-06-18"
SERVER_VERSION = "0.2.0"
AGENT_PORT = int(os.environ.get("LENSKU_MCP_PORT", "9222"))


class CDPError(Exception):
    """Actionable CDP connection or page selection error."""


class Page:
    """Short-lived CDP page connection targeting a specific tab or the first open page."""

    def __init__(self, port: int = AGENT_PORT, page: str | None = None):
        try:
            import websocket
        except ImportError as e:
            raise CDPError(
                "Missing dependency `websocket-client`. Install with `uv sync` or `pip install -e .`."
            ) from e

        pages = list_page_targets(port)
        if not pages:
            raise CDPError(f"No page targets available on CDP port {port}.")
        if page:
            hit = [t for t in pages if t["id"] == page or page in t.get("url", "")]
            if not hit:
                raise CDPError(
                    f"No page matched targetId or URL substring {page!r}. Open pages:\n"
                    + _format_pages(pages)
                    + "\nCall list_pages to inspect targets, or omit `page` to use the first tab."
                )
            target = hit[0]
        else:
            target = pages[0]
        self.port = port
        self.ws = websocket.create_connection(
            target["webSocketDebuggerUrl"],
            timeout=30,
            header=["Origin: http://127.0.0.1"],
        )
        self.id = target["id"]
        self.title = target.get("title", "")
        self.url = target.get("url", "")
        self._id = 0

    def send(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        mine = self._id
        self.ws.send(json.dumps({"id": mine, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mine:
                if "error" in msg:
                    raise CDPError(f"{method} failed: {msg['error'].get('message')}")
                return msg.get("result", {})

    def send_nowait(self, method: str, params: dict | None = None) -> None:
        self._id += 1
        self.ws.send(json.dumps({"id": self._id, "method": method, "params": params or {}}))

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def list_page_targets(port: int = AGENT_PORT) -> list[dict]:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as resp:
            targets = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        raise CDPError(
            f"Cannot reach CDP port {port}: {e}. Launch a profile first with `open_profile`."
        ) from e
    return [t for t in targets if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]


def _format_pages(pages: list[dict]) -> str:
    return "\n".join(
        f"  {t['id']} | {t.get('url', '')[:80]} | {t.get('title', '')[:50]}"
        for t in pages
    )


_mouse_pos: dict[int, tuple[float, float]] = {}
_seed: dict[int, str] = {}
_current_profile: dict[int, str] = {}


def with_page(fn, page_sel: str | None = None, port: int = AGENT_PORT):
    p = Page(port=port, page=page_sel)
    try:
        seed = _seed.get(p.port)
        if seed is None:
            name = _current_profile.get(p.port) or store.occupant_of_port(p.port)
            if name:
                try:
                    seed = store.load(name).seed
                    _seed[p.port] = seed
                    _current_profile.setdefault(p.port, name)
                except Exception:
                    pass
        hi = HumanInput(p.send, seed=seed, send_nowait=p.send_nowait)
        pos = _mouse_pos.get(p.port)
        if pos is None:
            v = p.send(
                "Runtime.evaluate",
                {"expression": "[innerWidth/2, innerHeight/2]", "returnByValue": True},
            )["result"]["value"]
            pos = (float(v[0]), float(v[1]))
        hi.x, hi.y = pos
        try:
            return fn(hi, p)
        finally:
            _mouse_pos[p.port] = (hi.x, hi.y)
    finally:
        p.close()


# ---------------------------------------------------------------- Tool handlers
def t_list_profiles(_a: dict) -> str:
    rows = store.list_view()
    if not rows:
        return (
            "No profiles found. Create one with `create_profile`, "
            "`lensku-browser create`, or `lensku-browser webui --open`."
        )
    out = ["NAME | PRESET | OS | TIMEZONE | LANG | PROXY | STATE"]
    for r in rows:
        if r.get("error"):
            out.append(f"{r['name']} | (corrupted: {r['error']})")
            continue
        run = (
            f"running pid={r['running']['pid']}"
            + (f" cdp={r['running']['port']}" if r["running"].get("port") else "")
            + (f" relay=:{r['running']['relay_port']}" if r["running"].get("relay_port") else "")
            if r["running"]
            else "idle"
        )
        warn = f" [{r['warnings']} warn]" if r["warnings"] else ""
        proxy = r["proxy"] or "direct"
        if r.get("proxy_has_auth"):
            proxy = f"[auth] {proxy}"
        out.append(
            f"{r['name']} | {r['preset']} | {r['os']} | {r['timezone']} | "
            f"{r['accept_lang']} | {proxy} | {run}{warn}"
        )
    out.append("")
    out.append("Note: proxy passwords are always masked. Ask the user before picking an account profile.")
    return "\n".join(out)


def t_create_profile(a: dict) -> str:
    name = str(a["name"]).strip()
    preset = str(a["preset"]).strip()
    prof = store.create(
        name,
        preset,
        proxy=(str(a["proxy"]).strip() or None) if a.get("proxy") else None,
        timezone=(str(a["timezone"]).strip() or None) if a.get("timezone") else None,
        accept_lang=(str(a["accept_lang"]).strip() or None) if a.get("accept_lang") else None,
    )
    v = store.view(prof.name)
    warns = v["warnings"]
    lines = [
        f"Created profile `{prof.name}` (preset={prof.preset}, os={prof.os}, seed={prof.seed}).",
        f"Timezone: {prof.tz()} | Lang: {prof.lang()} | Proxy: {v['proxy_masked'] or 'direct'}",
    ]
    if warns:
        lines.append("Warnings: " + "; ".join(warns))
    return "\n".join(lines)


def t_update_profile(a: dict) -> str:
    name = str(a["name"]).strip()
    fields = {}
    for k in ("proxy", "timezone", "accept_lang", "webrtc_policy"):
        if k in a:
            val = a[k]
            if isinstance(val, str):
                val = val.strip() or None
            fields[k] = val
    if not fields:
        raise ValueError("Provide at least one mutable field: proxy, timezone, accept_lang, or webrtc_policy.")
    prof = store.update(name, fields)
    v = store.view(prof.name)
    return (
        f"Updated profile `{prof.name}` (seed unchanged: {prof.seed}).\n"
        f"Timezone: {prof.tz()} | Lang: {prof.lang()} | WebRTC: {prof.webrtc_policy} | "
        f"Proxy: {v['proxy_masked'] or 'direct'}"
    )


def t_test_proxy(a: dict) -> str:
    if a.get("name"):
        prof = store.load(str(a["name"]).strip())
        if not prof.proxy:
            raise store.ProfileError(f"Profile {prof.name} has no proxy configured (direct connection).")
        url = prof.proxy
    elif a.get("proxy"):
        url = str(a["proxy"]).strip()
        store.validate_proxy(url)
    else:
        raise ValueError("Provide either `name` (existing profile) or `proxy` (proxy URL).")

    res = proxy_relay.test_proxy(
        url,
        target_host=str(a.get("target_host") or "example.com"),
        target_port=int(a.get("target_port") or 443),
        timeout=min(max(float(a.get("timeout") or 8.0), 1.0), 30.0),
    )
    masked = store.mask_proxy(url)
    mark = "PASS" if res["ok"] else "FAIL"
    ms = f" ({res['latency_ms']} ms)" if "latency_ms" in res else ""
    return f"[{mark}] {masked}{ms} — {res.get('detail', '')}"


def t_open_profile(a: dict) -> str:
    name = str(a["name"]).strip()
    port = int(a.get("debug_port") or AGENT_PORT)
    no_sandbox = bool(a.get("no_sandbox", False))
    info = store.launch(name, debug_port=port, no_sandbox=no_sandbox)
    _mouse_pos.pop(port, None)
    _seed[port] = store.load(name).seed
    _current_profile[port] = name

    for _ in range(40):
        time.sleep(0.25)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2):
                break
        except Exception:
            pass
    else:
        store.stop(name)
        raise store.ProfileError(
            f"Profile {name} did not expose CDP on port {port} within 10s; stopped cleanly. "
            f"Inspect manually via `lensku-browser launch {name} --debug-port {port}`."
        )

    prof = store.load(name)
    v = store.view(name)
    warn = prof.geo_consistency_warnings()
    relay_txt = f", local auth relay :{info['relay_port']}" if info.get("relay_port") else ""
    return (
        f"Opened profile `{name}` (pid {info['pid']}, CDP http://127.0.0.1:{port}{relay_txt}).\n"
        f"Identity: {prof.os} / {prof.tz()} / {prof.lang()} / proxy={v['proxy_masked'] or 'direct'}\n"
        + (f"Warnings: {'; '.join(warn)}\n" if warn else "")
        + "Pair with chrome-devtools MCP on the same CDP endpoint for read ops, "
        + "and use `human_*` tools here for human-like click/type/scroll actions."
    )


def t_close_profile(a: dict) -> str:
    name = str(a["name"]).strip()
    stopped = store.stop(name)
    for port, cur in list(_current_profile.items()):
        if cur == name:
            _seed.pop(port, None)
            _current_profile.pop(port, None)
            _mouse_pos.pop(port, None)
    return f"Stopped `{name}`." if stopped else f"Profile `{name}` was not running."


def _rect(page: Page, selector: str) -> dict | None:
    js = (
        "(() => { const el = document.querySelector(%s); if (!el) return null;"
        " const r = el.getBoundingClientRect();"
        " return {x:r.left+r.width/2, y:r.top+r.height/2, top:r.top, bottom:r.bottom,"
        "  w:r.width, h:r.height, tag:el.tagName,"
        "  label:(el.innerText||el.value||el.placeholder||'').trim().slice(0,40)}; })()"
        % json.dumps(selector)
    )
    return page.send("Runtime.evaluate", {"expression": js, "returnByValue": True}).get("result", {}).get("value")


def resolve_point(hi: HumanInput, page: Page, a: dict) -> tuple[float, float, str]:
    if a.get("selector"):
        sel = str(a["selector"])
        r = _rect(page, sel)
        if not r:
            raise CDPError(f"Element not found: {sel}.")
        if r["w"] == 0 and r["h"] == 0:
            raise CDPError(f"Element {sel} has zero size (hidden or not rendered).")
        vh = page.send("Runtime.evaluate", {"expression": "innerHeight", "returnByValue": True})["result"]["value"]
        if r["top"] < 0 or r["bottom"] > vh:
            hi.scroll(int(r["y"] - vh / 2))
            time.sleep(0.25)
            r = _rect(page, sel) or r
        return r["x"], r["y"], f'{sel} ({r["tag"]}{" " + r["label"] if r["label"] else ""})'
    if "x" in a and "y" in a:
        return float(a["x"]), float(a["y"]), f"({float(a['x']):.0f}, {float(a['y']):.0f})"
    raise ValueError("Provide either `selector` or both `x` and `y`.")


def t_human_click(a: dict) -> str:
    def go(hi: HumanInput, page: Page) -> str:
        x, y, what = resolve_point(hi, page, a)
        hi.click(x, y)
        return f"Clicked {what} with human trajectory & pressure=0.5 (page: {page.title[:50]})."

    return with_page(go, a.get("page"), port=int(a.get("debug_port") or AGENT_PORT))


def _focus_first(hi: HumanInput, page: Page, a: dict) -> str:
    if not a.get("selector") and "x" not in a:
        return ""
    x, y, what = resolve_point(hi, page, a)
    hi.click(x, y)
    time.sleep(0.15)
    return f"Focused {what}; "


def t_human_type(a: dict) -> str:
    text = str(a["text"])

    def go(hi: HumanInput, page: Page) -> str:
        pre = _focus_first(hi, page, a)
        hi.type_text(text)
        return f"{pre}typed {len(text)} characters with per-seed human timing."

    return with_page(go, a.get("page"), port=int(a.get("debug_port") or AGENT_PORT))


def t_human_type_ime(a: dict) -> str:
    steps = [str(s) for s in a["pinyin_steps"]]
    final = str(a["text"])

    def go(hi: HumanInput, page: Page) -> str:
        pre = _focus_first(hi, page, a)
        hi.type_ime(steps, final)
        return f"{pre}committed IME text {final!r} via composition + insertText."

    return with_page(go, a.get("page"), port=int(a.get("debug_port") or AGENT_PORT))


def t_human_scroll(a: dict) -> str:
    dy = int(a["dy"])

    def go(hi: HumanInput, _page: Page) -> str:
        hi.scroll(dy)
        return f"Scrolled {dy}px in natural wheel notches."

    return with_page(go, a.get("page"), port=int(a.get("debug_port") or AGENT_PORT))


def t_human_press_key(a: dict) -> str:
    key = str(a["key"])
    spec = {
        "Enter": (13, "Enter", "\r"),
        "Tab": (9, "Tab", "\t"),
        "Escape": (27, "Escape", ""),
        "Backspace": (8, "Backspace", ""),
        "ArrowDown": (40, "ArrowDown", ""),
        "ArrowUp": (38, "ArrowUp", ""),
        "ArrowLeft": (37, "ArrowLeft", ""),
        "ArrowRight": (39, "ArrowRight", ""),
    }
    if key not in spec:
        raise ValueError(f"Unsupported key {key!r}. Supported: {', '.join(spec)}")
    code, dom_key, text = spec[key]

    def go(hi: HumanInput, _page: Page) -> str:
        base = {
            "windowsVirtualKeyCode": code,
            "nativeVirtualKeyCode": code,
            "key": dom_key,
            "code": dom_key,
        }
        hi.send("Input.dispatchKeyEvent", {"type": "rawKeyDown", **base, **({"text": text} if text else {})})
        time.sleep(random.uniform(0.05, 0.12))
        hi.send("Input.dispatchKeyEvent", {"type": "keyUp", **base})
        return f"Pressed {key}."

    return with_page(go, a.get("page"), port=int(a.get("debug_port") or AGENT_PORT))


def t_list_pages(a: dict) -> str:
    port = int(a.get("debug_port") or AGENT_PORT)
    pages = list_page_targets(port)
    if not pages:
        return f"No open page targets on CDP port {port}."
    return "targetId | url | title\n" + _format_pages(pages)


def t_verify_identity(a: dict) -> str:
    port = int(a.get("debug_port") or AGENT_PORT)
    name = a.get("name") or _current_profile.get(port) or store.occupant_of_port(port)
    if not name:
        return "No active profile known for this port. Open a profile first or pass `name`."
    prof = store.load(str(name))
    p = Page(port=port, page=a.get("page"))
    try:
        rep = self_verify.verify(p.send, prof)
    finally:
        p.close()

    lines = [rep["summary"], f"Profile: {name}", ""]
    bad = [c for c in rep["checks"] if not c["ok"]]
    for c in bad:
        tag = "FAIL" if c["level"] == "fail" else "WARN"
        lines.append(f"  [{tag}] {c['name']}: {c['detail']}")
    passed = [c["name"] for c in rep["checks"] if c["ok"]]
    lines.append(f"Passed {len(passed)}/{len(rep['checks'])} checks: {', '.join(passed)}")
    return "\n".join(lines)


_PAGE_PARAMS = {
    "page": {"type": "string", "description": "Target tab targetId or URL substring (default: first tab)"},
    "debug_port": {"type": "integer", "description": f"CDP port (default: {AGENT_PORT})"},
}
_TARGET_PARAMS = {
    "selector": {"type": "string", "description": "CSS selector (auto-scrolls via wheel events if off-screen)"},
    "x": {"type": "number", "description": "Viewport X coordinate (when selector is omitted)"},
    "y": {"type": "number", "description": "Viewport Y coordinate (when selector is omitted)"},
    **_PAGE_PARAMS,
}

TOOLS = [
    {
        "name": "list_profiles",
        "description": "List all Lensku Browser profiles, presets, masked proxies, warnings, and running lease states.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "create_profile",
        "description": f"Create a new isolated Lensku Browser profile. Presets: {', '.join(PRESETS)}.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Profile name (letters/digits/._-)"},
                "preset": {"type": "string", "enum": list(PRESETS)},
                "proxy": {"type": "string", "description": "Optional proxy URL (HTTP/HTTPS/SOCKS5, auth supported)"},
                "timezone": {"type": "string", "description": "Optional IANA timezone (e.g. America/New_York)"},
                "accept_lang": {"type": "string", "description": "Optional Accept-Language (e.g. en-US,en)"},
            },
            "required": ["name", "preset"],
        },
    },
    {
        "name": "update_profile",
        "description": "Update mutable runtime settings (proxy, timezone, accept_lang, webrtc_policy) on a stopped profile.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "proxy": {"type": ["string", "null"], "description": "Proxy URL or null/empty to clear"},
                "timezone": {"type": ["string", "null"]},
                "accept_lang": {"type": ["string", "null"]},
                "webrtc_policy": {
                    "type": "string",
                    "enum": ["disable_non_proxied_udp", "default_public_interface_only"],
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "test_proxy",
        "description": "Test reachability and authentication of a profile's proxy or a raw proxy URL (credentials always masked).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Existing profile name"},
                "proxy": {"type": "string", "description": "Or raw proxy URL to test directly"},
                "target_host": {"type": "string", "description": "Probe host (default: example.com)"},
                "target_port": {"type": "integer", "description": "Probe port (default: 443)"},
                "timeout": {"type": "number", "description": "Timeout in seconds (default: 8)"},
            },
        },
    },
    {
        "name": "open_profile",
        "description": f"Launch a profile instance with CDP enabled (default port {AGENT_PORT}) and automatic local auth proxy relay.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "debug_port": {"type": "integer", "description": f"CDP port (default: {AGENT_PORT})"},
                "no_sandbox": {"type": "boolean", "description": "Emergency fallback when user-namespace sandbox is unavailable"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "close_profile",
        "description": "Gracefully stop a running profile instance (and its local proxy relay if any).",
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
    {
        "name": "list_pages",
        "description": "List open page tabs (targetId, URL, title) on the active CDP port.",
        "inputSchema": {
            "type": "object",
            "properties": {"debug_port": {"type": "integer"}},
        },
    },
    {
        "name": "verify_identity",
        "description": "Run internal consistency self-verification over CDP on a running profile instance.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Profile name (optional if launched on this port)"},
                **_PAGE_PARAMS,
            },
        },
    },
    {
        "name": "human_click",
        "description": "Move cursor along a minimum-jerk human trajectory and click with pressure=0.5.",
        "inputSchema": {"type": "object", "properties": _TARGET_PARAMS},
    },
    {
        "name": "human_type",
        "description": "Type ASCII text with per-seed human dwell/flight timing (optionally clicking selector first).",
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}, **_TARGET_PARAMS},
            "required": ["text"],
        },
    },
    {
        "name": "human_type_ime",
        "description": "Type CJK text via IME composition events + insertText.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pinyin_steps": {"type": "array", "items": {"type": "string"}},
                "text": {"type": "string"},
                **_TARGET_PARAMS,
            },
            "required": ["pinyin_steps", "text"],
        },
    },
    {
        "name": "human_scroll",
        "description": "Scroll vertically (positive = down) using realistic 120px wheel notches.",
        "inputSchema": {
            "type": "object",
            "properties": {"dy": {"type": "integer"}, **_PAGE_PARAMS},
            "required": ["dy"],
        },
    },
    {
        "name": "human_press_key",
        "description": "Press a functional key (Enter, Tab, Escape, Backspace, ArrowUp/Down/Left/Right) with human dwell.",
        "inputSchema": {
            "type": "object",
            "properties": {"key": {"type": "string"}, **_PAGE_PARAMS},
            "required": ["key"],
        },
    },
]

HANDLERS = {
    "list_profiles": t_list_profiles,
    "create_profile": t_create_profile,
    "update_profile": t_update_profile,
    "test_proxy": t_test_proxy,
    "open_profile": t_open_profile,
    "close_profile": t_close_profile,
    "list_pages": t_list_pages,
    "verify_identity": t_verify_identity,
    "human_click": t_human_click,
    "human_type": t_human_type,
    "human_type_ime": t_human_type_ime,
    "human_scroll": t_human_scroll,
    "human_press_key": t_human_press_key,
}


def dispatch(msg: dict) -> dict | None:
    """Process one JSON-RPC 2.0 request dict and return a response dict (or None for notifications)."""
    method, mid = msg.get("method"), msg.get("id")
    if method == "initialize":
        want = (msg.get("params") or {}).get("protocolVersion")
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "result": {
                "protocolVersion": want or PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "lensku-browser", "version": SERVER_VERSION},
            },
        }
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        p = msg.get("params") or {}
        fn = HANDLERS.get(p.get("name"))
        if not fn:
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": f"Unknown tool: {p.get('name')}"}], "isError": True},
            }
        try:
            text = fn(p.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}}
        except (store.ProfileError, CDPError, ValueError, KeyError) as e:
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True},
            }
        except Exception as e:  # noqa: BLE001
            return {
                "jsonrpc": "2.0",
                "id": mid,
                "result": {
                    "content": [{"type": "text", "text": f"Unexpected error: {type(e).__name__}: {e}"}],
                    "isError": True,
                },
            }
    if mid is not None:
        return {
            "jsonrpc": "2.0",
            "id": mid,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = dispatch(json.loads(line))
        except json.JSONDecodeError:
            continue
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc(file=sys.stderr)
            continue
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
