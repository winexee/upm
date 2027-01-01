#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
OUT_DIR="${OUT_DIR:-$PROJECT_DIR/dist}"

if ! command -v flatpak-builder >/dev/null 2>&1 || ! command -v flatpak >/dev/null 2>&1; then
    echo "Hata: 'flatpak' ve 'flatpak-builder' araçları gerekli." >&2
    exit 1
fi

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
else
    VERSION="$(python3 -c "import sys; sys.path.insert(0, '$PROJECT_DIR'); import upm; print(upm.__version__)")"
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

BUILD_DIR="$WORK_DIR/build-dir"
REPO_DIR="$WORK_DIR/repo"
mkdir -p "$OUT_DIR"

flatpak-builder \
    --force-clean \
    --user \
    --repo="$REPO_DIR" \
    "$BUILD_DIR" \
    "$PROJECT_DIR/packaging/flatpak/io.github.upm.yml"

TARGET_FLATPAK="$OUT_DIR/upm-${VERSION}.flatpak"
flatpak build-bundle \
    "$REPO_DIR" \
    "$TARGET_FLATPAK" \
    io.github.upm

echo "Flatpak paketi başarıyla oluşturuldu: $TARGET_FLATPAK"
