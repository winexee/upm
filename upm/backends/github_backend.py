"""GitHub Releases depo adaptörü — URL ayrıştırma, sürüm kontrolü ve varlık seçimi."""

from __future__ import annotations

import json
import platform
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Optional, Sequence
from urllib.parse import urlparse

from upm import __version__
from upm.utils.privilege import has_command

SUPPORTED_RELEASE_EXTENSIONS: tuple[str, ...] = (".deb", ".appimage", ".rpm")

_OWNER_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_ALLOWED_GITHUB_HOSTS = frozenset({"github.com", "www.github.com"})

_ARCH_ALIASES: dict[str, tuple[str, ...]] = {
    "x86_64": ("amd64", "x86_64", "x86-64", "x64", "linux64"),
    "aarch64": ("arm64", "aarch64"),
    "armv7l": ("armhf", "armv7", "arm"),
    "i386": ("i386", "i686", "x86", "32bit"),
}


@dataclass(frozen=True)
class GitHubAsset:
    """Bir GitHub Release içindeki indirilebilir paket varlığı."""

    name: str
    download_url: str
    size_bytes: int = 0
    extension: str = ""


@dataclass
class GitHubReleaseResult:
    """GitHub Releases API sorgusunun sonucu."""

    owner_repo: str
    success: bool
    message: str
    tag_name: str = ""
    release_name: str = ""
    html_url: str = ""
    assets: list[GitHubAsset] = field(default_factory=list)


def parse_github_repo_url(raw_input: str) -> Optional[str]:
    """GitHub depo URL'sini güvenli biçimde `owner/repo` biçimine ayrıştırır.

    Örnekler:
      'https://github.com/winexee/upm'       -> 'winexee/upm'
      'https://github.com/winexee/upm/'      -> 'winexee/upm'
      'https://github.com/winexee/upm.git'   -> 'winexee/upm'
      'https://gitlab.com/user/repo'         -> None
    """
    if not raw_input or not isinstance(raw_input, str):
        return None

    text = raw_input.strip()
    if not text or any(ch.isspace() for ch in text):
        return None

    # Şemasız 'github.com/owner/repo' girişine de izin ver, ama başka alan adlarını reddet
    if text.lower().startswith(("github.com/", "www.github.com/")):
        text = "https://" + text

    parsed = urlparse(text)
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if (parsed.hostname or "").lower() not in _ALLOWED_GITHUB_HOSTS:
        return None

    segments = [seg for seg in parsed.path.split("/") if seg]
    if len(segments) < 2:
        return None

    owner = segments[0]
    repo = segments[1]
    if repo.lower().endswith(".git"):
        repo = repo[:-4]

    if not owner or not repo or owner in (".", "..") or repo in (".", ".."):
        return None
    if not _OWNER_REPO_RE.match(owner) or not _OWNER_REPO_RE.match(repo):
        return None

    return f"{owner}/{repo}"


def format_github_repo_url(owner_repo: str) -> str:
    """`owner/repo` değerinden standart GitHub URL'si üretir."""
    return f"https://github.com/{owner_repo}"


def _version_sort_key(version_str: str) -> tuple[tuple[int, ...], int, str]:
    """Sürüm dizgesini karşılaştırılabilir bir anahtara dönüştürür.

    Ön-sürüm (beta, rc, alpha) aynı ana numaralı kararlı sürümden küçük kabul edilir.
    """
    cleaned = version_str.strip()
    cleaned = re.sub(r"^[vV](?=\d)", "", cleaned)

    # Ana sürüm ve ön-sürüm eki ayrımı (ör. 1.2.0-rc1 -> core='1.2.0', pre='rc1')
    core, sep, pre = cleaned.partition("-")
    numbers = tuple(int(n) for n in re.findall(r"\d+", core))
    is_stable = 1 if not sep or not pre else 0
    return (numbers, is_stable, pre.lower())


def compare_versions(installed: str, latest: str) -> int:
    """İki sürümü karşılaştırır.

    Returns:
      -1 -> latest > installed (güncelleme mevcut)
       0 -> eşit
       1 -> installed > latest
    """
    k_inst = _version_sort_key(installed)
    k_lat = _version_sort_key(latest)

    # Sayısal segmentleri karşılaştırmak için uzunlukları sıfırla eşitle
    max_len = max(len(k_inst[0]), len(k_lat[0]))
    nums_inst = k_inst[0] + (0,) * (max_len - len(k_inst[0]))
    nums_lat = k_lat[0] + (0,) * (max_len - len(k_lat[0]))

    full_inst = (nums_inst, k_inst[1], k_inst[2])
    full_lat = (nums_lat, k_lat[1], k_lat[2])

    if full_inst < full_lat:
        return -1
    if full_inst > full_lat:
        return 1
    return 0


def is_update_available(installed: str, latest: str) -> bool:
    """En son sürüm kurulu sürümden yeni ise True döndürür."""
    if not latest or not latest.strip():
        return False
    if not installed or not installed.strip() or installed.strip().lower() == "bilinmiyor":
        return True
    return compare_versions(installed, latest) < 0


def _detect_preferred_extensions() -> tuple[str, ...]:
    """Mevcut Linux sistemine göre öncelikli paket uzantılarını belirler."""
    if has_command("dpkg-deb") or has_command("apt-get"):
        return (".deb", ".appimage", ".rpm")
    if has_command("dnf") or has_command("rpm"):
        return (".rpm", ".appimage", ".deb")
    return (".appimage", ".deb", ".rpm")


def _asset_matches_arch(asset_name_low: str, target_arch: str) -> int:
    """Varlık adının hedef mimariyle uyum puanını döndürür.

    Returns:
       2 -> hedef mimariyle açıkça eşleşiyor
       1 -> mimari belirtilmemiş (evrensel / all / noarch)
      -1 -> başka bir mimariye veya işletim sistemine ait
    """
    # Açıkça Linux dışı dosyaları ele
    if any(tok in asset_name_low for tok in ("windows", "win32", "win64", "macos", "darwin", ".exe", ".dmg")):
        return -1

    target_aliases = _ARCH_ALIASES.get(target_arch, (target_arch,))
    if any(alias in asset_name_low for alias in target_aliases):
        return 2

    # Başka bir mimariye ait mi?
    for other_arch, aliases in _ARCH_ALIASES.items():
        if other_arch == target_arch:
            continue
        if any(alias in asset_name_low for alias in aliases):
            return -1

    return 1


def select_best_asset(
    assets: Sequence[GitHubAsset],
    *,
    arch: Optional[str] = None,
    preferred_exts: Optional[Sequence[str]] = None,
) -> Optional[GitHubAsset]:
    """Sistem ve mimariye en uygun indirilebilir paket varlığını seçer."""
    if not assets:
        return None

    target_arch = (arch or platform.machine() or "x86_64").lower()
    if target_arch == "amd64":
        target_arch = "x86_64"
    elif target_arch == "arm64":
        target_arch = "aarch64"

    ext_order = tuple(e.lower() for e in (preferred_exts or _detect_preferred_extensions()))

    best: Optional[tuple[int, int, GitHubAsset]] = None
    for asset in assets:
        name_low = asset.name.lower()
        ext = asset.extension.lower() if asset.extension else ""
        if not ext:
            for candidate_ext in SUPPORTED_RELEASE_EXTENSIONS:
                if name_low.endswith(candidate_ext):
                    ext = candidate_ext
                    break
        if ext not in SUPPORTED_RELEASE_EXTENSIONS:
            continue

        arch_score = _asset_matches_arch(name_low, target_arch)
        if arch_score < 0:
            continue

        try:
            ext_rank = len(ext_order) - ext_order.index(ext)
        except ValueError:
            ext_rank = 0

        candidate_key = (ext_rank, arch_score)
        if best is None or candidate_key > (best[0], best[1]):
            best = (ext_rank, arch_score, asset)

    return best[2] if best is not None else None


def fetch_latest_release(
    repo_or_url: str,
    *,
    timeout: int = 10,
) -> GitHubReleaseResult:
    """GitHub API üzerinden deponun en son sürümünü ve uygun paket varlıklarını çeker."""
    owner_repo = parse_github_repo_url(repo_or_url)
    if owner_repo is None:
        # Zaten 'owner/repo' biçimindeyse kabul et
        candidate = repo_or_url.strip().strip("/")
        parts = candidate.split("/")
        if (
            len(parts) == 2
            and _OWNER_REPO_RE.match(parts[0])
            and _OWNER_REPO_RE.match(parts[1])
        ):
            owner_repo = candidate
        else:
            return GitHubReleaseResult(
                owner_repo=repo_or_url,
                success=False,
                message="Geçersiz GitHub depo bağlantısı.",
            )

    api_url = f"https://api.github.com/repos/{owner_repo}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"Universal-Package-Manager/{__version__}",
        },
        method="GET",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw_body)
    except urllib.error.HTTPError as exc:
        try:
            code = exc.code
            remaining = exc.headers.get("X-RateLimit-Remaining", "") if exc.headers else ""
        finally:
            exc.close()
        if code == 404:
            return GitHubReleaseResult(
                owner_repo=owner_repo,
                success=False,
                message="Depo bulunamadı veya yayınlanmış bir sürüm yok (404).",
            )
        if code == 403:
            if remaining == "0":
                return GitHubReleaseResult(
                    owner_repo=owner_repo,
                    success=False,
                    message="GitHub API hız sınırına (rate limit) ulaşıldı. Daha sonra tekrar deneyin.",
                )
            return GitHubReleaseResult(
                owner_repo=owner_repo,
                success=False,
                message="Depoya erişim reddedildi veya depo gizli (403).",
            )
        return GitHubReleaseResult(
            owner_repo=owner_repo,
            success=False,
            message=f"GitHub API hatası (HTTP {code}).",
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return GitHubReleaseResult(
            owner_repo=owner_repo,
            success=False,
            message="Ağ hatası: GitHub sunucusuna ulaşılamadı.",
        )
    except ValueError:
        return GitHubReleaseResult(
            owner_repo=owner_repo,
            success=False,
            message="GitHub API yanıtı ayrıştırılamadı.",
        )

    tag_name = str(data.get("tag_name") or "").strip()
    release_name = str(data.get("name") or tag_name).strip()
    html_url = str(data.get("html_url") or format_github_repo_url(owner_repo))

    assets: list[GitHubAsset] = []
    for raw_asset in data.get("assets") or []:
        if not isinstance(raw_asset, dict):
            continue
        name = str(raw_asset.get("name") or "")
        url = str(raw_asset.get("browser_download_url") or "")
        if not name or not url:
            continue
        name_low = name.lower()
        matched_ext = ""
        for ext in SUPPORTED_RELEASE_EXTENSIONS:
            if name_low.endswith(ext):
                matched_ext = ext
                break
        if not matched_ext:
            continue
        assets.append(
            GitHubAsset(
                name=name,
                download_url=url,
                size_bytes=int(raw_asset.get("size") or 0),
                extension=matched_ext,
            )
        )

    return GitHubReleaseResult(
        owner_repo=owner_repo,
        success=True,
        message=f"Son sürüm: {tag_name or 'Bilinmiyor'} ({len(assets)} uyumlu dosya)",
        tag_name=tag_name,
        release_name=release_name,
        html_url=html_url,
        assets=assets,
    )
