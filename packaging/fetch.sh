#!/usr/bin/env bash
# fetch.sh URL HASH  →  prints the path of the verified download (cached in build/cache/)
# HASH is SHA-256 (64 hex) or SHA-512 (128 hex). A file that doesn't match is deleted and the build stops.
set -euo pipefail
url="$1"; want="$2"
cache="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/build/cache"
mkdir -p "$cache"
out="$cache/$(basename "${url%%\?*}" | sed 's/%2B/+/g')"
sum() { if [ ${#want} -eq 128 ]; then sha512sum "$1"; else sha256sum "$1"; fi | cut -d' ' -f1; }
if [ ! -f "$out" ] || [ "$(sum "$out")" != "$want" ]; then
  echo "downloading $(basename "$out")…" >&2
  curl -fsSL --retry 5 --retry-delay 3 -C - -o "$out.part" "$url" >&2 || curl -fsSL --retry 5 -o "$out.part" "$url" >&2
  mv "$out.part" "$out"
  got="$(sum "$out")"
  if [ "$got" != "$want" ]; then rm -f "$out"; echo "checksum mismatch for $url: $got" >&2; exit 1; fi
fi
echo "$out"
