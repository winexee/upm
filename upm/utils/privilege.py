"""Ayrıcalık (pkexec) ve güvenli alt süreç yürütme yardımcıları.

GUI asla root olarak çalışmaz; yönetici yetkisi gereken işlemler yalnızca
`pkexec` aracılığıyla ve `shell=False` kullanılarak alt süreçte çalıştırılır.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Callable, Optional, Sequence


LogCallback = Callable[[str], None]


def is_running_as_root() -> bool:
    """Sürecin root olarak çalışıp çalışmadığını döndürür."""
    return os.geteuid() == 0


def has_command(command: str) -> bool:
    """Belirtilen sistem komutunun PATH üzerinde mevcut olup olmadığını kontrol eder."""
    return shutil.which(command) is not None


def pkexec_available() -> bool:
    """pkexec aracının sistemde kurulu olup olmadığını kontrol eder."""
    return has_command("pkexec")


def build_privileged_command(cmd: Sequence[str]) -> list[str]:
    """Verilen komutu `pkexec` ile sarar.

    Komut boşsa ValueError fırlatır. Asla shell metni birleştirmesi yapmaz.
    """
    cmd_list = [str(part) for part in cmd]
    if not cmd_list:
        raise ValueError("Çalıştırılacak komut boş olamaz.")
    if is_running_as_root():
        return cmd_list
    pkexec_path = shutil.which("pkexec")
    if not pkexec_path:
        raise FileNotFoundError(
            "Yönetici yetkisi için 'pkexec' bulunamadı. Lütfen polkit paketini kurun."
        )
    return [pkexec_path, *cmd_list]


def run_command_capture(
    cmd: Sequence[str],
    *,
    privileged: bool = False,
    timeout: Optional[int] = 60,
    env: Optional[dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    """Bir komutu `shell=False` ile güvenli biçimde çalıştırıp çıktısını yakalar."""
    final_cmd = build_privileged_command(cmd) if privileged else [str(c) for c in cmd]
    run_env = os.environ.copy()
    if env:
        run_env.update(env)
    return subprocess.run(
        final_cmd,
        shell=False,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=run_env,
        check=False,
    )


def run_command_streaming(
    cmd: Sequence[str],
    *,
    privileged: bool = False,
    on_output: Optional[LogCallback] = None,
    env: Optional[dict[str, str]] = None,
) -> tuple[int, str]:
    """Bir komutu `shell=False` ile çalıştırır ve çıktıyı satır satır aktarır.

    Returns:
        (return_code, full_output)
    """
    try:
        final_cmd = (
            build_privileged_command(cmd) if privileged else [str(c) for c in cmd]
        )
    except (FileNotFoundError, ValueError) as exc:
        msg = str(exc)
        if on_output:
            on_output(msg)
        return 127, msg

    run_env = os.environ.copy()
    run_env.setdefault("DEBIAN_FRONTEND", "noninteractive")
    if env:
        run_env.update(env)

    lines: list[str] = []
    try:
        proc = subprocess.Popen(
            final_cmd,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=run_env,
        )
    except OSError as exc:
        msg = f"Komut başlatılamadı: {exc}"
        if on_output:
            on_output(msg)
        return 127, msg

    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            cleaned = line.rstrip("\r\n")
            lines.append(cleaned)
            if on_output:
                on_output(cleaned)
    finally:
        proc.stdout.close()

    return_code = proc.wait()
    if return_code in (126, 127) and privileged:
        note = "Yetkilendirme iptal edildi veya pkexec çalıştırılamadı."
        lines.append(note)
        if on_output:
            on_output(note)

    return return_code, "\n".join(lines)
