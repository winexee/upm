#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
OUT_DIR="${OUT_DIR:-$PROJECT_DIR/dist}"

if ! command -v dpkg-deb >/dev/null 2>&1; then
    echo "Hata: 'dpkg-deb' bulunamadı. Lütfen dpkg paketini kurun." >&2
    exit 1
fi

# Sürümü argümandan veya tek kaynak olan upm/__init__.py dosyasından oku
if [[ -n "${1:-}" ]]; then
    VERSION="${1#v}"
else
    VERSION="$(python3 -c "import sys; sys.path.insert(0, '$PROJECT_DIR'); import upm; print(upm.__version__)")"
fi

PKG_NAME="upm"
DEB_VERSION="${VERSION}-1"
ARCH="all"
DEB_FILENAME="${PKG_NAME}_${DEB_VERSION}_${ARCH}.deb"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

PKG_ROOT="$STAGE_DIR/${PKG_NAME}_${DEB_VERSION}_${ARCH}"

mkdir -p \
    "$PKG_ROOT/DEBIAN" \
    "$PKG_ROOT/usr/bin" \
    "$PKG_ROOT/usr/share/upm/data" \
    "$PKG_ROOT/usr/share/applications" \
    "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$OUT_DIR"

# 1. Python kaynak dosyalarını (/usr/share/upm/upm) temiz biçimde kopyala
cp -a "$PROJECT_DIR/upm" "$PKG_ROOT/usr/share/upm/"
find "$PKG_ROOT/usr/share/upm" -type d -name "__pycache__" -exec rm -rf {} +
find "$PKG_ROOT/usr/share/upm" -type f -name "*.py[co]" -delete

# 2. Uygulama simgesi ve masaüstü kısayolu
cp "$PROJECT_DIR/data/io.github.upm.svg" "$PKG_ROOT/usr/share/upm/data/io.github.upm.svg"
cp "$PROJECT_DIR/data/io.github.upm.svg" "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.upm.svg"
sed "s|^Exec=upm %f$|Exec=/usr/bin/upm %f|" \
    "$PROJECT_DIR/data/io.github.upm.desktop" > "$PKG_ROOT/usr/share/applications/io.github.upm.desktop"

chmod 0644 \
    "$PKG_ROOT/usr/share/upm/data/io.github.upm.svg" \
    "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/io.github.upm.svg" \
    "$PKG_ROOT/usr/share/applications/io.github.upm.desktop"

# 3. Çalıştırıcı betik (/usr/bin/upm)
cat > "$PKG_ROOT/usr/bin/upm" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="/usr/share/upm${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m upm.main "$@"
EOF
chmod 0755 "$PKG_ROOT/usr/bin/upm"

# 4. Kurulu boyut (KiB) hesapla
INSTALLED_SIZE="$(du -sk "$PKG_ROOT/usr" | awk '{print $1}')"

# 5. DEBIAN/control
cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${DEB_VERSION}
Section: admin
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Mehmet Akif Şahin <winexee@users.noreply.github.com>
Homepage: https://github.com/winexee/upm
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, policykit-1 | pkexec
Description: Universal Package Manager (UPM)
 Modern GTK4 + Libadwaita desktop application for Linux to install
 .deb, .AppImage, .flatpakref, .rpm, .run, and .sh packages with one click
 and cleanly uninstall installed applications with leftover scanning.
EOF
chmod 0644 "$PKG_ROOT/DEBIAN/control"

# 6. DEBIAN/postinst
cat > "$PKG_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG_ROOT/DEBIAN/postinst"

# 7. DEBIAN/postrm
cat > "$PKG_ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF
chmod 0755 "$PKG_ROOT/DEBIAN/postrm"

# 8. .deb paketini derle
OUTPUT_DEB="$OUT_DIR/$DEB_FILENAME"
dpkg-deb --build --root-owner-group "$PKG_ROOT" "$OUTPUT_DEB"

echo "Paket başarıyla oluşturuldu: $OUTPUT_DEB"
