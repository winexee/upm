"""Universal Package Manager (UPM) giriş noktası.

Kullanım:
  python3 -m upm.main                 -> Mod 1: Yönetim ve Kaldırma Modu
  python3 -m upm.main /yol/dosya.deb  -> Mod 2: Kurulum Modu
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

from upm import __app_name__, __version__
from upm.utils.privilege import is_running_as_root


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    """Komut satırı argümanlarını ayrıştırır."""
    parser = argparse.ArgumentParser(
        prog="upm",
        description=f"{__app_name__} — Evrensel Linux Paket Yöneticisi",
    )
    parser.add_argument(
        "package_file",
        nargs="?",
        default=None,
        help="Kurulacak paket veya betik dosyası (.deb, .AppImage, .flatpakref, .rpm, .run, .sh)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{__app_name__} {__version__}",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Uygulamayı başlatır."""
    args = parse_args(argv)

    if is_running_as_root():
        print(
            "Uyarı: Universal Package Manager arayüzünün doğrudan root olarak "
            "çalıştırılması önerilmez. Normal kullanıcı olarak çalıştırın; "
            "gerekli işlemler otomatik olarak pkexec ile yetkilendirilir.",
            file=sys.stderr,
        )

    initial_file: Optional[Path] = None
    if args.package_file:
        candidate = Path(args.package_file).expanduser()
        if not candidate.exists():
            print(f"Hata: Dosya bulunamadı -> {candidate}", file=sys.stderr)
            return 1
        initial_file = candidate.resolve()

    from upm.app import UPMApplication

    app = UPMApplication(initial_file=initial_file)
    return int(app.run([]))


if __name__ == "__main__":
    raise SystemExit(main())
