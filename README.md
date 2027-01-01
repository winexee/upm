# Universal Package Manager (UPM)

**Universal Package Manager (UPM)**, Linux masaüstü ortamları için **Python 3 + GTK4 + Libadwaita** ile geliştirilmiş modern, güvenli ve evrensel bir paket kurucu ve uygulama yöneticisidir.

- **Depo:** https://github.com/winexee/upm
- **Geliştirici / Maintainer:** Mehmet Akif Şahin (`winexee`)

## Özellikler

### Mod 1 — Yönetim ve Kaldırma Modu (Normal Açılış)
- Sistemde kurulu tüm uygulamaları (`DEB/APT`, `Flatpak`, `AppImage`, varsa `Snap` ve `RPM`) tek bir birleşik listede gösterir.
- İsim/paket araması, yenileme, kaynak filtreleri (`Tümü`, `DEB`, `Flatpak`, `AppImage`, `Diğer`) ve çoklu seçim destekli animasyonlu (`Gtk.Revealer`) alt kaldırma şeridi.
- Kaldırma sonrası özet ekranı, açılır işlem günlüğü ve **Gelişmiş Tarama**:
  - `~/.config/`, `~/.local/share/`, `~/.cache/`, `~/.local/state/`, `~/.var/app/`, `~/.local/share/applications/`
  - `/etc/`, `/var/lib/`, `/opt/`, `/usr/local/share/` (yönetici izni gereken öğeler ayrı belirtilir)
  - Kritik sistem ve temel kullanıcı dizinleri asla silinebilir olarak işaretlenmez.

### Mod 2 — Kurulum Modu (Çift Tıklama / Dosya ile Açılış)
- `.deb`, `.AppImage`, `.flatpakref`, `.rpm`, `.run` ve `.sh` dosyalarıyla doğrudan açılır.
- Uygulama adı/sürümü, kaplayacağı boyut, geliştiricisi, kurulacağı konum ve paket türü rozetini net bilgi kartlarında sunar.
- `.run` ve `.sh` betikleri için güvenlik uyarısı, içerik önizleme ve kullanıcı onayı sağlar.
- Canlı çıktılı tek tıkla kurulum ve uygunsa kurulum sonrası **Uygulamayı Aç** seçeneği.

### Ayarlar, GitHub Releases ve Hakkında
- Üst çubuk hamburger menüsünden (`≡`) bağımsız **Ayarlar** ve **Hakkında** pencerelerine erişim.
- **Ayarlar:**
  - **Dil:** `Türkçe` / `English` tercihi.
  - **Görünüm:** `Sistem Varsayılanı`, `Açık`, `Koyu` tema seçimi (`Adw.StyleManager` ile anında uygulanır).
  - **Depolar:** `DEB / APT`, `Flatpak`, `Snap` kaynak anahtarları ve **GitHub Releases** depo listesi (`owner/repo` ekleme/silme, sürüm karşılaştırma ve mimariye uygun `.deb`/`.AppImage`/`.rpm` varlık seçimi).
  - Tüm tercihler `~/.config/upm/settings.json` dosyasında atomik olarak saklanır.

### Güvenlik Yaklaşımı
- GUI **asla `root` olarak çalışmaz**; yönetici yetkisi gereken işlemler yalnızca `pkexec` ile güvenli alt süreçte yürütülür.
- Tüm alt süreç çağrıları `shell=False` ile yapılır; dosya yolları asla kabuk metnine gömülmez.
- Tüm tarama, listeleme, kurulum ve kaldırma işlemleri arka plan thread'lerinde çalışır, arayüz donmaz.

## Kurulum

[GitHub Releases (Latest)](https://github.com/winexee/upm/releases/latest) sayfasından dağıtımınıza uygun paketi indirin:

### Ubuntu / Debian (`.deb`)
```bash
sudo apt install ./upm_1.0.0-1_all.deb
```

### Fedora / RHEL / openSUSE (`.rpm`)
```bash
sudo dnf install ./upm-1.0.0-1.noarch.rpm
```

### Arch Linux / Manjaro (`.pkg.tar.zst`)
```bash
sudo pacman -U ./upm-1.0.0-1-any.pkg.tar.zst
```

### Taşınabilir (`.AppImage`)
```bash
chmod +x UPM-1.0.0-x86_64.AppImage
./UPM-1.0.0-x86_64.AppImage
```

### Flatpak Bundle (`.flatpak`)
```bash
flatpak install --user ./upm-1.0.0.flatpak
flatpak run io.github.upm
```

### Kaynak Koddan Çalıştırma
Gerekli sistem paketleri (Ubuntu / Debian):
```bash
sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 policykit-1
```

Çalıştırma:
```bash
# Mod 1: Yönetim ve Kaldırma Modu
python3 -m upm.main

# Mod 2: Kurulum Modu
python3 -m upm.main /yol/ornek.deb
```

Yerel masaüstü entegrasyonu (`.desktop`, simge ve `~/.local/bin/upm`):
```bash
./scripts/install-local.sh
```

## Paket Derleme Betikleri

```bash
./scripts/build-deb.sh       # dist/upm_1.0.0-1_all.deb
./scripts/build-rpm.sh       # dist/upm-1.0.0-1.noarch.rpm
./scripts/build-arch.sh      # dist/upm-1.0.0-1-any.pkg.tar.zst (Arch / container)
./scripts/build-appimage.sh  # dist/UPM-1.0.0-x86_64.AppImage
./scripts/build-flatpak.sh   # dist/upm-1.0.0.flatpak
```

## Testler

```bash
python3 -m unittest discover -s tests -v
```
