"""Manuel / Özel Depo (GitHub Releases, APT/PPA, Flatpak .flatpakrepo) doğrulama ve yönetim adaptörü."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from upm.backends.github_backend import parse_github_repo_url
from upm.i18n import t
from upm.utils.privilege import has_command, run_command_capture

VALID_CUSTOM_REPO_TYPES = ("github", "ppa", "apt", "flatpak")

# Kabuk enjeksiyonu veya satır sonu kaçışı oluşturabilecek karakterleri yasakla
_FORBIDDEN_CHARS_RE = re.compile(r"[\r\n;&|`$<>\\]")
_PPA_RE = re.compile(r"^ppa:[A-Za-z0-9][A-Za-z0-9.+_-]*/[A-Za-z0-9][A-Za-z0-9.+_-]*$")
_APT_OPTION_BLOCK_RE = re.compile(r"^\[[A-Za-z0-9_=.,:/+\- ]+\]$")
_APT_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+_:/-]*$")
_FLATPAK_REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

_APT_SOURCES_DIR = Path("/etc/apt/sources.list.d")
_APT_FILE_PREFIX = "upm-custom-"


@dataclass
class CustomRepository:
    """Kullanıcının manuel olarak eklediği özel depo kaydı."""

    repo_type: str  # "github" | "ppa" | "apt" | "flatpak"
    name: str
    address: str
    enabled: bool = True
    source_file: Optional[str] = None

    @property
    def badge_label(self) -> str:
        labels = {
            "github": "GitHub",
            "ppa": "PPA",
            "apt": "APT",
            "flatpak": "Flatpak",
        }
        return labels.get(self.repo_type, self.repo_type.upper())

    @property
    def badge_css_class(self) -> str:
        classes = {
            "github": "badge-other",
            "ppa": "badge-deb",
            "apt": "badge-deb",
            "flatpak": "badge-flatpak",
        }
        return classes.get(self.repo_type, "badge-other")

    @property
    def dedup_key(self) -> tuple[str, str]:
        return (self.repo_type.lower(), self.address.strip().lower())

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "repo_type": self.repo_type,
            "name": self.name,
            "address": self.address,
            "enabled": bool(self.enabled),
        }
        if self.source_file:
            data["source_file"] = self.source_file
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Optional[CustomRepository]:
        repo_type = str(data.get("repo_type", "")).strip().lower()
        address = str(data.get("address", "")).strip()
        name = str(data.get("name", "")).strip()
        if repo_type not in VALID_CUSTOM_REPO_TYPES or not address:
            return None
        source_file_raw = data.get("source_file")
        source_file = str(source_file_raw).strip() if isinstance(source_file_raw, str) and source_file_raw.strip() else None
        return cls(
            repo_type=repo_type,
            name=name or address,
            address=address,
            enabled=bool(data.get("enabled", True)),
            source_file=source_file,
        )


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    return (slug[:48] or "repo").strip("-")


def validate_ppa(raw: str) -> Optional[str]:
    """`ppa:kullanici/depo` biçimini doğrular."""
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if _FORBIDDEN_CHARS_RE.search(text):
        return None
    if _PPA_RE.match(text):
        return text
    return None


def validate_apt_deb_line(raw: str) -> Optional[str]:
    """`deb [options] https://... suite component` satırını güvenli biçimde doğrular."""
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or _FORBIDDEN_CHARS_RE.search(text):
        return None
    if not text.startswith("deb "):
        return None

    rest = text[4:].strip()
    options_block = ""
    if rest.startswith("["):
        close_idx = rest.find("]")
        if close_idx == -1:
            return None
        options_block = rest[: close_idx + 1].strip()
        if not _APT_OPTION_BLOCK_RE.match(options_block):
            return None
        rest = rest[close_idx + 1 :].strip()

    tokens = rest.split()
    # En az: <url> <suite> [<component>...] (düz depo için suite '/' ile bitebilir)
    if len(tokens) < 2:
        return None

    url_token = tokens[0]
    parsed = urlparse(url_token)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None

    suite_and_components = tokens[1:]
    for tok in suite_and_components:
        if not _APT_TOKEN_RE.match(tok):
            return None

    parts = ["deb"]
    if options_block:
        parts.append(options_block)
    parts.append(url_token)
    parts.extend(suite_and_components)
    return " ".join(parts)


def validate_flatpakrepo_url(raw: str) -> Optional[str]:
    """`.flatpakrepo` ile biten geçerli HTTP/HTTPS bağlantısını doğrular."""
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or any(ch.isspace() for ch in text) or _FORBIDDEN_CHARS_RE.search(text):
        return None
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None
    if not parsed.path.lower().endswith(".flatpakrepo"):
        return None
    return text


def sanitize_flatpak_remote_name(raw_name: str, url: str) -> str:
    """Flatpak remote adını güvenli alfanümerik biçime dönüştürür."""
    candidate = raw_name.strip()
    if not candidate:
        parsed = urlparse(url)
        stem = Path(parsed.path).stem
        candidate = stem or (parsed.hostname or "custom-flatpak")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", candidate).strip(".-_")
    if not cleaned or not _FLATPAK_REMOTE_NAME_RE.match(cleaned):
        cleaned = "upm-flatpak-remote"
    return cleaned[:64]


def is_safe_apt_source_file(path_str: Optional[str]) -> bool:
    """Silinecek APT .list dosyasının yalnızca UPM tarafından oluşturulan bir dosya olduğunu doğrular."""
    if not path_str:
        return False
    norm = Path(os.path.abspath(path_str))
    return (
        norm.parent == _APT_SOURCES_DIR
        and norm.name.startswith(_APT_FILE_PREFIX)
        and norm.name.endswith(".list")
    )


def validate_custom_repo_input(
    kind: str,
    raw_address: str,
    raw_name: str = "",
    *,
    lang: str = "tr",
) -> tuple[Optional[CustomRepository], Optional[str]]:
    """Kullanıcı girdisini seçilen depo türüne göre doğrular ve `CustomRepository` döndürür.

    `kind`: `"github"` | `"apt_ppa"` | `"flatpak"`
    """
    address = raw_address.strip()
    display_name = raw_name.strip()

    if not address:
        return None, t("custom_repo_err_empty", lang)

    if kind == "github":
        owner_repo = parse_github_repo_url(address)
        if owner_repo is None:
            return None, t("custom_repo_err_invalid_github", lang)
        return (
            CustomRepository(
                repo_type="github",
                name=display_name or owner_repo,
                address=owner_repo,
                enabled=True,
            ),
            None,
        )

    if kind == "apt_ppa":
        ppa = validate_ppa(address)
        if ppa is not None:
            return (
                CustomRepository(
                    repo_type="ppa",
                    name=display_name or ppa,
                    address=ppa,
                    enabled=True,
                ),
                None,
            )
        deb_line = validate_apt_deb_line(address)
        if deb_line is not None:
            slug = _slugify(display_name or deb_line)
            source_file = str(_APT_SOURCES_DIR / f"{_APT_FILE_PREFIX}{slug}.list")
            return (
                CustomRepository(
                    repo_type="apt",
                    name=display_name or slug,
                    address=deb_line,
                    enabled=True,
                    source_file=source_file,
                ),
                None,
            )
        return None, t("custom_repo_err_invalid_apt", lang)

    if kind == "flatpak":
        url = validate_flatpakrepo_url(address)
        if url is None:
            return None, t("custom_repo_err_invalid_flatpak", lang)
        remote_name = sanitize_flatpak_remote_name(display_name, url)
        return (
            CustomRepository(
                repo_type="flatpak",
                name=remote_name,
                address=url,
                enabled=True,
            ),
            None,
        )

    return None, t("custom_repo_err_empty", lang)


def add_custom_repository(
    repo: CustomRepository,
    *,
    lang: str = "tr",
) -> tuple[bool, str]:
    """Özel depoyu sistemde (gerekirse `pkexec` ile, `shell=False`) etkinleştirir."""
    if repo.repo_type == "github":
        return True, t("custom_repo_added", lang, name=repo.name)

    if repo.repo_type == "ppa":
        if not has_command("add-apt-repository"):
            return False, t("custom_repo_err_missing_tool", lang, tool="add-apt-repository")
        try:
            proc = run_command_capture(
                ["add-apt-repository", "-y", repo.address],
                privileged=True,
                timeout=120,
            )
        except FileNotFoundError:
            return False, t("custom_repo_err_missing_tool", lang, tool="pkexec")
        except Exception as exc:
            return False, t("custom_repo_err_failed", lang, detail=str(exc))

        if proc.returncode in (126, 127):
            return False, t("custom_repo_err_pkexec_cancelled", lang)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"kod {proc.returncode}").strip()
            return False, t("custom_repo_err_failed", lang, detail=detail)
        return True, t("custom_repo_added", lang, name=repo.name)

    if repo.repo_type == "apt":
        if not is_safe_apt_source_file(repo.source_file):
            return False, t("custom_repo_err_unsafe_path", lang)
        assert repo.source_file is not None

        tmp_path: Optional[str] = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", prefix="upm-apt-", suffix=".list", delete=False
            ) as fh:
                fh.write(f"# Added by Universal Package Manager (UPM)\n{repo.address}\n")
                tmp_path = fh.name

            proc = run_command_capture(
                ["install", "-m", "0644", "--", tmp_path, repo.source_file],
                privileged=True,
                timeout=60,
            )
        except FileNotFoundError:
            return False, t("custom_repo_err_missing_tool", lang, tool="pkexec")
        except Exception as exc:
            return False, t("custom_repo_err_failed", lang, detail=str(exc))
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

        if proc.returncode in (126, 127):
            return False, t("custom_repo_err_pkexec_cancelled", lang)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"kod {proc.returncode}").strip()
            return False, t("custom_repo_err_failed", lang, detail=detail)
        return True, t("custom_repo_added", lang, name=repo.name)

    if repo.repo_type == "flatpak":
        if not has_command("flatpak"):
            return False, t("custom_repo_err_missing_tool", lang, tool="flatpak")
        try:
            proc = run_command_capture(
                ["flatpak", "remote-add", "--if-not-exists", "--user", repo.name, repo.address],
                privileged=False,
                timeout=60,
            )
        except Exception as exc:
            return False, t("custom_repo_err_failed", lang, detail=str(exc))

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"kod {proc.returncode}").strip()
            return False, t("custom_repo_err_failed", lang, detail=detail)
        return True, t("custom_repo_added", lang, name=repo.name)

    return False, t("custom_repo_err_failed", lang, detail=repo.repo_type)


def remove_custom_repository(
    repo: CustomRepository,
    *,
    lang: str = "tr",
) -> tuple[bool, str]:
    """Özel depoyu sistemden güvenli biçimde kaldırır (`shell=False`)."""
    if repo.repo_type == "github":
        return True, t("custom_repo_removed", lang, name=repo.name)

    if repo.repo_type == "ppa":
        if not has_command("add-apt-repository"):
            return False, t("custom_repo_err_missing_tool", lang, tool="add-apt-repository")
        try:
            proc = run_command_capture(
                ["add-apt-repository", "--remove", "-y", repo.address],
                privileged=True,
                timeout=120,
            )
        except FileNotFoundError:
            return False, t("custom_repo_err_missing_tool", lang, tool="pkexec")
        except Exception as exc:
            return False, t("custom_repo_err_failed", lang, detail=str(exc))

        if proc.returncode in (126, 127):
            return False, t("custom_repo_err_pkexec_cancelled", lang)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"kod {proc.returncode}").strip()
            return False, t("custom_repo_err_failed", lang, detail=detail)
        return True, t("custom_repo_removed", lang, name=repo.name)

    if repo.repo_type == "apt":
        if not is_safe_apt_source_file(repo.source_file):
            return False, t("custom_repo_err_unsafe_path", lang)
        assert repo.source_file is not None
        try:
            proc = run_command_capture(
                ["rm", "-f", "--", repo.source_file],
                privileged=True,
                timeout=30,
            )
        except FileNotFoundError:
            return False, t("custom_repo_err_missing_tool", lang, tool="pkexec")
        except Exception as exc:
            return False, t("custom_repo_err_failed", lang, detail=str(exc))

        if proc.returncode in (126, 127):
            return False, t("custom_repo_err_pkexec_cancelled", lang)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"kod {proc.returncode}").strip()
            return False, t("custom_repo_err_failed", lang, detail=detail)
        return True, t("custom_repo_removed", lang, name=repo.name)

    if repo.repo_type == "flatpak":
        if not has_command("flatpak"):
            return False, t("custom_repo_err_missing_tool", lang, tool="flatpak")
        try:
            proc = run_command_capture(
                ["flatpak", "remote-delete", "--force", "--user", repo.name],
                privileged=False,
                timeout=30,
            )
        except Exception as exc:
            return False, t("custom_repo_err_failed", lang, detail=str(exc))

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"kod {proc.returncode}").strip()
            return False, t("custom_repo_err_failed", lang, detail=detail)
        return True, t("custom_repo_removed", lang, name=repo.name)

    return False, t("custom_repo_err_failed", lang, detail=repo.repo_type)
