# Changelog

All notable changes to Lensku Browser are documented in this file.

## [0.2.0] — 2026-12-29 (User Channel Release on Wave 1 Kernel Base)

### Added
- **Cross-platform Profile Manager** (`lensku_browser.py`, `src/profile_store.py`, `src/device_profiles.py`): removed the Linux-only CLI restriction so `create`, `list`, `show`, `update`, `launch`, `ps`, `stop`, and `delete` work across Linux, macOS, and Windows (including Windows Registry timezone fallback, cross-platform process leases, and binary auto-discovery).
- **Local Profile Manager WebUI** (`src/webui.py`, `src/webui.html`, `tools/webui.py`, `lensku-browser webui --open`): zero-dependency loopback-only (`127.0.0.1`) dark UI supporting profile creation, mutable settings editing, one-click launch/stop, inline CDP self-check, flag inspection, DNS-rebinding/Origin/Sec-Fetch-Site protection, and credential redaction.
- **Built-in Local Authenticated Proxy Relay** (`src/proxy_relay.py`): pure-stdlib `asyncio` loopback relay supporting `http://user:pass@host:port`, `https://user:pass@host:port`, `socks5://user:pass@host:port`, and `socks5h://user:pass@host:port` (HTTP Basic Auth + SOCKS5 RFC 1929). Credentials are delivered over stdin only (never CLI arguments), masked in CLI/WebUI outputs, and relays terminate automatically with the profile lease.
- **Environment Diagnostics** (`lensku-browser doctor [--json]`): checks Python version, host timezone, profile storage, binary auto-discovery, optional Python dependencies, and OpenSSL availability.
- **Automation & CDP Examples** (`examples/automation/`): minimal templates for raw CDP (`cdp_minimal.py`), Playwright Python (`playwright_connect.py`), and Puppeteer Core (`puppeteer_connect.mjs`).
- **Windows-friendly Detection Lab** (`tools/lab-server.py`): auto-discovers Git for Windows OpenSSL paths and adds `--http` fallback mode for JS fingerprint inspection when OpenSSL is unavailable.
- **Linux Runtime Packager & Docker/WSL2 Template** (`scripts/package-release.sh`, `Dockerfile`, `docker-compose.yml`): packages minimal runtime binaries with built-in free-codec / no-Widevine `args.gn` compliance checks and provides a ready-to-run Docker setup.
- **Windows CI Matrix** (`.github/workflows/ci.yml`): adds `windows-latest` verification covering CLI CRUD, `profile_integrity`, `proxy_relay`, and `webui`.

## [0.1.0] — 2026-12-29 (Wave 1)

### Added
- **12 pure-BSD Chromium `149.0.7827.200` kernel patches** (`patches/`):
  - `0001` `navigator.hardwareConcurrency` (main thread + Workers)
  - `0002` browser-to-renderer `--fp-*` switch forwarding
  - `0003`, `0010`, `0017` Canvas `toDataURL` == `getImageData` == `toBlob` pixel-identical deterministic noise
  - `0004`, `0011` WebGL vendor/renderer spoofing & `readPixels` deterministic noise
  - `0005`, `0012` Audio `AudioBuffer` (`getChannelData` == `copyFromChannel`) & `AnalyserNode` frequency-domain noise
  - `0006` single-source OS/UA/UA-CH (`Sec-CH-UA*` HTTP headers + JS `navigator.userAgentData` + `navigator.platform`)
  - `0007` fail-closed WebRTC ICE policy enforcement
  - `0008` headless `window.outerWidth` / `outerHeight` fallback
- **Profile Manager CLI** (`lensku_browser.py`, `src/profile_store.py`, `src/device_profiles.py`): isolated profiles, atomic `O_EXCL` leases, `update` for mutable settings (`--proxy`, `--timezone`, `--lang`, `--webrtc-policy`), and `selfcheck` over CDP.
- **Zero-external-network verification suite**:
  - `examples/local-verify/run_demo.py` (19/19 isolation, restart determinism, and internal consistency assertions)
  - `tools/fp-regress.py` (48/48 checks across 10 groups)
  - `tools/golden-snapshot.py` & `tools/golden-fingerprint.json` (algorithm version contract)
  - `tools/lab-server.py` & `tools/detection-lab.html` (local HTTPS + TLS JA3/JA4 & 88-check JS surface lab)
- **Compliance & governance**: `LICENSE` (Lensku Personal Use License 1.0, Source Available), `THIRD_PARTY_NOTICES.md`, `SECURITY.md`, free-codec & `enable_widevine=false` build defaults in `scripts/build.sh`, and GitHub Actions CI.

### Fixed
- `src/device_profiles.py`: `launch_env()` now overrides `LANGUAGE` alongside `LANG`/`LC_ALL`/`TZ` so non-English desktop hosts do not bleed into Chromium's `Intl` default locale.
