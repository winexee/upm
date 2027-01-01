"""Boyut, ad, sürüm biçimlendirme ve uygulama başlatma yardımcıları."""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from pathlib import Path
from typing import Optional


def format_size(size_bytes: Optional[int]) -> str:
    """Bayt cinsinden boyutu okunaklı Türkçe birime dönüştürür (B, KB, MB, GB)."""
    if size_bytes is None or size_bytes < 0:
        return "Bilinmiyor"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024.0
    if kb < 1024.0:
        return f"{kb:.1f} KB"
    mb = kb / 1024.0
    if mb < 1024.0:
        return f"{mb:.1f} MB"
    gb = mb / 1024.0
    return f"{gb:.2f} GB"


def format_version(version: Optional[str]) -> str:
    """Sürüm bilgisini sadeleştirir ve boşsa varsayılan döndürür."""
    if not version:
        return "Bilinmiyor"
    cleaned = version.strip()
    if not cleaned:
        return "Bilinmiyor"
    return cleaned


def format_developer(developer: Optional[str]) -> str:
    """Geliştirici / paketleyici bilgisini temizler."""
    if not developer or not developer.strip():
        return "Bilinmiyor"
    return developer.strip()


def sanitize_app_name(raw_name: str) -> str:
    """Paket veya dosya adından kullanıcı dostu bir uygulama adı üretir."""
    name = raw_name.strip()
    if not name:
        return "Bilinmeyen Uygulama"
    # Dosya uzantılarını temizle
    name = re.sub(
        r"\.(AppImage|appimage|deb|rpm|flatpakref|run|sh)$", "", name, flags=re.IGNORECASE
    )
    # Sürüm/mimari eklerini dosya adından sadeleştir (ör. Foo-1.2.3-x86_64 -> Foo)
    name = re.sub(
        r"[-_](x86_64|amd64|aarch64|arm64|i386|i686|linux|all)$",
        "",
        name,
        flags=re.IGNORECASE,
    )
    return name.strip(" -_") or raw_name


def calculate_path_size(path: Path) -> int:
    """Dosya veya dizinin toplam boyutunu bayt cinsinden güvenli biçimde hesaplar."""
    try:
        if path.is_symlink():
            return path.lstat().st_size
        if path.is_file():
            return path.stat().st_size
        if path.is_dir():
            total = 0
            for root, dirs, files in os.walk(path, followlinks=False):
                for fname in files:
                    fpath = Path(root) / fname
                    try:
                        total += fpath.lstat().st_size
                    except OSError:
                        continue
            return total
    except OSError:
        return 0
    return 0


def parse_desktop_exec(exec_line: str) -> list[str]:
    """Bir .desktop Exec= satırından alan kodlarını (%u, %F vb.) temizleyerek argüman listesi döndürür."""
    try:
        tokens = shlex.split(exec_line)
    except ValueError:
        tokens = exec_line.split()
    return [t for t in tokens if not re.fullmatch(r"%[a-zA-Z]", t)]


def launch_command_detached(cmd: list[str]) -> bool:
    """Bir uygulamayı GUI'yi bloklamadan bağımsız süreçte başlatır (shell=False)."""
    if not cmd:
        return False
    try:
        subprocess.Popen(
            cmd,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False
