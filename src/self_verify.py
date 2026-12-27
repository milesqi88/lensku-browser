"""Runtime identity self-verification for a live Lensku Browser instance (Wave 1).

Connects over an existing CDP channel (`send(method, params) -> result`) and
verifies internal consistency across the Wave 1 surface:
  - OS / navigator.platform / UA-CH high-entropy consistency (patch 0006)
  - WebGL UNMASKED_VENDOR & UNMASKED_RENDERER (patch 0004)
  - navigator.hardwareConcurrency (patch 0001)
  - Canvas read stability across repeated reads (patches 0003/0010/0017)
  - Non-zero outerWidth / outerHeight in headless mode (patch 0008)
  - navigator.webdriver === false
  - Fingerprint algorithm version alignment

Honest boundary: this checks *internal self-consistency* only; passing means no
obvious self-contradiction across the Wave 1 checks, not universal invisibility.
"""
from __future__ import annotations

_CHECK_JS = r"""(async () => {
  const out = {};
  out.nav_platform = navigator.platform;
  out.ua = navigator.userAgent;
  out.uad_platform = navigator.userAgentData ? navigator.userAgentData.platform : null;
  out.webdriver = navigator.webdriver;
  out.hardware_concurrency = navigator.hardwareConcurrency;
  out.secure = isSecureContext;
  out.outer_w = window.outerWidth;
  out.outer_h = window.outerHeight;

  try {
    const hv = await navigator.userAgentData.getHighEntropyValues(
      ['platformVersion', 'architecture', 'bitness', 'fullVersionList', 'model']);
    out.uach = {
      platformVersion: hv.platformVersion,
      architecture: hv.architecture,
      bitness: hv.bitness,
      brands: (navigator.userAgentData.brands || []).map(b => b.brand),
      fullVersionList: (hv.fullVersionList || []).map(b => b.brand),
    };
  } catch (e) {
    out.uach = {error: String(e)};
  }

  try {
    const gl = document.createElement('canvas').getContext('webgl');
    if (gl) {
      const d = gl.getExtension('WEBGL_debug_renderer_info');
      out.webgl_vendor = d ? gl.getParameter(d.UNMASKED_VENDOR_WEBGL) : null;
      out.webgl_renderer = d ? gl.getParameter(d.UNMASKED_RENDERER_WEBGL) : null;
    } else {
      out.webgl_unavailable = true;
    }
  } catch (e) {
    out.webgl_renderer = 'ERR:' + e;
  }

  // Canvas determinism: two consecutive reads must match byte-for-byte.
  const c = document.createElement('canvas');
  c.width = 200;
  c.height = 50;
  const x = c.getContext('2d');
  x.textBaseline = 'top';
  x.font = '16px Arial';
  x.fillStyle = '#069';
  x.fillText('lensku-self-verify', 8, 10);
  out.canvas_stable = c.toDataURL() === c.toDataURL();

  return out;
})()"""

_PLATFORM_BY_OS = {"windows": "Win32", "macos": "MacIntel", "linux": "Linux x86_64"}


def _js_eval(send, expr):
    r = send("Runtime.evaluate",
             {"expression": expr, "returnByValue": True, "awaitPromise": True})
    res = r.get("result", {})
    if "value" not in res:
        raise RuntimeError(f"Page evaluation failed: {r}")
    return res["value"]


def verify(send, profile) -> dict:
    """Evaluate Wave 1 internal consistency checks against a running browser instance.

    Returns `{ok, checks: [{name, ok, level, detail}], summary, fails, warns}`.
    `ok` is True when zero `fail`-level checks failed.
    """
    from . import fingerprint_version as fpv

    d = _js_eval(send, _CHECK_JS)
    checks: list[dict] = []

    def add(name: str, ok: bool, level: str, detail: str) -> None:
        checks.append({"name": name, "ok": bool(ok), "level": level, "detail": detail})

    want_plat = _PLATFORM_BY_OS.get(profile.os, profile.os)
    add(
        "navigator.platform matches profile OS",
        d.get("nav_platform") == want_plat,
        "fail",
        f"{d.get('nav_platform')} (profile os={profile.os} -> expected {want_plat})",
    )

    secure = bool(d.get("secure"))
    if secure:
        add(
            "userAgentData.platform matches profile OS",
            (d.get("uad_platform") or "").lower() == profile.ua_platform.lower(),
            "fail",
            f"{d.get('uad_platform')} (expected {profile.ua_platform})",
        )
        uach = d.get("uach") or {}
        if uach.get("error"):
            add("UA-CH high-entropy readable", False, "fail", uach["error"])
        else:
            nonempty = all(uach.get(k) for k in ("platformVersion", "architecture", "bitness"))
            add(
                "UA-CH high-entropy fields non-empty",
                nonempty,
                "fail",
                f"ver={uach.get('platformVersion')!r} arch={uach.get('architecture')!r} "
                f"bits={uach.get('bitness')!r}",
            )
            add(
                "UA-CH brands include Chromium",
                "Chromium" in (uach.get("brands") or []),
                "fail",
                str(uach.get("brands")),
            )
            add(
                "UA-CH architecture/bitness match profile",
                uach.get("architecture") == profile.architecture
                and uach.get("bitness") == profile.bitness,
                "fail",
                f"{uach.get('architecture')}/{uach.get('bitness')} "
                f"(expected {profile.architecture}/{profile.bitness})",
            )
    else:
        add(
            "UA-CH / userAgentData check",
            True,
            "warn",
            "Non-secure context (about:blank/http); navigate to https:// or http://127.0.0.1 to inspect UA-CH",
        )

    if d.get("webgl_unavailable"):
        add("WebGL vendor/renderer check", True, "warn", "WebGL context unavailable in this environment")
    else:
        add(
            "WebGL UNMASKED_VENDOR matches profile",
            d.get("webgl_vendor") == profile.webgl_vendor,
            "fail",
            f"{d.get('webgl_vendor')!r} (expected {profile.webgl_vendor!r})",
        )
        add(
            "WebGL UNMASKED_RENDERER matches profile",
            d.get("webgl_renderer") == profile.webgl_renderer,
            "fail",
            f"{d.get('webgl_renderer')!r}",
        )

    add(
        "navigator.hardwareConcurrency matches profile",
        d.get("hardware_concurrency") == profile.hardware_concurrency,
        "fail",
        f"{d.get('hardware_concurrency')} (expected {profile.hardware_concurrency})",
    )
    add(
        "Canvas toDataURL deterministic across repeated reads",
        bool(d.get("canvas_stable")),
        "fail",
        str(d.get("canvas_stable")),
    )
    add(
        "window.outerWidth/outerHeight non-zero (patch 0008)",
        (d.get("outer_w") or 0) > 0 and (d.get("outer_h") or 0) > 0,
        "fail",
        f"{d.get('outer_w')}x{d.get('outer_h')}",
    )
    add(
        "navigator.webdriver is false",
        d.get("webdriver") in (False, None),
        "fail",
        str(d.get("webdriver")),
    )

    w = fpv.version_warning(profile.fp_version)
    add(
        "Fingerprint algorithm version current",
        w is None,
        "warn",
        w[:100] if w else f"v{profile.fp_version} (current v{fpv.current()})",
    )

    fails = [c for c in checks if not c["ok"] and c["level"] == "fail"]
    warns = [c for c in checks if not c["ok"] and c["level"] == "warn"]
    ok = not fails
    summary = (
        f"{'PASS' if ok else 'FAIL'}: "
        f"{len(fails)} fail / {len(warns)} warn / {len(checks)} checks "
        "(internal consistency only)."
    )
    return {
        "ok": ok,
        "checks": checks,
        "summary": summary,
        "fails": len(fails),
        "warns": len(warns),
    }
