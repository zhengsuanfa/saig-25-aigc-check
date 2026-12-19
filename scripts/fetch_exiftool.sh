#!/usr/bin/env bash
# Fetch the pinned ExifTool Perl distribution (independent metadata reader).
# Source: https://exiftool.org  License: Perl (Artistic/GPL)  Size: ~7.5 MB tar.gz
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VER="13.69"
SHA="6426f72d4c1e4f5893f0d00da7b4131512c31722bed07fc15f189f50b2c9af36"
DEST="$ROOT/backend/vendor"
if [ -x "$DEST/exiftool/exiftool" ] && grep -q "$VER" "$DEST/exiftool/.version" 2>/dev/null; then
  echo "exiftool $VER already present"; exit 0
fi
mkdir -p "$DEST"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
URL="https://exiftool.org/Image-ExifTool-$VER.tar.gz"
curl -fsSL --retry 3 -o "$TMP/et.tgz" "$URL" || curl -fsSL --retry 3 -o "$TMP/et.tgz" "https://sourceforge.net/projects/exiftool/files/Image-ExifTool-$VER.tar.gz/download"
GOT="$(shasum -a 256 "$TMP/et.tgz" | awk '{print $1}')"
if [ "$GOT" != "$SHA" ]; then echo "checksum mismatch: $GOT" >&2; exit 1; fi
tar -xzf "$TMP/et.tgz" -C "$TMP"
rm -rf "$DEST/exiftool"
mkdir -p "$DEST/exiftool"
cp -R "$TMP/Image-ExifTool-$VER/exiftool" "$TMP/Image-ExifTool-$VER/lib" "$DEST/exiftool/"
echo "$VER $SHA" > "$DEST/exiftool/.version"
echo "exiftool $VER installed to $DEST/exiftool"
