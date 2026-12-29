"""Profile storage and single-instance lease management (Wave 1).

Enforces three core invariants across CLI and programmatic callers:
  1. Single-instance lease per profile (atomic O_EXCL pidfile + /proc validation).
  2. Strict directory/file permissions (0700 dirs, 0600 profile JSONs, atomic writes).
  3. Identity immutability on `update()` and strict proxy/extra-flag validation.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from . import fingerprint_version as _fpv
from .device_profiles import PRESETS, WEBRTC_POLICIES, DeviceProfile, build_profile

BASE = Path(os.environ.get("LENSKU_BROWSER_HOME", Path.home() / ".lensku-browser"))
PROFILES_DIR = BASE / "profiles"
UDD_DIR = BASE / "udd"
RUN_DIR = BASE / "run"

IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")
IS_MACOS = sys.platform == "darwin"

_EXE = "chrome.exe" if IS_WINDOWS else "chrome"
DEFAULT_BIN = Path.home() / "chromium" / "src" / "out" / "Default" / _EXE

STARTING_GRACE = 15.0
STOP_STARTING_WAIT = 3.0
DIR_MODE = 0o700
FILE_MODE = 0o600


class ProfileError(Exception):
    """Actionable error surfaced to CLI and programmatic callers."""


def candidate_bins() -> list[Path]:
    """Ordered list of candidate Chromium binary locations (env override first)."""
    env_bin = os.environ.get("LENSKU_BROWSER_BIN")
    if env_bin:
        return [Path(env_bin)]
    repo_root = Path(__file__).resolve().parent.parent
    return [
        BASE / "bin" / _EXE,
        repo_root / "dist" / "lensku-browser" / _EXE,
        DEFAULT_BIN,
    ]


def chrome_bin() -> Path:
    """Resolve the active Chromium binary path (prefers LENSKU_BROWSER_BIN, then auto-detects)."""
    cands = candidate_bins()
    if os.environ.get("LENSKU_BROWSER_BIN"):
        return cands[0]
    for p in cands:
        if p.is_file():
            return p
    return DEFAULT_BIN


_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def check_name(name: str) -> None:
    """Validate profile name to prevent path traversal and log/CLI injection."""
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ProfileError(
            f"Invalid profile name: {name!r}. Use letters, digits, '.', '_', or '-', "
            "starting with a letter or digit (max 64 chars, e.g. acc01, profile_us)."
        )


_UNPARSEABLE_PROXY = "<unparseable-proxy-redacted>"


_SUPPORTED_PROXY_SCHEMES = frozenset({"http", "https", "socks5", "socks5h", "socks4"})
_AUTH_RELAY_SCHEMES = frozenset({"http", "https", "socks5", "socks5h"})


def validate_proxy(url: str | None) -> None:
    """Validate proxy URL syntax, scheme, host/port, and auth-relay compatibility."""
    if not url:
        return
    try:
        parts = urlsplit(url)
        scheme = (parts.scheme or "").lower()
        host = parts.hostname
        port = parts.port
        username, password = parts.username, parts.password
    except ValueError as e:
        raise ProfileError(
            f"Cannot parse proxy URL: {e}. Expected scheme://[user:pass@]host:port "
            "(e.g. socks5://127.0.0.1:1080 or http://user:pass@proxy.example:8080)."
        ) from e
    if scheme not in _SUPPORTED_PROXY_SCHEMES:
        raise ProfileError(
            f"Unsupported proxy scheme {scheme!r}. "
            f"Use one of: {', '.join(sorted(_SUPPORTED_PROXY_SCHEMES))}."
        )
    if not host or port is None:
        raise ProfileError(
            "Proxy URL must include both host and port "
            "(e.g. socks5://127.0.0.1:1080 or http://user:pass@proxy.example:8080)."
        )
    if (username is not None or password is not None) and scheme not in _AUTH_RELAY_SCHEMES:
        raise ProfileError(
            f"Authenticated proxy relay supports {', '.join(sorted(_AUTH_RELAY_SCHEMES))} only "
            f"(not {scheme!r})."
        )


def profile_path(name: str) -> Path:
    check_name(name)
    return PROFILES_DIR / f"{name}.json"


def _mkdir_private(d: Path) -> None:
    if IS_WINDOWS:
        d.mkdir(parents=True, exist_ok=True)
        return
    for part in reversed([d, *d.parents]):
        part.mkdir(mode=DIR_MODE, exist_ok=True)


def _write_private(path: Path, text: str) -> None:
    """Atomic temp-file + fsync + os.replace write (0600 permissions on POSIX)."""
    _mkdir_private(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        f = os.fdopen(fd, "w", encoding="utf-8")
    except BaseException:
        os.close(fd)
        os.unlink(tmp)
        raise
    try:
        with f:
            if not IS_WINDOWS and hasattr(os, "fchmod"):
                os.fchmod(f.fileno(), FILE_MODE)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


_harden_warned = False


def harden_permissions() -> tuple[list[str], list[str]]:
    """Enforce 0700 on data directories and 0600 on profile JSONs (POSIX only)."""
    global _harden_warned
    if IS_WINDOWS:
        return [], []
    changed: list[str] = []
    failed: list[str] = []
    targets: list[tuple[Path, int]] = [(d, DIR_MODE) for d in (BASE, PROFILES_DIR, UDD_DIR, RUN_DIR)]
    if PROFILES_DIR.is_dir():
        targets += [(f, FILE_MODE) for f in PROFILES_DIR.glob("*.json")]
    for p, mode in targets:
        try:
            if not p.exists() or (p.stat().st_mode & 0o777) == mode:
                continue
            p.chmod(mode)
            changed.append(str(p))
        except OSError:
            failed.append(str(p))
    if failed and not _harden_warned:
        _harden_warned = True
        print(
            f"Warning: could not tighten permissions on {', '.join(failed[:5])}"
            f"{' ...' if len(failed) > 5 else ''}. Run chmod 700/600 manually.",
            file=sys.stderr,
        )
    return changed, failed


def list_names() -> list[str]:
    if not PROFILES_DIR.exists():
        return []
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json"))


def load(name: str) -> DeviceProfile:
    p = profile_path(name)
    if not p.exists():
        raise ProfileError(
            f"Profile not found: {name}. Existing profiles: {', '.join(list_names()) or '(none)'}"
        )
    try:
        return DeviceProfile.from_dict(json.loads(p.read_text(encoding="utf-8")))
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        raise ProfileError(f"Profile {name} is corrupted: {e}") from e


def save(prof: DeviceProfile) -> None:
    harden_permissions()
    _write_private(
        profile_path(prof.name),
        json.dumps(prof.to_dict(), ensure_ascii=False, indent=2),
    )


def create(name: str, preset: str, **kw) -> DeviceProfile:
    check_name(name)
    if profile_path(name).exists():
        raise ProfileError(f"Profile already exists: {name}. Choose another name or delete it first.")
    if preset not in PRESETS:
        raise ProfileError(f"Unknown preset: {preset}. Available: {', '.join(PRESETS)}")
    validate_proxy(kw.get("proxy"))
    harden_permissions()
    prof = build_profile(name, preset, **kw)
    save(prof)
    return prof


def update(name: str, fields: dict) -> DeviceProfile:
    """Update only mutable runtime configuration fields.

    Machine identity fields (os, UA, WebGL, hardware_concurrency, seed,
    fp_version, etc.) are immutable — create a new profile for a new machine.
    """
    prof = load(name)
    MUTABLE = {"proxy", "webrtc_policy", "timezone", "accept_lang"}
    illegal = set(fields) - MUTABLE
    if illegal:
        raise ProfileError(
            f"Immutable identity fields cannot be modified in place: {', '.join(sorted(illegal))}. "
            f"Only {sorted(MUTABLE)} may be updated; create a new profile for a different machine."
        )
    if "proxy" in fields:
        validate_proxy(fields["proxy"])
    if "webrtc_policy" in fields and fields["webrtc_policy"] not in WEBRTC_POLICIES:
        raise ProfileError(
            f"webrtc_policy must be one of {sorted(WEBRTC_POLICIES)} to prevent non-proxied UDP leaks."
        )
    d = prof.to_dict()
    d.update(fields)
    prof = DeviceProfile.from_dict(d)
    save(prof)
    return prof


def delete(name: str, remove_udd: bool = False) -> None:
    if running(name):
        raise ProfileError(f"Profile {name} is currently running. Stop it before deleting.")
    p = profile_path(name)
    if not p.exists():
        raise ProfileError(f"Profile not found: {name}")
    p.unlink()
    if remove_udd:
        shutil.rmtree(UDD_DIR / name, ignore_errors=True)


def _run_path(name: str) -> Path:
    check_name(name)
    return RUN_DIR / f"{name}.json"


_spawned: dict[str, subprocess.Popen] = {}


def _pid_alive_windows(pid: int) -> bool:
    import ctypes

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        # ERROR_ACCESS_DENIED (5) means the process exists but belongs to another context.
        return ctypes.GetLastError() == 5
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def _alive(pid: int, name: str | None = None) -> bool:
    """Cross-platform check whether a PID is alive, non-zombie, and owns this profile's UDD."""
    if pid is None or pid <= 0:
        return False
    if name is not None and name in _spawned:
        proc = _spawned[name]
        if proc.pid == pid and proc.poll() is not None:
            return False
    if IS_WINDOWS:
        return _pid_alive_windows(pid)
    if IS_LINUX:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            return False
        try:
            if stat.rsplit(")", 1)[1].split()[0] == "Z":
                return False
        except IndexError:
            return False
        if name is not None:
            try:
                cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                return False
            needle = re.compile(
                b"--user-data-dir=" + re.escape(str(UDD_DIR / name).encode()) + b"(?:\x00| |$)"
            )
            if not needle.search(cmdline):
                return False
        return True
    # macOS / BSD fallback using os.kill(pid, 0) + `ps`
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    try:
        res = subprocess.run(
            ["ps", "-o", "state=,command=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=2,
        )
        out = res.stdout.strip()
        if not out:
            return False
        state, _, cmdline = out.partition(" ")
        if state.startswith("Z"):
            return False
        if name is not None and f"--user-data-dir={UDD_DIR / name}" not in cmdline:
            return False
    except Exception:
        pass
    return True


def running(name: str) -> dict | None:
    """Return running lease info {pid, port, started_at} or None (auto-prunes stale leases)."""
    f = _run_path(name)
    if not f.exists():
        return None
    try:
        info = json.loads(f.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        f.unlink(missing_ok=True)
        return None
    if info.get("starting"):
        if time.time() - info.get("started_at", 0) <= STARTING_GRACE:
            return info
        f.unlink(missing_ok=True)
        return None
    if not _alive(info.get("pid", -1), name):
        relay_pid = int(info.get("relay_pid") or 0)
        if relay_pid > 0:
            _terminate_pid(relay_pid, name=None, timeout=2.0)
        f.unlink(missing_ok=True)
        _spawned.pop(name, None)
        return None
    return info


def all_running() -> dict[str, dict]:
    if not RUN_DIR.exists():
        return {}
    out = {}
    for f in RUN_DIR.glob("*.json"):
        if not _NAME_RE.fullmatch(f.stem):
            continue
        info = running(f.stem)
        if info:
            out[f.stem] = info
    return out


def occupant_of_port(port: int) -> str | None:
    """Return the profile name currently holding the given CDP debug port, if any."""
    for name, info in all_running().items():
        if info.get("port") == port:
            return name
    return None


def _port_taken(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


_FORBIDDEN_EXTRA = (
    "--user-data-dir",
    "--user-agent",
    "--fp-",
    "--proxy-",
    "--host-resolver-rules",
    "--host-rules",
    "--lang",
    "--accept-lang",
    "--force-device-scale-factor",
    "--window-size",
    "--enable-features",
    "--disable-features",
    "--js-flags",
    "--enable-blink-features",
    "--disable-blink-features",
    "--load-extension",
    "--remote-debugging-",
    "--remote-allow-origins",
    "--profile-directory",
    "--disable-field-trial-config",
    "--no-sandbox",
)


def _check_extra(extra: list[str]) -> None:
    def norm(a: str) -> str:
        return "--" + a.lstrip("-") if a.startswith("-") else a

    bad = [a for a in extra if norm(a).startswith(_FORBIDDEN_EXTRA)]
    if bad:
        raise ProfileError(
            f"Disallowed extra flags: {', '.join(bad)}. Modify identity/network settings via "
            "profile configuration; use debug_port= or no_sandbox=True for debug/sandbox flags."
        )


def _acquire_lease(name: str) -> None:
    _mkdir_private(RUN_DIR)
    path = _run_path(name)
    for attempt in (1, 2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, FILE_MODE)
        except FileExistsError:
            cur = running(name)
            if cur or attempt == 2:
                if not cur:
                    cur = {"pid": 0, "started_at": time.time()}
                age = int(time.time() - cur.get("started_at", 0))
                idle = [n for n in list_names() if n != name and not running(n)]
                state = (
                    "is starting"
                    if cur.get("starting") or not cur.get("pid")
                    else f"is already running (pid={cur['pid']}, started {age}s ago)"
                )
                raise ProfileError(
                    f"Profile {name} {state}. Stop it first or pick an idle profile: "
                    f"{', '.join(idle[:6]) if idle else 'none'}"
                )
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps({"pid": 0, "starting": True, "started_at": time.time()}))
        return


def launch(
    name: str,
    debug_port: int | None = None,
    no_sandbox: bool = False,
    extra: list[str] | None = None,
) -> dict:
    """Launch a profile instance under an exclusive lease (sandbox enabled by default)."""
    harden_permissions()
    extra = list(extra or [])
    _check_extra(extra)
    binp = chrome_bin()
    if not binp.exists():
        raise ProfileError(
            f"Chromium binary not found: {binp}. Set LENSKU_BROWSER_BIN or build via scripts/build.sh."
        )
    prof = load(name)
    _acquire_lease(name)
    try:
        return _launch_held(name, prof, binp, debug_port, no_sandbox, extra)
    except BaseException:
        proc = _spawned.pop(name, None)
        if proc is not None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    proc.kill()
            except Exception:
                pass
        _run_path(name).unlink(missing_ok=True)
        raise


def _start_proxy_relay(upstream_url: str) -> tuple[subprocess.Popen, dict]:
    """Spawn a detached loopback proxy relay passing credentials over stdin only."""
    relay_script = str(Path(__file__).resolve().with_name("proxy_relay.py"))
    proc = subprocess.Popen(
        [sys.executable, relay_script],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:
        proc.stdin.write(json.dumps({"upstream": upstream_url}) + "\n")
        proc.stdin.flush()
        proc.stdin.close()
        line = proc.stdout.readline()
        proc.stdout.close()
        if not line:
            err = (proc.stderr.read() if proc.stderr else "").strip()
            raise ProfileError(f"Failed to start local proxy relay: {err or 'process exited early'}")
        info = json.loads(line)
        if "local_proxy" not in info or "port" not in info:
            raise ProfileError(f"Invalid relay handshake: {line.strip()}")
        if proc.stderr:
            proc.stderr.close()
        return proc, info
    except BaseException:
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        raise


def _launch_held(
    name: str,
    prof: DeviceProfile,
    binp: Path,
    debug_port: int | None,
    no_sandbox: bool,
    extra: list[str],
) -> dict:
    udd = UDD_DIR / name
    _mkdir_private(udd)

    relay_proc: subprocess.Popen | None = None
    relay_info: dict | None = None
    proxy_override: str | None = None
    if prof.proxy and _proxy_has_auth(prof.proxy):
        relay_proc, relay_info = _start_proxy_relay(prof.proxy)
        proxy_override = relay_info["local_proxy"]

    try:
        cmd = [
            str(binp),
            *prof.to_chrome_args(str(udd), proxy_override=proxy_override),
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if no_sandbox:
            cmd.append("--no-sandbox")
        if debug_port:
            if _port_taken(debug_port):
                raise ProfileError(f"Debug port {debug_port} is already in use.")
            cmd += [f"--remote-debugging-port={debug_port}", "--remote-allow-origins=*"]
        cmd += extra

        proc = subprocess.Popen(
            cmd,
            env={**os.environ, **prof.launch_env()},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except BaseException:
        if relay_proc is not None:
            _terminate_pid(relay_proc.pid, name=None, timeout=2.0)
        raise

    _spawned[name] = proc
    info: dict = {"pid": proc.pid, "port": debug_port, "started_at": time.time()}
    if relay_proc is not None and relay_info is not None:
        info["relay_pid"] = relay_proc.pid
        info["relay_port"] = relay_info["port"]
    _write_private(_run_path(name), json.dumps(info))
    return info


def _terminate_pid(pid: int, name: str | None = None, timeout: float = 6.0) -> None:
    """Cross-platform graceful terminate + forceful kill fallback for a PID."""
    if pid <= 0:
        return
    if IS_WINDOWS:
        proc = _spawned.get(name) if name else None
        if proc is not None and proc.pid == pid:
            try:
                proc.terminate()
                proc.wait(timeout=timeout)
                return
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                return
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T"],
                capture_output=True,
                timeout=3,
            )
        except Exception:
            pass
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not _alive(pid, name):
                return
            time.sleep(0.2)
        if _alive(pid, name):
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    timeout=3,
                )
            except Exception:
                pass
        return

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not _alive(pid, name):
            return
        time.sleep(0.2)
    if _alive(pid, name):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def stop(name: str, timeout: float = 6.0) -> bool:
    """Gracefully stop a running profile instance (and any attached proxy relay)."""
    info = running(name)
    if not info:
        return False
    deadline0 = time.time() + STOP_STARTING_WAIT
    while info and info.get("starting") and time.time() < deadline0:
        time.sleep(0.2)
        info = running(name)
    if not info or info.get("starting"):
        return False
    pid = int(info.get("pid") or 0)
    relay_pid = int(info.get("relay_pid") or 0)
    if pid <= 0:
        _run_path(name).unlink(missing_ok=True)
        return False
    _terminate_pid(pid, name=name, timeout=timeout)
    if relay_pid > 0:
        _terminate_pid(relay_pid, name=None, timeout=2.0)
    _run_path(name).unlink(missing_ok=True)
    _spawned.pop(name, None)
    return True


def mask_proxy(url: str | None) -> str | None:
    """Mask any embedded password in a proxy URL (never raises)."""
    if not url:
        return url
    try:
        parts = urlsplit(url)
        if parts.password is None:
            return url
        host = parts.hostname or ""
        if ":" in host:
            host = f"[{host}]"
        netloc = f"{parts.username or ''}:***@{host}"
        if parts.port is not None:
            netloc += f":{parts.port}"
        return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    except ValueError:
        return _UNPARSEABLE_PROXY


def _proxy_has_auth(url: str | None) -> bool:
    if not url:
        return False
    try:
        parts = urlsplit(url)
        return parts.username is not None or parts.password is not None
    except ValueError:
        return True


def view(name: str) -> dict:
    """Expanded profile view with raw fields, effective values, warnings, and lease state."""
    prof = load(name)
    return {
        "raw": prof.to_dict(),
        "proxy_masked": mask_proxy(prof.proxy),
        "proxy_has_auth": _proxy_has_auth(prof.proxy),
        "effective": {
            "timezone": prof.tz(),
            "accept_lang": prof.lang(),
            "window_size": prof.effective_window_size(),
            "screen_wh": list(prof.screen_wh()),
        },
        "warnings": prof.geo_consistency_warnings(),
        "running": running(name),
        "udd_exists": (UDD_DIR / name).exists(),
        "fp_version": prof.fp_version,
        "fp_current": _fpv.current(),
    }


def list_view() -> list[dict]:
    """Summary list view across all stored profiles (proxy-masked, corruption-tolerant)."""
    live = all_running()
    out = []
    for n in list_names():
        try:
            prof = load(n)
        except ProfileError as e:
            out.append({"name": n, "error": str(e)})
            continue
        try:
            warns = len(prof.geo_consistency_warnings())
        except Exception:
            warns = 0
        out.append({
            "name": n,
            "preset": prof.preset,
            "os": prof.os,
            "timezone": prof.tz(),
            "timezone_set": prof.timezone is not None,
            "accept_lang": prof.lang(),
            "lang_set": prof.accept_lang is not None,
            "proxy": mask_proxy(prof.proxy),
            "proxy_has_auth": _proxy_has_auth(prof.proxy),
            "seed": prof.seed,
            "warnings": warns,
            "running": live.get(n),
        })
    return out
