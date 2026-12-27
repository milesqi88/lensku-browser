"""Fingerprint algorithm version contract (Wave 1).

A browser profile (seed + hardware/OS identity) is persistent across sessions,
while the mapping `seed -> observable fingerprint` can evolve across releases.
Each profile records the `fp_version` it was created with. If the engine
version advances, Lensku Browser warns (without blocking) so users know older
profiles will produce a different fingerprint under the newer algorithm.

Invariant: `fp_version` MUST NEVER enter `to_chrome_args()` — it is metadata
only and never alters browser behavior.

Guarded automatically by `tools/golden-snapshot.py` against a real binary.
"""
from __future__ import annotations

FP_ALGO_VERSION = 1

FP_CHANGES: dict[int, str] = {
    1: "Wave 1 Source Available baseline (Chromium 149.0.7827.200, 12 pure BSD patches): "
       "hardwareConcurrency (0001), renderer switch forwarding (0002), "
       "position-dependent sparse ±1 Canvas/WebGL noise across toDataURL/getImageData/toBlob/readPixels "
       "(0003/0010/0011/0017), WebGL vendor/renderer (0004), AudioContext time & AnalyserNode "
       "frequency noise (0005/0012), single-source OS/UA/UA-CH spoofing (0006), "
       "WebRTC fail-closed IP policy (0007), headless outerWidth/outerHeight fix (0008).",
}


def current() -> int:
    return FP_ALGO_VERSION


def describe(v: int) -> str:
    return FP_CHANGES.get(v, "(unknown algorithm version)")


def version_warning(profile_version: int | None) -> str | None:
    """Return a warning message if profile_version mismatches the current engine."""
    if profile_version is None or profile_version == FP_ALGO_VERSION:
        return None
    if profile_version < FP_ALGO_VERSION:
        return (
            f"Fingerprint algorithm version behind: profile was created with v{profile_version}, "
            f"current engine is v{FP_ALGO_VERSION}. The same seed yields different fingerprints "
            f"across versions ({describe(FP_ALGO_VERSION)})."
        )
    return (
        f"Fingerprint algorithm version ahead: profile is marked v{profile_version}, "
        f"but current engine is v{FP_ALGO_VERSION}. Verify you are running the matching binary."
    )
