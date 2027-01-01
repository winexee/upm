"""UPM Türkçe (tr) ve İngilizce (en) arayüz çeviri sözlüğü."""

from __future__ import annotations

TRANSLATIONS: dict[str, dict[str, str]] = {
    "tr": {
        "custom_repo_group_title": "Manuel Depo Ekle",
        "custom_repo_group_desc": "GitHub Releases, APT/PPA veya Flatpak (.flatpakrepo) kaynaklarını ekleyin ve yönetin.",
        "custom_repo_type_label": "Depo Türü",
        "custom_repo_type_github": "GitHub Releases",
        "custom_repo_type_apt_ppa": "APT / PPA",
        "custom_repo_type_flatpak": "Flatpak (.flatpakrepo)",
        "custom_repo_name_label": "Depo Adı (İsteğe Bağlı)",
        "custom_repo_address_label": "Depo Bağlantısı / Adresi",
        "custom_repo_add_btn": "Ekle",
        "custom_repo_empty": "Henüz özel depo eklenmedi.",
        "custom_repo_delete_tooltip": "Özel depoyu kaldır",
        "custom_repo_toggle_tooltip": "Depoyu etkinleştir veya devre dışı bırak",
        "custom_repo_hint_github": "https://github.com/kullanici/repo",
        "custom_repo_hint_apt_ppa": "ppa:kullanici/depo veya deb https://... jammy main",
        "custom_repo_hint_flatpak": "https://dl.flathub.org/repo/flathub.flatpakrepo",
        "custom_repo_err_empty": "Lütfen bir depo bağlantısı veya adresi girin.",
        "custom_repo_err_invalid_github": "Geçersiz GitHub depo bağlantısı (ör. https://github.com/kullanici/repo).",
        "custom_repo_err_invalid_apt": "Geçersiz APT/PPA adresi. 'ppa:kullanici/depo' veya 'deb https://... suite component' biçimini kullanın.",
        "custom_repo_err_invalid_flatpak": "Geçersiz Flatpak depo adresi. '.flatpakrepo' ile biten geçerli bir HTTP/HTTPS bağlantısı girin.",
        "custom_repo_err_duplicate": "Bu özel depo zaten ekli: {name}",
        "custom_repo_err_pkexec_cancelled": "Yönetici yetkilendirmesi (pkexec) iptal edildi.",
        "custom_repo_err_missing_tool": "Gerekli sistem aracı bulunamadı: {tool}",
        "custom_repo_err_unsafe_path": "Güvenlik nedeniyle geçersiz kaynak dosya yolu engellendi.",
        "custom_repo_err_failed": "Depo işlemi başarısız oldu: {detail}",
        "custom_repo_added": "Özel depo eklendi: {name}",
        "custom_repo_removed": "Özel depo kaldırıldı: {name}",
        "custom_repo_adding": "Depo ekleniyor, lütfen bekleyin...",
        "custom_repo_removing": "Depo kaldırılıyor...",
    },
    "en": {
        "custom_repo_group_title": "Add Custom Repository",
        "custom_repo_group_desc": "Add and manage GitHub Releases, APT/PPA, or Flatpak (.flatpakrepo) sources.",
        "custom_repo_type_label": "Repository Type",
        "custom_repo_type_github": "GitHub Releases",
        "custom_repo_type_apt_ppa": "APT / PPA",
        "custom_repo_type_flatpak": "Flatpak (.flatpakrepo)",
        "custom_repo_name_label": "Repository Name (Optional)",
        "custom_repo_address_label": "Repository URL / Address",
        "custom_repo_add_btn": "Add",
        "custom_repo_empty": "No custom repositories added yet.",
        "custom_repo_delete_tooltip": "Remove custom repository",
        "custom_repo_toggle_tooltip": "Enable or disable repository",
        "custom_repo_hint_github": "https://github.com/user/repo",
        "custom_repo_hint_apt_ppa": "ppa:user/repo or deb https://... jammy main",
        "custom_repo_hint_flatpak": "https://dl.flathub.org/repo/flathub.flatpakrepo",
        "custom_repo_err_empty": "Please enter a repository URL or address.",
        "custom_repo_err_invalid_github": "Invalid GitHub repository URL (e.g. https://github.com/user/repo).",
        "custom_repo_err_invalid_apt": "Invalid APT/PPA entry. Use 'ppa:user/repo' or 'deb https://... suite component'.",
        "custom_repo_err_invalid_flatpak": "Invalid Flatpak repository URL. Enter a valid HTTP/HTTPS link ending with '.flatpakrepo'.",
        "custom_repo_err_duplicate": "This custom repository is already added: {name}",
        "custom_repo_err_pkexec_cancelled": "Administrator authentication (pkexec) was cancelled.",
        "custom_repo_err_missing_tool": "Required system tool not found: {tool}",
        "custom_repo_err_unsafe_path": "Unsafe source file path blocked for security.",
        "custom_repo_err_failed": "Repository operation failed: {detail}",
        "custom_repo_added": "Custom repository added: {name}",
        "custom_repo_removed": "Custom repository removed: {name}",
        "custom_repo_adding": "Adding repository, please wait...",
        "custom_repo_removing": "Removing repository...",
    },
}


def t(key: str, lang: str = "tr", **kwargs: object) -> str:
    """Belirtilen dil için çeviri metnini döndürür; yoksa Türkçe yedeğe düşer."""
    table = TRANSLATIONS.get(lang, TRANSLATIONS["tr"])
    template = table.get(key) or TRANSLATIONS["tr"].get(key) or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except (KeyError, ValueError):
            return template
    return template
