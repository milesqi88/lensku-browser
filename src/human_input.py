"""Human-like CDP input driver with per-seed behavioral traits (stdlib-only).

Translates high-level pointer/keyboard actions into CDP `Input.dispatchMouseEvent`
and `Input.dispatchKeyEvent` sequences whose timing and kinematic profiles match
human population statistics rather than naive automation defaults:

  - Pointer press uses `force=0.5` (W3C Pointer Events spec for non-pressure mice;
    naive CDP omits `force` and emits `pressure === 0`).
  - Minimum-jerk cursor trajectories with subtle lateral jitter, optional overshoot
    correction, sub-pixel coordinates, and mouse polling-rate pacing (125/500/1000 Hz).
  - Keystroke dwell and 3-regime heavy-tailed flight distributions (burst / word /
    think pause) derived deterministically from each profile's `seed` via
    `BehaviorTraits.from_seed(seed)`, calibrated to Dhakal et al. (CHI 2018,
    136M keystrokes across 168k users).
  - Full US layout `key`, `code`, `windowsVirtualKeyCode`, and `modifiers` fields.
  - IME composition path (`type_ime`) for CJK input (`imeSetComposition` +
    unpaired `keyUp` + `insertText`).
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

BASE_MOUSE_HZ = 125
BASE_PAUSE_PROB = 0.06
BASE_DWELL_MEAN, BASE_DWELL_SD = 0.116, 0.020
BASE_FLIGHT_BURST = (0.020, 0.075)
BASE_FLIGHT_WORD = (0.075, 0.24)
BASE_FLIGHT_THINK = (0.26, 0.95)
BASE_BURST_FRAC, BASE_WORD_FRAC = 0.70, 0.22

_KEYMAP = {
    " ": ("Space", 0x20, False),
    "`": ("Backquote", 0xC0, False), "~": ("Backquote", 0xC0, True),
    "-": ("Minus", 0xBD, False), "_": ("Minus", 0xBD, True),
    "=": ("Equal", 0xBB, False), "+": ("Equal", 0xBB, True),
    "[": ("BracketLeft", 0xDB, False), "{": ("BracketLeft", 0xDB, True),
    "]": ("BracketRight", 0xDD, False), "}": ("BracketRight", 0xDD, True),
    "\\": ("Backslash", 0xDC, False), "|": ("Backslash", 0xDC, True),
    ";": ("Semicolon", 0xBA, False), ":": ("Semicolon", 0xBA, True),
    "'": ("Quote", 0xDE, False), '"': ("Quote", 0xDE, True),
    ",": ("Comma", 0xBC, False), "<": ("Comma", 0xBC, True),
    ".": ("Period", 0xBE, False), ">": ("Period", 0xBE, True),
    "/": ("Slash", 0xBF, False), "?": ("Slash", 0xBF, True),
}
_DIGIT_SHIFT = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5",
    "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
}
_MOD_SHIFT = 8  # CDP Input.dispatchKeyEvent Shift bitmask


def _key_fields(ch: str) -> dict:
    """Map an ASCII character to CDP dispatchKeyEvent fields (US layout)."""
    f: dict = {"text": ch}
    mod = 0
    if ch.isascii() and ch.isalpha():
        up = ch.upper()
        f["code"] = "Key" + up
        f["key"] = ch
        f["windowsVirtualKeyCode"] = ord(up)
        if ch.isupper():
            mod = _MOD_SHIFT
    elif ch.isascii() and ch.isdigit():
        f["code"] = "Digit" + ch
        f["key"] = ch
        f["windowsVirtualKeyCode"] = ord(ch)
    elif ch in _DIGIT_SHIFT:
        base = _DIGIT_SHIFT[ch]
        f["code"] = "Digit" + base
        f["key"] = ch
        f["windowsVirtualKeyCode"] = ord(base)
        mod = _MOD_SHIFT
    elif ch in _KEYMAP:
        code, vk, shift = _KEYMAP[ch]
        f["code"] = code
        f["key"] = ch
        f["windowsVirtualKeyCode"] = vk
        if shift:
            mod = _MOD_SHIFT
    if mod:
        f["modifiers"] = mod
    return f


@dataclass(frozen=True)
class BehaviorTraits:
    """Deterministic per-profile behavioral parameters (constant per seed, distinct across seeds)."""

    mouse_hz: int
    pause_prob: float
    overshoot_prob: float
    jitter_gain: float
    dwell_mean: float
    dwell_sd: float
    tempo: float
    burst_frac: float
    word_frac: float
    press_ms: float

    @property
    def move_interval(self) -> float:
        return 1.0 / self.mouse_hz

    def flight_burst(self) -> tuple[float, float]:
        return (BASE_FLIGHT_BURST[0] * self.tempo, BASE_FLIGHT_BURST[1] * self.tempo)

    def flight_word(self) -> tuple[float, float]:
        return (BASE_FLIGHT_WORD[0] * self.tempo, BASE_FLIGHT_WORD[1] * self.tempo)

    def flight_think(self) -> tuple[float, float]:
        return (BASE_FLIGHT_THINK[0] * self.tempo, BASE_FLIGHT_THINK[1] * self.tempo)

    @classmethod
    def baseline(cls) -> "BehaviorTraits":
        return cls(
            mouse_hz=BASE_MOUSE_HZ,
            pause_prob=BASE_PAUSE_PROB,
            overshoot_prob=0.5,
            jitter_gain=1.0,
            dwell_mean=BASE_DWELL_MEAN,
            dwell_sd=BASE_DWELL_SD,
            tempo=1.0,
            burst_frac=BASE_BURST_FRAC,
            word_frac=BASE_WORD_FRAC,
            press_ms=0.09,
        )

    @classmethod
    def from_seed(cls, seed: str) -> "BehaviorTraits":
        """Deterministically derive behavioral traits from a profile seed."""
        r = random.Random(f"behavior:{seed}")
        mouse_hz = r.choices([125, 500, 1000], weights=[0.45, 0.40, 0.15])[0]
        dwell_mean = min(0.155, max(0.085, r.gauss(0.116, 0.020)))
        dwell_sd = r.uniform(0.014, 0.028)
        burst_frac = r.uniform(0.60, 0.78)
        word_frac = max(0.10, r.uniform(0.88, 0.94) - burst_frac)
        wpm = min(100.0, max(25.0, r.gauss(53.0, 18.0)))
        iki = 60.0 / (wpm * 5)
        target_flight = max(0.020, iki - dwell_mean)
        think_frac = max(0.0, 1.0 - burst_frac - word_frac)
        base_flight = (
            burst_frac * sum(BASE_FLIGHT_BURST) / 2
            + word_frac * sum(BASE_FLIGHT_WORD) / 2
            + think_frac * sum(BASE_FLIGHT_THINK) / 2
        )
        tempo = target_flight / base_flight
        return cls(
            mouse_hz=mouse_hz,
            pause_prob=r.uniform(0.03, 0.11),
            overshoot_prob=r.uniform(0.30, 0.62),
            jitter_gain=r.uniform(0.7, 1.3),
            dwell_mean=dwell_mean,
            dwell_sd=dwell_sd,
            tempo=tempo,
            burst_frac=burst_frac,
            word_frac=word_frac,
            press_ms=r.uniform(0.055, 0.13),
        )


class HumanInput:
    """Human-like pointer, keyboard, IME, and wheel input driver over CDP."""

    _FLIGHT_FLOOR = 0.018

    def __init__(
        self,
        send,
        rng: random.Random | None = None,
        seed: str | None = None,
        traits: BehaviorTraits | None = None,
        send_nowait=None,
    ):
        self.send = send
        self._send_move = send_nowait or send
        self.rng = rng or random.Random()
        self.traits = traits or (
            BehaviorTraits.from_seed(seed) if seed else BehaviorTraits.baseline()
        )
        self.x = 0.0
        self.y = 0.0
        self._buttons = 0

    def _mouse(self, type_: str, x: float, y: float, button: str = "none", clicks: int = 0, force=None):
        if force is None:
            force = 0.5 if self._buttons else 0.0
        emit = self._send_move if type_ == "mouseMoved" else self.send
        emit(
            "Input.dispatchMouseEvent",
            {
                "type": type_,
                "x": round(float(x), 2),
                "y": round(float(y), 2),
                "button": button,
                "clickCount": clicks,
                "buttons": self._buttons,
                "force": force,
            },
        )

    def _sleep_step(self) -> None:
        dt = self.traits.move_interval * self.rng.uniform(1.0, 1.5)
        if self.rng.random() < self.traits.pause_prob:
            dt += self.rng.uniform(0.05, 0.35)
        time.sleep(dt)

    @staticmethod
    def _ease(t: float) -> float:
        """Minimum-jerk easing curve."""
        return 10 * t**3 - 15 * t**4 + 6 * t**5

    def move_to(self, tx: float, ty: float, overshoot: bool = True) -> None:
        sx, sy = self.x, self.y
        dist = math.hypot(tx - sx, ty - sy)
        if dist < 1:
            return
        steps = max(6, int(dist / self.rng.uniform(6, 14)))
        ox, oy = tx, ty
        if overshoot and dist > 120 and self.rng.random() < self.traits.overshoot_prob:
            k = self.rng.uniform(0.02, 0.06)
            ox, oy = tx + (tx - sx) * k, ty + (ty - sy) * k
        for i in range(1, steps + 1):
            p = self._ease(i / steps)
            n = self.rng.gauss(0, min(1.2, dist * 0.004) * self.traits.jitter_gain)
            nx = sx + (ox - sx) * p - (oy - sy) / dist * n
            ny = sy + (oy - sy) * p + (ox - sx) / dist * n
            self._mouse("mouseMoved", nx, ny)
            self.x, self.y = nx, ny
            self._sleep_step()
        if (ox, oy) != (tx, ty):
            for i in range(1, 5):
                p = self._ease(i / 4)
                self._mouse("mouseMoved", ox + (tx - ox) * p, oy + (ty - oy) * p)
                self._sleep_step()
        self.x, self.y = float(tx), float(ty)
        self._mouse("mouseMoved", self.x, self.y)

    def click(self, x: float | None = None, y: float | None = None, button: str = "left") -> None:
        if x is not None and y is not None:
            self.move_to(x, y)
        time.sleep(self.rng.uniform(0.03, 0.12))
        self._buttons = 1
        self._mouse("mousePressed", self.x, self.y, button, 1, force=0.5)
        time.sleep(max(0.02, self.rng.gauss(self.traits.press_ms, 0.02)))
        if self.rng.random() < 0.5:
            self.x += self.rng.gauss(0, 0.6)
            self.y += self.rng.gauss(0, 0.6)
            self._mouse("mouseMoved", self.x, self.y, button, force=0.5)
            time.sleep(0.008)
        self._buttons = 0
        self._mouse("mouseReleased", self.x, self.y, button, 1, force=0.0)

    def _flight(self) -> float:
        r = self.rng.random()
        t = self.traits
        if r < t.burst_frac:
            return max(self._FLIGHT_FLOOR, self.rng.uniform(*t.flight_burst()))
        if r < t.burst_frac + t.word_frac:
            return max(self._FLIGHT_FLOOR, self.rng.uniform(*t.flight_word()))
        return self.rng.uniform(*t.flight_think())

    def type_text(self, text: str) -> None:
        for ch in text:
            kf = _key_fields(ch)
            self.send("Input.dispatchKeyEvent", {"type": "keyDown", **kf})
            time.sleep(max(0.03, self.rng.gauss(self.traits.dwell_mean, self.traits.dwell_sd)))
            self.send("Input.dispatchKeyEvent", {"type": "keyUp", **kf})
            time.sleep(self._flight())

    def type_ime(self, pinyin_steps: list[str], final_text: str) -> None:
        prev = ""
        for s in pinyin_steps:
            for ch in s[len(prev):]:
                if ch.isalpha():
                    self.send(
                        "Input.dispatchKeyEvent",
                        {
                            "type": "keyUp",
                            "code": "Key" + ch.upper(),
                            "key": ch,
                            "windowsVirtualKeyCode": ord(ch.upper()),
                        },
                    )
                    time.sleep(self.rng.uniform(*self.traits.flight_burst()))
            prev = s
            self.send(
                "Input.imeSetComposition",
                {"text": s, "selectionStart": len(s), "selectionEnd": len(s)},
            )
            time.sleep(self.rng.uniform(0.02, 0.06))
        time.sleep(self.rng.uniform(*self.traits.flight_word()))
        self.send("Input.insertText", {"text": final_text})
        time.sleep(self._flight())

    def scroll(self, dy: int, dx: int = 0, steps: int | None = None) -> None:
        steps = steps or max(1, int(abs(dy) / 120))
        per = dy / steps
        for _ in range(steps):
            self.send(
                "Input.dispatchMouseEvent",
                {
                    "type": "mouseWheel",
                    "x": round(self.x, 2),
                    "y": round(self.y, 2),
                    "deltaX": dx,
                    "deltaY": per,
                    "button": "none",
                },
            )
            time.sleep(self.rng.uniform(0.04, 0.13))
