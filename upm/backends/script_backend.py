"""Kurulum betiği (.sh / .run) adaptörü — güvenli inceleme, önizleme ve onaylı yürütme."""

from __future__ import annotations

import stat
from pathlib import Path
from typing import Optional

from upm.backends.base import BaseBackend
from upm.models import OperationResult, PackageMetadata, PackageType
from upm.utils.formatters import sanitize_app_name
from upm.utils.privilege import LogCallback, run_command_streaming

_MAX_PREVIEW_BYTES = 32 * 1024  # 32 KB metin önizleme sınırı


def read_script_preview(file_path: Path) -> tuple[str, bool]:
    """Betik dosyasının güvenli önizlemesini okur.

    Returns:
        (preview_text, is_binary)
    """
    try:
        raw = file_path.read_bytes()[:_MAX_PREVIEW_BYTES]
    except OSError as exc:
        return f"Dosya okunamadı: {exc}", False

    # İkili (binary) .run kurucusu kontrolü (ör. ELF veya yoğun null bayt)
    if raw.startswith(b"\x7fELF") or b"\x00" in raw[:1024]:
        return (
            "[İkili / kendi açılan kurulum dosyası algılandı — metin önizlemesi gösterilemiyor.]\n"
            f"Dosya: {file_path.name}",
            True,
        )

    text = raw.decode("utf-8", errors="replace")
    if file_path.stat().st_size > _MAX_PREVIEW_BYTES:
        text += "\n\n... [Önizleme 32 KB ile sınırlandırıldı]"
    return text, False


class ScriptBackend(BaseBackend):
    """.sh ve .run kurulum betikleri için güvenli adaptör."""

    package_type = PackageType.SCRIPT
    supported_extensions = (".sh", ".run")

    def is_available(self) -> bool:
        return True

    def inspect_file(self, file_path: Path) -> PackageMetadata:
        resolved = file_path.resolve()
        ext = resolved.suffix.lower()
        size_bytes = resolved.stat().st_size if resolved.exists() else None
        preview, is_binary = read_script_preview(resolved) if resolved.exists() else ("", False)

        kind_desc = (
            "Kendi açılan ikili kurulum dosyası"
            if is_binary
            else "Kabuk kurulum betiği"
        )
        warning = (
            "Güvenlik Uyarısı: Bu dosya doğrudan çalıştırılacak bir kurulum betiğidir. "
            "Devam etmeden önce içeriği incelemeniz ve yalnızca güvendiğiniz kaynaklardan "
            "indirdiğiniz dosyaları çalıştırmanız önerilir."
        )

        return PackageMetadata(
            file_path=resolved,
            package_type=PackageType.SCRIPT,
            name=sanitize_app_name(resolved.name),
            version="Betik",
            size_bytes=size_bytes,
            developer="Bilinmiyor",
            install_location="Betik tarafından belirlenir (genellikle /opt veya ~/.local)",
            description=kind_desc,
            package_id=resolved.name,
            is_script=True,
            script_preview=preview,
            warning_message=warning,
            can_install=resolved.exists(),
            extension_badge=ext or ".sh",
        )

    def install_file(
        self,
        file_path: Path,
        on_output: Optional[LogCallback] = None,
    ) -> OperationResult:
        resolved = file_path.resolve()
        name = sanitize_app_name(resolved.name)
        if not resolved.exists():
            return OperationResult(
                target_name=name,
                success=False,
                message="Betik dosyası bulunamadı.",
            )

        # Çalıştırma iznini güvenli biçimde ekle (kullanıcı düzeyi)
        try:
            current_mode = resolved.stat().st_mode
            if not (current_mode & stat.S_IXUSR):
                resolved.chmod(current_mode | stat.S_IXUSR)
                if on_output:
                    on_output(f"Çalıştırma izni eklendi (u+x): {resolved.name}")
        except OSError as exc:
            msg = f"Çalıştırma izni verilemedi: {exc}"
            if on_output:
                on_output(msg)
            return OperationResult(target_name=name, success=False, message=msg, logs=msg)

        _, is_binary = read_script_preview(resolved)
        if resolved.suffix.lower() == ".sh" and not is_binary:
            cmd = ["bash", str(resolved)]
        else:
            cmd = [str(resolved)]

        if on_output:
            on_output(f"Kurulum betiği çalıştırılıyor: {resolved.name}")

        rc, logs = run_command_streaming(
            cmd,
            privileged=False,
            on_output=on_output,
        )
        return OperationResult(
            target_name=name,
            success=(rc == 0),
            message=(
                f"{name} betiği başarıyla tamamlandı."
                if rc == 0
                else f"{name} betiği hata ile sonlandı (çıkış kodu: {rc})."
            ),
            logs=logs,
        )
