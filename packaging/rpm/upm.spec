%global _version %{?_version}%{!?_version:1.2.0}

Name:           upm
Version:        %{_version}
Release:        1%{?dist}
Summary:        Universal Package Manager (UPM) — Evrensel Linux Paket Yöneticisi

License:        MIT
URL:            https://github.com/winexee/upm
Source0:        upm-%{version}.tar.gz
BuildArch:      noarch

Requires:       python3 >= 3.10
Requires:       python3-gobject
Requires:       gtk4
Requires:       libadwaita
Requires:       polkit

%description
Universal Package Manager (UPM) is a modern GTK4 + Libadwaita desktop
application for Linux that installs .deb, .AppImage, .flatpakref, .rpm,
.run, and .sh packages with one click and cleanly uninstalls applications
with leftover file scanning.

%prep
%autosetup -n upm-%{version}

%build
# Saf Python paketi — derleme adımı gerekmiyor

%install
install -d %{buildroot}/usr/bin
install -d %{buildroot}/usr/share/upm/data
install -d %{buildroot}/usr/share/applications
install -d %{buildroot}/usr/share/icons/hicolor/scalable/apps

cp -a upm %{buildroot}/usr/share/upm/
find %{buildroot}/usr/share/upm -type d -name "__pycache__" -exec rm -rf {} +
find %{buildroot}/usr/share/upm -type f -name "*.py[co]" -delete

install -m 0644 data/io.github.upm.svg %{buildroot}/usr/share/upm/data/io.github.upm.svg
install -m 0644 data/io.github.upm.svg %{buildroot}/usr/share/icons/hicolor/scalable/apps/io.github.upm.svg
sed 's|^Exec=upm %f$|Exec=/usr/bin/upm %f|' data/io.github.upm.desktop \
    > %{buildroot}/usr/share/applications/io.github.upm.desktop
chmod 0644 %{buildroot}/usr/share/applications/io.github.upm.desktop

cat > %{buildroot}/usr/bin/upm <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
export PYTHONPATH="/usr/share/upm${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m upm.main "$@"
EOF
chmod 0755 %{buildroot}/usr/bin/upm

%post
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi

%postun
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi

%files
/usr/bin/upm
/usr/share/upm/
/usr/share/applications/io.github.upm.desktop
/usr/share/icons/hicolor/scalable/apps/io.github.upm.svg

%changelog
* Fri Jan 01 2027 Mehmet Akif Şahin <winexee@users.noreply.github.com> - 1.2.0-1
- Add manual custom repository support (APT/PPA, Flatpak, GitHub) and Snap packaging

* Fri Jan 01 2027 Mehmet Akif Şahin <winexee@users.noreply.github.com> - 1.0.0-1
- Initial release of Universal Package Manager (UPM)
