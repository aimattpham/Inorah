#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APP="$ROOT/Inorah.app"
TMP="$(mktemp -d /private/tmp/inorah-build.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT
xcrun clang -fobjc-arc -fmodules -fmodules-cache-path="$TMP/module-cache" \
  -mmacosx-version-min=13.0 -O2 -framework AppKit -framework WebKit \
  "$ROOT/scripts/macos/Inorah.m" -o "$TMP/Inorah"
install -m 755 "$TMP/Inorah" "$APP/Contents/MacOS/Inorah"
codesign --force --sign - "$APP"
codesign --verify --strict "$APP"
echo "Built and signed $APP"
