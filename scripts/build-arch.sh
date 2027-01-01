#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
OUT_DIR="${OUT_DIR:-$PROJECT_DIR/dist}"

if ! command -v makepkg >/dev/null 2>&1; then
    echo "Hata: 'makepkg' bulunamadı. Bu betik Arch Linux (veya archlinux:latest container) üzerinde çalıştırılmalıdır." >&2
    exit 1
fi

if [[ "$(id -u)" -eq 0 ]]; then
    echo "Hata: 'makepkg' root olarak çalıştırılamaz. Lütfen normal bir kullanıcı ile çalıştırın." >&2
    exit 1
fi

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
else
    VERSION="$(python3 -c "import sys; sys.path.insert(0, '$PROJECT_DIR'); import upm; print(upm.__version__)")"
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

mkdir -p "$OUT_DIR"

# Temiz kaynak arşivi oluştur (upm-<sürüm>.tar.gz)
SRC_STAGE="$WORK_DIR/upm-${VERSION}"
mkdir -p "$SRC_STAGE"
cp -a "$PROJECT_DIR/upm" "$PROJECT_DIR/data" "$SRC_STAGE/"
find "$SRC_STAGE" -type d -name "__pycache__" -exec rm -rf {} +
find "$SRC_STAGE" -type f -name "*.py[co]" -delete

tar -czf "$WORK_DIR/upm-${VERSION}.tar.gz" -C "$WORK_DIR" "upm-${VERSION}"
sed "s|^pkgver=.*$|pkgver=${VERSION}|" "$PROJECT_DIR/packaging/arch/PKGBUILD" > "$WORK_DIR/PKGBUILD"

pushd "$WORK_DIR" >/dev/null
PKGEXT='.pkg.tar.zst' makepkg -f --noconfirm --nodeps
popd >/dev/null

BUILT_PKG="$(find "$WORK_DIR" -maxdepth 1 -name "upm-${VERSION}-1-any.pkg.tar.zst" | head -n 1)"
if [[ -z "$BUILT_PKG" || ! -f "$BUILT_PKG" ]]; then
    echo "Hata: Oluşturulan .pkg.tar.zst dosyası bulunamadı." >&2
    exit 1
fi

TARGET_PKG="$OUT_DIR/upm-${VERSION}-1-any.pkg.tar.zst"
cp "$BUILT_PKG" "$TARGET_PKG"
echo "Arch Linux paketi başarıyla oluşturuldu: $TARGET_PKG"
