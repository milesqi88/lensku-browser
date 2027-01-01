"""Zero-dependency prebuilt binary installer for Lensku Browser (Linux x64).

Downloads the official GitHub Release runtime tarball + SHA-256 checksum,
verifies the digest before extraction, blocks tar path traversal, and atomically
installs into `~/.lensku-browser/bin/` (auto-detected by CLI, WebUI, and MCP).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from src import profile_store as store

GITHUB_REPO = "milesqi88/lensku-browser"
ASSET_NAME = "lensku-browser-linux-x64.tar.gz"
SHA_ASSET_NAME = f"{ASSET_NAME}.sha256"
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_USER_AGENT = "lensku-browser-installer/1.0"


class InstallError(RuntimeError):
    """Raised when prebuilt binary installation fails."""


def is_linux_x64() -> bool:
    return sys.platform.startswith("linux") and platform.machine().lower() in ("x86_64", "amd64")


def resolve_release_tag(version: str = "latest", timeout: float = 15.0) -> str:
    if version and version != "latest":
        return version if version.startswith("v") else f"v{version}"
    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": _USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise InstallError(
            f"Failed to resolve latest release from GitHub API ({api_url}): {e}. "
            "Tip: pass `--version v0.2.1` explicitly if GitHub API is rate-limited."
        ) from e
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise InstallError(f"GitHub release payload missing tag_name: {api_url}")
    return tag


def asset_urls(tag: str) -> tuple[str, str]:
    base = f"https://github.com/{GITHUB_REPO}/releases/download/{tag}"
    return f"{base}/{ASSET_NAME}", f"{base}/{SHA_ASSET_NAME}"


def parse_sha256_file(text: str, expected_name: str = ASSET_NAME) -> str:
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if not parts:
            continue
        digest = parts[0].strip().lower()
        fname = parts[1].lstrip("*").strip() if len(parts) > 1 else expected_name
        if fname == expected_name or Path(fname).name == expected_name:
            if not _SHA256_RE.fullmatch(digest):
                raise InstallError(f"Invalid SHA-256 digest format in checksum file: {digest!r}")
            return digest
    raise InstallError(f"Checksum for {expected_name} not found in .sha256 file")


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def verify_sha256(file_path: Path, expected_hex: str) -> str:
    actual = compute_sha256(file_path)
    if actual != expected_hex.lower():
        raise InstallError(
            f"SHA-256 mismatch for {file_path.name}: expected {expected_hex.lower()}, got {actual}"
        )
    return actual


def _strip_member_name(name: str, strip_components: int) -> str | None:
    cleaned = name.lstrip("./")
    if not cleaned:
        return None
    parts = [p for p in Path(cleaned).parts if p not in ("", ".")]
    if any(p == ".." for p in parts) or name.startswith("/"):
        raise InstallError(f"Refusing unsafe archive member path: {name!r}")
    if len(parts) <= strip_components:
        return None
    rel = Path(*parts[strip_components:])
    if rel.is_absolute() or any(p == ".." for p in rel.parts):
        raise InstallError(f"Refusing unsafe stripped path: {rel}")
    return str(rel)


def safe_extract_tar_gz(tar_path: Path, dest_dir: Path, strip_components: int = 1) -> int:
    """Safely extract a .tar.gz archive into dest_dir using atomic swap."""
    dest_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{dest_dir.name}.staging.", dir=str(dest_dir.parent)))
    staging_resolved = staging.resolve()
    extracted = 0
    try:
        with tarfile.open(tar_path, "r:gz") as tf:
            for member in tf.getmembers():
                if member.isdev() or member.ischr() or member.isblk() or member.isfifo():
                    raise InstallError(f"Refusing special device archive entry: {member.name!r}")
                rel_str = _strip_member_name(member.name, strip_components)
                if rel_str is None:
                    continue
                target = (staging / rel_str).resolve()
                if staging_resolved != target and staging_resolved not in target.parents:
                    raise InstallError(f"Path traversal blocked for archive entry: {member.name!r}")
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.issym():
                    link_target = (target.parent / member.linkname).resolve()
                    if staging_resolved != link_target and staging_resolved not in link_target.parents:
                        raise InstallError(
                            f"Refusing symlink escaping destination: {member.name!r} -> {member.linkname!r}"
                        )
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.symlink(member.linkname, target)
                    extracted += 1
                elif member.islnk():
                    rel_link = _strip_member_name(member.linkname, strip_components)
                    if not rel_link:
                        raise InstallError(f"Invalid hardlink target: {member.linkname!r}")
                    link_src = (staging / rel_link).resolve()
                    if staging_resolved != link_src and staging_resolved not in link_src.parents:
                        raise InstallError(f"Refusing hardlink escaping destination: {member.name!r}")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.link(link_src, target)
                    extracted += 1
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    src_f = tf.extractfile(member)
                    if src_f is None:
                        continue
                    with src_f, target.open("wb") as out_f:
                        shutil.copyfileobj(src_f, out_f, length=1024 * 1024)
                    mode = member.mode & 0o777
                    if mode:
                        os.chmod(target, mode)
                    extracted += 1

        backup = None
        if dest_dir.exists():
            backup = dest_dir.parent / f".{dest_dir.name}.prev.{os.getpid()}"
            if backup.exists():
                shutil.rmtree(backup)
            dest_dir.rename(backup)
        try:
            staging.rename(dest_dir)
        except Exception:
            if backup and backup.exists() and not dest_dir.exists():
                backup.rename(dest_dir)
            raise
        if backup and backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        return extracted
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def _download_file(url: str, dest: Path, timeout: float = 120.0, quiet: bool = False) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    total_written = 0
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
            content_len = int(resp.headers.get("Content-Length") or 0)
            last_pct = -1
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                out.write(chunk)
                total_written += len(chunk)
                if not quiet and content_len > 0:
                    pct = int(total_written * 100 / content_len)
                    if pct >= last_pct + 10 or pct == 100:
                        last_pct = pct
                        mb = total_written / (1024 * 1024)
                        tot_mb = content_len / (1024 * 1024)
                        sys.stderr.write(f"\rDownloading {dest.name}: {mb:.1f}/{tot_mb:.1f} MB ({pct}%)")
                        sys.stderr.flush()
            if not quiet and content_len > 0:
                sys.stderr.write("\n")
    except (urllib.error.URLError, TimeoutError) as e:
        raise InstallError(f"Download failed for {url}: {e}") from e
    return total_written


def install_binary(
    *,
    version: str = "latest",
    dest: Path | None = None,
    force: bool = False,
    dry_run: bool = False,
    quiet: bool = False,
) -> dict:
    target_dir = Path(dest).expanduser() if dest else (store.BASE / "bin")
    chrome_path = target_dir / "chrome"
    already = chrome_path.is_file()

    if not dry_run and not is_linux_x64():
        raise InstallError(
            f"Prebuilt binaries are currently Linux x64 only (detected {sys.platform}/{platform.machine()}). "
            "On macOS/Windows, use `docker compose up` (Docker/WSL2) or set `LENSKU_BROWSER_BIN`."
        )

    if already and not force and not dry_run:
        return {
            "status": "already_installed",
            "version": version,
            "destination": str(target_dir),
            "binary": str(chrome_path),
            "platform_supported": is_linux_x64(),
        }

    tag = resolve_release_tag(version)
    tar_url, sha_url = asset_urls(tag)
    if dry_run:
        return {
            "status": "dry_run",
            "version": tag,
            "destination": str(target_dir),
            "binary": str(chrome_path),
            "already_installed": already,
            "platform_supported": is_linux_x64(),
            "tarball_url": tar_url,
            "sha256_url": sha_url,
        }

    with tempfile.TemporaryDirectory(prefix="lensku-install-") as tmp:
        tmp_path = Path(tmp)
        sha_file = tmp_path / SHA_ASSET_NAME
        tar_file = tmp_path / ASSET_NAME
        _download_file(sha_url, sha_file, timeout=30.0, quiet=True)
        expected_sha = parse_sha256_file(sha_file.read_text(encoding="utf-8"), ASSET_NAME)
        size_bytes = _download_file(tar_url, tar_file, timeout=300.0, quiet=quiet)
        actual_sha = verify_sha256(tar_file, expected_sha)
        count = safe_extract_tar_gz(tar_file, target_dir, strip_components=1)

    if not chrome_path.is_file():
        raise InstallError(f"Archive extracted ({count} files) but `chrome` binary was not found at {chrome_path}")
    cur_mode = chrome_path.stat().st_mode
    chrome_path.chmod(cur_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    return {
        "status": "installed",
        "version": tag,
        "destination": str(target_dir),
        "binary": str(chrome_path),
        "sha256": actual_sha,
        "bytes": size_bytes,
        "files_extracted": count,
    }
