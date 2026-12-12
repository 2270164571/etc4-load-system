#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if [[ -x "$ROOT/.venv/bin/python" ]]; then
  PYTHON_BIN="$ROOT/.venv/bin/python"
fi

if [[ "${SKIP_FRONTEND:-0}" != "1" ]]; then
  echo "[1/4] Building Vue frontend..."
  (cd "$ROOT/web" && npm run build)
fi

echo "[2/4] Verifying PyInstaller..."
"$PYTHON_BIN" -m PyInstaller --version

DIST_ROOT="$ROOT/output/desktop/macos"
WORK_ROOT="$ROOT/build/pyinstaller-mac"
rm -rf "$DIST_ROOT" "$WORK_ROOT"

echo "[3/4] Running PyInstaller (.app bundle)..."
"$PYTHON_BIN" -m PyInstaller \
  --noconfirm --clean \
  --distpath "$DIST_ROOT" \
  --workpath "$WORK_ROOT" \
  "$ROOT/build/cet_workbench.spec"

VERSION="$("$PYTHON_BIN" -c 'from exam_workbench.version import APP_VERSION; print(APP_VERSION)')"
ARCH="$(uname -m)"
APP_PATH="$DIST_ROOT/CET-Workbench.app"
DMG_STAGING="$DIST_ROOT/dmg-staging"
DMG_PATH="$DIST_ROOT/CET-Workbench-v${VERSION}-macOS-${ARCH}.dmg"

echo "[4/4] Creating DMG image: $DMG_PATH"
rm -rf "$DMG_STAGING" "$DMG_PATH"
mkdir -p "$DMG_STAGING"
cp -R "$APP_PATH" "$DMG_STAGING/"
ln -s /Applications "$DMG_STAGING/Applications"

hdiutil create \
  -volname "CET-Workbench" \
  -srcfolder "$DMG_STAGING" \
  -ov -format UDZO \
  "$DMG_PATH"

rm -rf "$DMG_STAGING"
echo "Done!"
echo "  App Bundle: $APP_PATH"
echo "  DMG Image : $DMG_PATH"
