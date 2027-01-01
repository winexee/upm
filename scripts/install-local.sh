#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

BIN_DIR="$HOME/.local/bin"
APP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"

# 1. Çalıştırıcı sarmalayıcı betiği kur (~/.local/bin/upm)
cat > "$BIN_DIR/upm" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$PROJECT_DIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m upm.main "\$@"
EOF
chmod +x "$BIN_DIR/upm"

# 2. Vektör simgeyi kur
cp "$PROJECT_DIR/data/io.github.upm.svg" "$ICON_DIR/io.github.upm.svg"

# 3. .desktop dosyasını tam yürütülebilir yolla kur
sed "s|^Exec=upm %f$|Exec=$BIN_DIR/upm %f|" \
    "$PROJECT_DIR/data/io.github.upm.desktop" > "$APP_DIR/io.github.upm.desktop"

# 4. Masaüstü ve simge önbelleklerini güncelle
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
fi

echo "Universal Package Manager (UPM) yerel olarak kuruldu!"
echo "  Komut  : $BIN_DIR/upm"
echo "  Kısayol: $APP_DIR/io.github.upm.desktop"
echo "  Simge  : $ICON_DIR/io.github.upm.svg"
echo ""
echo "İsteğe bağlı varsayılan dosya ilişkilendirmesi için:"
echo "  xdg-mime default io.github.upm.desktop application/vnd.debian.binary-package"
echo "  xdg-mime default io.github.upm.desktop application/vnd.flatpak.ref"
