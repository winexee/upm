#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
OUT_DIR="${OUT_DIR:-$PROJECT_DIR/dist}"

if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
else
    VERSION="$(python3 -c "import sys; sys.path.insert(0, '$PROJECT_DIR'); import upm; print(upm.__version__)")"
fi

ARCH="${ARCH:-x86_64}"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

APPDIR="$WORK_DIR/UPM.AppDir"
mkdir -p \
    "$APPDIR/usr/share/upm/data" \
    "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/icons/hicolor/scalable/apps" \
    "$OUT_DIR"

# 1. Python paket dosyalarını AppDir içine kopyala
cp -a "$PROJECT_DIR/upm" "$APPDIR/usr/share/upm/"
find "$APPDIR/usr/share/upm" -type d -name "__pycache__" -exec rm -rf {} +
find "$APPDIR/usr/share/upm" -type f -name "*.py[co]" -delete

# 2. Masaüstü dosyası ve vektör simge
cp "$PROJECT_DIR/data/io.github.upm.svg" "$APPDIR/usr/share/upm/data/io.github.upm.svg"
cp "$PROJECT_DIR/data/io.github.upm.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/io.github.upm.svg"
cp "$PROJECT_DIR/data/io.github.upm.svg" "$APPDIR/io.github.upm.svg"
ln -sf "io.github.upm.svg" "$APPDIR/.DirIcon"

sed 's|^Exec=upm %f$|Exec=AppRun %f|' "$PROJECT_DIR/data/io.github.upm.desktop" \
    > "$APPDIR/io.github.upm.desktop"
cp "$APPDIR/io.github.upm.desktop" "$APPDIR/usr/share/applications/io.github.upm.desktop"

# 3. AppRun — PYTHONPATH ve GI_TYPELIB_PATH ortamlarını güvenli biçimde ayarlayıp argümanları aktarır
cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

APPDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PYTHONPATH="${APPDIR}/usr/share/upm${PYTHONPATH:+:$PYTHONPATH}"
export XDG_DATA_DIRS="${APPDIR}/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"

TYPELIB_CANDIDATES=(
    "${APPDIR}/usr/lib/girepository-1.0"
    "/usr/lib/x86_64-linux-gnu/girepository-1.0"
    "/usr/lib64/girepository-1.0"
    "/usr/lib/girepository-1.0"
)
NEW_GI_PATH="${GI_TYPELIB_PATH:-}"
for dir in "${TYPELIB_CANDIDATES[@]}"; do
    if [[ -d "$dir" ]]; then
        NEW_GI_PATH="${NEW_GI_PATH:+${NEW_GI_PATH}:}${dir}"
    fi
done
if [[ -n "$NEW_GI_PATH" ]]; then
    export GI_TYPELIB_PATH="$NEW_GI_PATH"
fi

exec python3 -m upm.main "$@"
EOF
chmod 0755 "$APPDIR/AppRun"

# 4. appimagetool aracını bul (yoksa APPIMAGETOOL ortam değişkenini kullan)
APPIMAGETOOL_BIN="${APPIMAGETOOL:-}"
if [[ -z "$APPIMAGETOOL_BIN" ]]; then
    if command -v appimagetool >/dev/null 2>&1; then
        APPIMAGETOOL_BIN="$(command -v appimagetool)"
    elif command -v appimagetool-x86_64.AppImage >/dev/null 2>&1; then
        APPIMAGETOOL_BIN="$(command -v appimagetool-x86_64.AppImage)"
    else
        echo "Hata: 'appimagetool' bulunamadı. Lütfen appimagetool kurun veya APPIMAGETOOL yolunu belirtin." >&2
        exit 1
    fi
fi

TARGET_APPIMAGE="$OUT_DIR/UPM-${VERSION}-${ARCH}.AppImage"
ARCH="$ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$APPIMAGETOOL_BIN" --no-appstream "$APPDIR" "$TARGET_APPIMAGE"
chmod 0755 "$TARGET_APPIMAGE"

echo "AppImage paketi başarıyla oluşturuldu: $TARGET_APPIMAGE"
