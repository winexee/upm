#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
OUT_DIR="${OUT_DIR:-$PROJECT_DIR/dist}"

if ! command -v rpmbuild >/dev/null 2>&1; then
    echo "Hata: 'rpmbuild' bulunamadı. Lütfen rpm/rpm-build paketini kurun." >&2
    exit 1
fi

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
else
    VERSION="$(python3 -c "import sys; sys.path.insert(0, '$PROJECT_DIR'); import upm; print(upm.__version__)")"
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

RPM_TOP="$WORK_DIR/rpmbuild"
mkdir -p "$RPM_TOP"/{BUILD,RPMS,SOURCES,SPECS,SRPMS} "$OUT_DIR"

# Temiz kaynak arşivi oluştur (upm-<sürüm>.tar.gz)
SRC_STAGE="$WORK_DIR/upm-${VERSION}"
mkdir -p "$SRC_STAGE"
cp -a "$PROJECT_DIR/upm" "$PROJECT_DIR/data" "$SRC_STAGE/"
find "$SRC_STAGE" -type d -name "__pycache__" -exec rm -rf {} +
find "$SRC_STAGE" -type f -name "*.py[co]" -delete

tar -czf "$RPM_TOP/SOURCES/upm-${VERSION}.tar.gz" -C "$WORK_DIR" "upm-${VERSION}"
cp "$PROJECT_DIR/packaging/rpm/upm.spec" "$RPM_TOP/SPECS/upm.spec"

rpmbuild -bb \
    --define "_topdir $RPM_TOP" \
    --define "_version $VERSION" \
    --define "dist %{nil}" \
    "$RPM_TOP/SPECS/upm.spec"

BUILT_RPM="$(find "$RPM_TOP/RPMS/noarch" -maxdepth 1 -name "upm-${VERSION}-*.noarch.rpm" | head -n 1)"
if [[ -z "$BUILT_RPM" || ! -f "$BUILT_RPM" ]]; then
    echo "Hata: Oluşturulan .rpm dosyası bulunamadı." >&2
    exit 1
fi

TARGET_RPM="$OUT_DIR/upm-${VERSION}-1.noarch.rpm"
cp "$BUILT_RPM" "$TARGET_RPM"
echo "RPM paketi başarıyla oluşturuldu: $TARGET_RPM"
