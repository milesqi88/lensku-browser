# Security Policy

## Scope

Lensku Browser (`https://github.com/milesqi88/lensku-browser`) maintains a small set of Chromium `149.0.7827.200` patches, build scripts, a Python Profile Manager, and local verification tools.

- For vulnerabilities in **upstream Chromium / Blink / V8**, please report directly to the [Chromium Security Team](https://bugs.chromium.org/p/chromium/issues/entry?template=Security+Bug).
- For vulnerabilities in **Lensku Browser's own patches, CLI/profile storage, lease/permission handling, or local verification server** (e.g., command/flag injection, sandbox bypass, credential/proxy leaks, XSS in `tools/lab-server.py`), please report privately as described below.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for undisclosed security vulnerabilities.

Email your report to **`hi@milesqi.com`** with:
1. A clear description of the issue and affected file(s) / commit SHA.
2. Minimal reproduction steps or proof of concept.
3. Impact assessment (e.g., local privilege boundary, proxy/IP leak, unintended flag override).

We will acknowledge receipt within **72 hours** and coordinate remediation and disclosure once verified.

## Security Defaults in Wave 1

- Chromium's Linux user-namespace sandbox is **enabled by default** in `src/profile_store.py` (`--no-sandbox` is opt-in only for restricted environments).
- Profile directories and JSON files are tightened to `0700` / `0600` using atomic writes.
- Embedded proxy credentials (`user:pass@`) are rejected at `create()` / `update()` because Chromium's `--proxy-server` ignores embedded credentials and falls back to direct connections.
- `tools/lab-server.py` binds to `127.0.0.1` by default, enforces per-connection timeouts, escapes visitor-supplied strings on `/dashboard`, and restricts CORS headers to `/tls`.
