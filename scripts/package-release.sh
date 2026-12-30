#!/usr/bin/env bash
# Package a clean Linux x64 Lensku Browser runtime tarball from a Chromium build output directory.
#
# Usage:
#   bash scripts/package-release.sh [OUT_DIR] [OUTPUT_TARBALL]
#   bash scripts/package-release.sh --dry-run [OUT_DIR]
#
# Compliance guard:
#   By default, this script verifies that OUT_DIR/args.gn sets:
#     - is_chrome_branded = false
#     - proprietary_codecs = false
#     - enable_widevine = false
#   This prevents accidentally bundling patented codecs or Widevine CDM into a
#   public release archive. Set ALLOW_NON_DEFAULT_BUILD=1 only for private local builds.
set -euo pipefail

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
  shift
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="${1:-${HOME}/chromium/src/out/Default}"
ARCHIVE="${2:-${REPO_ROOT}/dist/lensku-browser-linux-x64.tar.gz}"

RUNTIME_FILES=(
  "chrome"
  "chrome_crashpad_handler"
  "chrome_sandbox"
  "icudtl.dat"
  "v8_context_snapshot.bin"
  "snapshot_blob.bin"
  "chrome_100_percent.pak"
  "chrome_200_percent.pak"
  "resources.pak"
  "headless_lib_data.pak"
  "headless_lib_strings.pak"
  "libEGL.so"
  "libGLESv2.so"
  "libffmpeg.so"
  "libvk_swiftshader.so"
  "libvulkan.so.1"
  "vk_swiftshader_icd.json"
)

check_args_gn() {
  local args_file="${OUT_DIR}/args.gn"
  if [[ ! -f "${args_file}" ]]; then
    echo "Warning: ${args_file} not found; skipping args.gn compliance check." >&2
    return 0
  fi
  if [[ "${ALLOW_NON_DEFAULT_BUILD:-0}" == "1" ]]; then
    echo "Warning: ALLOW_NON_DEFAULT_BUILD=1 set; bypassing args.gn compliance checks." >&2
    return 0
  fi
  local missing=0
  for key in "is_chrome_branded" "proprietary_codecs" "enable_widevine"; do
    if ! grep -Eq "^[[:space:]]*${key}[[:space:]]*=[[:space:]]*false" "${args_file}"; then
      echo "ERROR: ${args_file} does not explicitly set '${key} = false'." >&2
      missing=1
    fi
  done
  if [[ "${missing}" -ne 0 ]]; then
    echo "Refusing to package non-compliant build. Rebuild via scripts/build.sh (default free-codec flags)." >&2
    exit 1
  fi
  echo ">>> Compliance check passed (${args_file}: free codecs, no Widevine, unbranded)"
}

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo ">>> Dry-run mode"
  echo "    OUT_DIR: ${OUT_DIR}"
  echo "    ARCHIVE: ${ARCHIVE}"
  echo "    Runtime candidates: ${#RUNTIME_FILES[@]} files + locales/"
  [[ -d "${OUT_DIR}" ]] && check_args_gn || true
  exit 0
fi

if [[ ! -x "${OUT_DIR}/chrome" ]]; then
  echo "ERROR: Compiled binary not found or not executable: ${OUT_DIR}/chrome" >&2
  exit 1
fi

check_args_gn

STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT
BUNDLE="${STAGE}/lensku-browser"
mkdir -p "${BUNDLE}"

copied=0
for f in "${RUNTIME_FILES[@]}"; do
  if [[ -e "${OUT_DIR}/${f}" ]]; then
    cp -a "${OUT_DIR}/${f}" "${BUNDLE}/"
    copied=$((copied + 1))
  fi
done

if [[ -d "${OUT_DIR}/locales" ]]; then
  cp -a "${OUT_DIR}/locales" "${BUNDLE}/"
fi

# Include license & upstream notices inside the bundle
cp -f "${REPO_ROOT}/LICENSE" "${BUNDLE}/LICENSE"
cp -f "${REPO_ROOT}/THIRD_PARTY_NOTICES.md" "${BUNDLE}/THIRD_PARTY_NOTICES.md"

mkdir -p "$(dirname "${ARCHIVE}")"
tar -C "${STAGE}" -czf "${ARCHIVE}" "lensku-browser"
(cd "$(dirname "${ARCHIVE}")" && sha256sum "$(basename "${ARCHIVE}")" > "$(basename "${ARCHIVE}").sha256")

echo ">>> Packaged ${copied} runtime files (+ locales & notices) into:"
echo "    ${ARCHIVE} ($(du -h "${ARCHIVE}" | cut -f1))"
echo "    ${ARCHIVE}.sha256"
echo ">>> To use locally:"
echo "    mkdir -p ~/.lensku-browser/bin && tar -xzf ${ARCHIVE} --strip-components=1 -C ~/.lensku-browser/bin"
