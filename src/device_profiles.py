"""Device profile model and internally-consistent presets (Wave 1, stdlib-only).

A `DeviceProfile` represents one virtual machine whose OS, User-Agent,
`navigator.platform`, UA Client Hints, CPU cores, and WebGL strings are
mutually consistent. All `--fp-*` and Chromium flags are generated here.

Wave 1 scope: emits ONLY switches backed by the 12 Wave 1 pure-BSD patches
(`0001`–`0008`, `0010`, `0011`, `0012`, `0017`) plus built-in Chromium flags
(`--disable-field-trial-config`, `--disable-accelerated-2d-canvas`,
`--accept-lang`, `--window-size`, `--force-device-scale-factor`,
`--force-webrtc-ip-handling-policy`, `--proxy-server`).
"""
from __future__ import annotations

import os
import re
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

from . import fingerprint_version as _fpv

# Strict allowlist for WebRTC IP handling policies that block non-proxied UDP leaks.
WEBRTC_POLICIES = frozenset({"disable_non_proxied_udp", "default_public_interface_only"})

# Must stay aligned with pinned Chromium major version (reduced UA uses .0.0.0).
CHROME_VERSION = "149.0.0.0"

_WIN_UA = (
    f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    f"(KHTML, like Gecko) Chrome/{CHROME_VERSION} Safari/537.36"
)
_MAC_UA = (
    f"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    f"(KHTML, like Gecko) Chrome/{CHROME_VERSION} Safari/537.36"
)


@dataclass
class DeviceProfile:
    name: str
    preset: str
    os: str                     # windows / macos / linux
    hardware_concurrency: int   # logical CPU cores
    webgl_vendor: str           # WebGL UNMASKED_VENDOR_WEBGL
    webgl_renderer: str         # WebGL UNMASKED_RENDERER_WEBGL
    user_agent: str             # full --user-agent string
    ua_platform: str            # UA-CH platform: Windows / macOS / Linux
    ua_platform_version: str    # UA-CH platformVersion (e.g. 19.0.0 / 15.6.1)
    architecture: str           # UA-CH architecture: x86 / arm
    bitness: str                # UA-CH bitness: 64
    seed: str                   # master seed driving deterministic Canvas/WebGL/Audio noise
    # Proxy URL such as socks5://127.0.0.1:1080 or http://10.0.0.2:3128.
    # Never embed user:pass@ credentials: Chromium --proxy-server rejects embedded
    # credentials and silently falls back to direct connections. Use a local
    # unauthenticated relay if your upstream proxy requires auth.
    proxy: str | None = None
    webrtc_policy: str = "disable_non_proxied_udp"
    # None = follow host timezone / default en-US,en. Set explicitly when using a proxy.
    timezone: str | None = None
    accept_lang: str | None = None
    # None = derive from screen_size; explicit values are clamped inside screen_size.
    window_size: str | None = None
    screen_size: str = "1920x1080"
    device_pixel_ratio: float = 1.0
    # Metadata only — NEVER passed into to_chrome_args().
    fp_version: int | None = None

    def screen_wh(self) -> tuple[int, int]:
        w, h = self.screen_size.lower().split("x")
        return int(w), int(h)

    def effective_window_size(self) -> str:
        """Actual --window-size clamped within screen_size."""
        sw, sh = self.screen_wh()
        if not self.window_size:
            return f"{sw},{max(sh - 40, 1)}"
        try:
            w, h = (int(v) for v in self.window_size.replace("x", ",").split(","))
        except ValueError:
            return f"{sw},{max(sh - 40, 1)}"
        return f"{min(max(w, 1), sw)},{min(max(h, 1), sh)}"

    def to_chrome_args(self, user_data_dir: str) -> list[str]:
        """Translate profile into Chromium command-line flags (Wave 1 subset)."""
        args = [
            f"--user-data-dir={user_data_dir}",
            f"--user-agent={self.user_agent}",
            f"--fp-seed={self.seed}",
            f"--fp-hardware-concurrency={self.hardware_concurrency}",
            f"--fp-webgl-vendor={self.webgl_vendor}",
            f"--fp-webgl-renderer={self.webgl_renderer}",
            f"--fp-ua-platform={self.ua_platform}",
            f"--fp-ua-platform-version={self.ua_platform_version}",
            f"--fp-ua-arch={self.architecture}",
            f"--fp-ua-bitness={self.bitness}",
            # WebRTC leak guard: built-in flag + patch 0007 source-level enforcement.
            f"--force-webrtc-ip-handling-policy={self.webrtc_policy}",
            f"--fp-webrtc-policy={self.webrtc_policy}",
            # Keep 2D Canvas deterministic across restarts via software Skia path.
            "--disable-accelerated-2d-canvas",
            f"--accept-lang={self.lang()}",
            f"--window-size={self.effective_window_size()}",
            f"--force-device-scale-factor={self.device_pixel_ratio:g}",
            # Critical for non-official builds: disables fieldtrial_testing_config.json
            # so TLS (JA4) and JS API surfaces match standard release Chromium/Chrome.
            "--disable-field-trial-config",
        ]
        if self.proxy:
            args.append(f"--proxy-server={self.proxy}")
        return args

    @staticmethod
    def host_timezone() -> str:
        """Host IANA timezone (used when profile.timezone is None)."""
        try:
            v = Path("/etc/timezone").read_text().strip()
            if v:
                return v
        except OSError:
            pass
        try:
            link = os.readlink("/etc/localtime")
            if "zoneinfo/" in link:
                return link.split("zoneinfo/", 1)[1]
        except OSError:
            pass
        return "UTC"

    def tz(self) -> str:
        return self.timezone or self.host_timezone()

    def lang(self) -> str:
        return self.accept_lang or "en-US,en"

    def geo_consistency_warnings(self) -> list[str]:
        """Static configuration consistency checks (no browser launch required)."""
        warns: list[str] = []
        if self.proxy is None and self.timezone and self.timezone != self.host_timezone():
            warns.append(
                f"Profile has no proxy but declares timezone {self.timezone} "
                f"(host is {self.host_timezone()}) — direct IP and timezone may conflict."
            )
        if self.proxy is not None and self.timezone is None:
            warns.append(
                "Profile has a proxy configured without an explicit --timezone — "
                "it will fall back to the host timezone."
            )
        w = _fpv.version_warning(self.fp_version)
        if w:
            warns.append(w)
        return warns

    def launch_env(self) -> dict[str, str]:
        """Environment variables required when launching Chromium (TZ + ICU locale)."""
        primary = self.lang().split(",")[0].strip()
        lang_tag = primary.replace("-", "_")
        posix = lang_tag + ".UTF-8"
        # Also override LANGUAGE so non-English desktop hosts (e.g. LANGUAGE=zh_CN:zh)
        # do not bleed into Chromium's Intl default locale.
        return {"TZ": self.tz(), "LANG": posix, "LC_ALL": posix, "LANGUAGE": lang_tag}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "DeviceProfile":
        known = {f: d[f] for f in cls.__dataclass_fields__ if f in d}
        wp = known.get("webrtc_policy")
        if wp is not None and wp not in WEBRTC_POLICIES:
            known["webrtc_policy"] = "disable_non_proxied_udp"
        hc = known.get("hardware_concurrency")
        if hc is not None and (not isinstance(hc, int) or isinstance(hc, bool)
                               or not 1 <= hc <= 256):
            raise ValueError(f"Invalid hardware_concurrency: {hc!r} (must be int 1..256)")
        dpr = known.get("device_pixel_ratio")
        if dpr is not None and (not isinstance(dpr, (int, float)) or isinstance(dpr, bool)
                                or dpr <= 0):
            raise ValueError(f"Invalid device_pixel_ratio: {dpr!r} (must be positive number)")
        ss = known.get("screen_size")
        if ss is not None and not re.fullmatch(r"\d+x\d+", str(ss)):
            raise ValueError(f"Invalid screen_size: {ss!r} (expected WxH, e.g. 1920x1080)")
        fv = known.get("fp_version")
        if fv is not None and (not isinstance(fv, int) or isinstance(fv, bool)):
            raise ValueError(f"Invalid fp_version: {fv!r} (must be integer)")
        return cls(**known)


_WIN = dict(
    os="windows",
    user_agent=_WIN_UA,
    ua_platform="Windows",
    ua_platform_version="19.0.0",
    architecture="x86",
    bitness="64",
    screen_size="1920x1080",
)
_MAC = dict(
    os="macos",
    user_agent=_MAC_UA,
    ua_platform="macOS",
    ua_platform_version="15.6.1",
    architecture="arm",
    bitness="64",
    screen_size="1920x1080",
)

PRESETS: dict[str, dict] = {
    "win-nvidia-rtx3060": {
        **_WIN,
        "hardware_concurrency": 12,
        "webgl_vendor": "Google Inc. (NVIDIA)",
        "webgl_renderer": "ANGLE (NVIDIA, NVIDIA GeForce RTX 3060 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    },
    "win-nvidia-rtx4070": {
        **_WIN,
        "hardware_concurrency": 16,
        "webgl_vendor": "Google Inc. (NVIDIA)",
        "webgl_renderer": "ANGLE (NVIDIA, NVIDIA GeForce RTX 4070 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    },
    "win-intel-uhd630": {
        **_WIN,
        "hardware_concurrency": 8,
        "webgl_vendor": "Google Inc. (Intel)",
        "webgl_renderer": "ANGLE (Intel, Intel(R) UHD Graphics 630 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    },
    "win-amd-rx6600": {
        **_WIN,
        "hardware_concurrency": 12,
        "webgl_vendor": "Google Inc. (AMD)",
        "webgl_renderer": "ANGLE (AMD, AMD Radeon RX 6600 Direct3D11 vs_5_0 ps_5_0, D3D11)",
    },
    "mac-apple-m1": {
        **_MAC,
        "hardware_concurrency": 8,
        "webgl_vendor": "Google Inc. (Apple)",
        "webgl_renderer": "ANGLE (Apple, ANGLE Metal Renderer: Apple M1, Unspecified Version)",
    },
    "mac-apple-m2pro": {
        **_MAC,
        "hardware_concurrency": 10,
        "webgl_vendor": "Google Inc. (Apple)",
        "webgl_renderer": "ANGLE (Apple, ANGLE Metal Renderer: Apple M2 Pro, Unspecified Version)",
    },
}


def new_seed() -> str:
    """Generate a random 16-hex-character master seed."""
    return secrets.token_hex(8)


def build_profile(
    name: str,
    preset: str,
    proxy: str | None = None,
    timezone: str | None = None,
    accept_lang: str | None = None,
) -> DeviceProfile:
    """Create a new internally-consistent DeviceProfile with a fresh seed."""
    if preset not in PRESETS:
        raise ValueError(f"Unknown preset: {preset}. Available: {', '.join(PRESETS)}")
    p = PRESETS[preset]
    return DeviceProfile(
        name=name,
        preset=preset,
        seed=new_seed(),
        proxy=proxy,
        timezone=timezone,
        accept_lang=accept_lang,
        fp_version=_fpv.current(),
        **p,
    )
