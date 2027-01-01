"""Ayrı Ayarlar penceresi (sol menü + sağ içerik düzeni)."""

from __future__ import annotations

from pathlib import Path
import threading
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from upm import __app_name__
from upm.backends.custom_repo_backend import (
    CustomRepository,
    add_custom_repository,
    remove_custom_repository,
    validate_custom_repo_input,
)
from upm.backends.github_backend import format_github_repo_url
from upm.config import AppSettings, apply_theme, save_settings
from upm.i18n import t
from upm.utils.privilege import has_command

_SIDEBAR_ITEMS = (
    ("language", "Dil", "preferences-desktop-locale-symbolic"),
    ("appearance", "Görünüm", "preferences-desktop-appearance-symbolic"),
    ("repos", "Depolar", "software-update-available-symbolic"),
)

_LANGUAGE_OPTIONS = (
    ("tr", "Türkçe"),
    ("en", "English"),
)

_THEME_OPTIONS = (
    ("system", "Sistem Varsayılanı", "Masaüstü ortamının tema tercihini izler"),
    ("light", "Açık", "Her zaman açık renkli arayüz kullan"),
    ("dark", "Koyu", "Her zaman koyu renkli arayüz kullan"),
)


class SettingsWindow(Adw.Window):
    """Ana pencereden bağımsız, sol menü + sağ içerik yapısında Ayarlar penceresi."""

    def __init__(
        self,
        application: Adw.Application,
        settings: AppSettings,
        icon_path: Optional[Path] = None,
        on_repos_changed: Optional[Callable[[], None]] = None,
    ) -> None:
        super().__init__(application=application)
        self._settings = settings
        self._icon_path = icon_path
        self._on_repos_changed = on_repos_changed
        self._suppress_signals = False
        self._github_rows: list[Gtk.Widget] = []
        self._custom_repo_rows: list[Gtk.Widget] = []
        self._custom_repo_busy = False

        self.set_title("Ayarlar")
        self.set_default_size(700, 520)
        self.set_size_request(560, 420)

        self._build_ui()

    def _build_ui(self) -> None:
        self._toast_overlay = Adw.ToastOverlay()
        toolbar_view = Adw.ToolbarView()

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="Ayarlar", subtitle=""))
        toolbar_view.add_top_bar(header)

        # Master-detail gövde: sol menü + ayırıcı + sağ içerik paneli
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.set_vexpand(True)

        # Sol Menü
        sidebar_scroll = Gtk.ScrolledWindow()
        sidebar_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sidebar_scroll.set_size_request(210, -1)

        self._sidebar = Gtk.ListBox()
        self._sidebar.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._sidebar.add_css_class("navigation-sidebar")

        for page_id, label_text, icon_name in _SIDEBAR_ITEMS:
            row = Gtk.ListBoxRow()
            row.page_id = page_id  # type: ignore[attr-defined]

            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(10)
            hbox.set_margin_bottom(10)
            hbox.set_margin_start(10)
            hbox.set_margin_end(10)

            icon = Gtk.Image.new_from_icon_name(icon_name)
            hbox.append(icon)

            lbl = Gtk.Label(label=label_text)
            lbl.set_halign(Gtk.Align.START)
            hbox.append(lbl)

            row.set_child(hbox)
            self._sidebar.append(row)

        self._sidebar.connect("row-selected", self._on_sidebar_row_selected)
        sidebar_scroll.set_child(self._sidebar)
        body.append(sidebar_scroll)

        body.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

        # Sağ İçerik Paneli (Gtk.Stack)
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_hexpand(True)
        self._stack.set_vexpand(True)

        self._stack.add_named(self._build_welcome_page(), "welcome")
        self._stack.add_named(self._build_language_page(), "language")
        self._stack.add_named(self._build_appearance_page(), "appearance")
        self._stack.add_named(self._build_repos_page(), "repos")

        body.append(self._stack)
        toolbar_view.set_content(body)
        self._toast_overlay.set_child(toolbar_view)
        self.set_content(self._toast_overlay)

        # İlk açılışta sol menüde hiçbir şey seçili olmasın, sağda karşılama görünsün
        self._sidebar.unselect_all()
        self._stack.set_visible_child_name("welcome")

    # ------------------------------------------------------------------ #
    # Sağ Panel Sayfaları
    # ------------------------------------------------------------------ #
    def _build_welcome_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(24)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)

        if self._icon_path and self._icon_path.exists():
            icon_img = Gtk.Image.new_from_file(str(self._icon_path))
        else:
            icon_img = Gtk.Image.new_from_icon_name("system-software-install-symbolic")
        icon_img.set_pixel_size(96)
        box.append(icon_img)

        title = Gtk.Label(label=__app_name__)
        title.add_css_class("title-1")
        title.set_justify(Gtk.Justification.CENTER)
        box.append(title)

        return box

    def _wrap_preferences_page(self, content: Gtk.Widget) -> Gtk.Widget:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(520)
        clamp.set_margin_top(24)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(20)
        clamp.set_margin_end(20)
        clamp.set_child(content)
        scrolled.set_child(clamp)
        return scrolled

    def _build_language_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        group = Adw.PreferencesGroup()
        group.set_title("Dil")
        group.set_description("Uygulama arayüz dilini seçin. Tercihiniz otomatik olarak kaydedilir.")

        first_check: Optional[Gtk.CheckButton] = None
        for code, display_name in _LANGUAGE_OPTIONS:
            row = Adw.ActionRow()
            row.set_title(display_name)
            row.set_subtitle("Varsayılan dil" if code == "tr" else "English interface")

            check = Gtk.CheckButton()
            if first_check is None:
                first_check = check
            else:
                check.set_group(first_check)
            check.set_active(self._settings.language == code)
            check.connect("toggled", self._on_language_toggled, code)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            group.add(row)

        box.append(group)

        self._lang_note = Gtk.Label(
            label="Dil değişikliğinin tüm ekranlara yansıması için uygulamayı yeniden başlatabilirsiniz."
        )
        self._lang_note.add_css_class("dim-label")
        self._lang_note.add_css_class("caption")
        self._lang_note.set_wrap(True)
        self._lang_note.set_xalign(0)
        box.append(self._lang_note)

        return self._wrap_preferences_page(box)

    def _build_appearance_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        group = Adw.PreferencesGroup()
        group.set_title("Görünüm")
        group.set_description("Arayüz temasını seçin. Seçiminiz anında uygulanır ve kaydedilir.")

        first_check: Optional[Gtk.CheckButton] = None
        for theme_key, title, subtitle in _THEME_OPTIONS:
            row = Adw.ActionRow()
            row.set_title(title)
            row.set_subtitle(subtitle)

            check = Gtk.CheckButton()
            if first_check is None:
                first_check = check
            else:
                check.set_group(first_check)
            check.set_active(self._settings.theme == theme_key)
            check.connect("toggled", self._on_theme_toggled, theme_key)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            group.add(row)

        box.append(group)
        return self._wrap_preferences_page(box)

    def _build_repos_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        group = Adw.PreferencesGroup()
        group.set_title("Depolar")
        group.set_description(
            "Uygulama listesinde ve yönetim işlemlerinde etkin olacak paket kaynaklarını seçin."
        )

        repo_specs = (
            ("deb", "DEB / APT", "dpkg-query", "Debian ve Ubuntu sistem paketleri"),
            ("flatpak", "Flatpak", "flatpak", "Flathub ve yerel Flatpak uygulamaları"),
            ("snap", "Snap", "snap", "Snap Store uygulamaları"),
        )

        for key, title, binary_name, desc in repo_specs:
            installed = has_command(binary_name)
            row = Adw.SwitchRow()
            row.set_title(title)
            if installed:
                row.set_subtitle(desc)
                row.set_active(bool(self._settings.repos.get(key, True)))
                row.connect("notify::active", self._on_repo_switch_changed, key)
            else:
                row.set_subtitle("Kurulu değil")
                row.set_active(False)
                row.set_sensitive(False)
            group.add(row)

        box.append(group)

        # GitHub Releases depo grubu (yerel Libadwaita görünümü)
        self._github_group = Adw.PreferencesGroup()
        self._github_group.set_title("GitHub Releases")
        self._github_group.set_description(
            "Örnek: https://github.com/kullanici/repo"
        )

        self._github_entry = Adw.EntryRow()
        self._github_entry.set_title("GitHub Depo Bağlantısı")
        self._github_entry.set_tooltip_text("https://github.com/kullanici/repo")
        self._github_entry.connect("changed", self._on_github_entry_changed)
        self._github_entry.connect("entry-activated", self._on_add_github_repo)

        add_btn = Gtk.Button(label="Ekle")
        add_btn.add_css_class("suggested-action")
        add_btn.add_css_class("pill")
        add_btn.set_valign(Gtk.Align.CENTER)
        add_btn.connect("clicked", self._on_add_github_repo)
        self._github_entry.add_suffix(add_btn)

        self._github_group.add(self._github_entry)
        box.append(self._github_group)

        self._github_empty_label = Gtk.Label(label="Henüz GitHub deposu eklenmedi.")
        self._github_empty_label.add_css_class("dim-label")
        self._github_empty_label.add_css_class("caption")
        self._github_empty_label.set_halign(Gtk.Align.START)
        self._github_empty_label.set_margin_start(4)
        box.append(self._github_empty_label)

        self._rebuild_github_repo_rows()

        # Manuel / Özel Depo Ekle bölümü (GitHub Releases, APT/PPA, Flatpak .flatpakrepo)
        lang = self._settings.language
        self._custom_repo_group = Adw.PreferencesGroup()
        self._custom_repo_group.set_title(t("custom_repo_group_title", lang))
        self._custom_repo_group.set_description(t("custom_repo_group_desc", lang))

        self._custom_type_keys = ("github", "apt_ppa", "flatpak")
        type_model = Gtk.StringList.new(
            [
                t("custom_repo_type_github", lang),
                t("custom_repo_type_apt_ppa", lang),
                t("custom_repo_type_flatpak", lang),
            ]
        )
        self._custom_type_row = Adw.ComboRow()
        self._custom_type_row.set_title(t("custom_repo_type_label", lang))
        self._custom_type_row.set_model(type_model)
        self._custom_type_row.set_selected(0)
        self._custom_type_row.connect("notify::selected", self._on_custom_type_changed)
        self._custom_repo_group.add(self._custom_type_row)

        self._custom_name_entry = Adw.EntryRow()
        self._custom_name_entry.set_title(t("custom_repo_name_label", lang))
        self._custom_repo_group.add(self._custom_name_entry)

        self._custom_addr_entry = Adw.EntryRow()
        self._custom_addr_entry.set_title(t("custom_repo_address_label", lang))
        self._custom_addr_entry.set_tooltip_text(t("custom_repo_hint_github", lang))
        self._custom_addr_entry.connect("changed", self._on_custom_addr_changed)
        self._custom_addr_entry.connect("entry-activated", self._on_add_custom_repo)

        self._custom_spinner = Gtk.Spinner()
        self._custom_spinner.set_visible(False)
        self._custom_spinner.set_valign(Gtk.Align.CENTER)
        self._custom_addr_entry.add_suffix(self._custom_spinner)

        self._custom_add_btn = Gtk.Button(label=t("custom_repo_add_btn", lang))
        self._custom_add_btn.add_css_class("suggested-action")
        self._custom_add_btn.add_css_class("pill")
        self._custom_add_btn.set_valign(Gtk.Align.CENTER)
        self._custom_add_btn.connect("clicked", self._on_add_custom_repo)
        self._custom_addr_entry.add_suffix(self._custom_add_btn)

        self._custom_repo_group.add(self._custom_addr_entry)
        box.append(self._custom_repo_group)

        self._custom_empty_label = Gtk.Label(label=t("custom_repo_empty", lang))
        self._custom_empty_label.add_css_class("dim-label")
        self._custom_empty_label.add_css_class("caption")
        self._custom_empty_label.set_halign(Gtk.Align.START)
        self._custom_empty_label.set_margin_start(4)
        box.append(self._custom_empty_label)

        self._rebuild_custom_repo_rows()
        return self._wrap_preferences_page(box)

    def _get_selected_custom_kind(self) -> str:
        idx = int(self._custom_type_row.get_selected())
        if 0 <= idx < len(self._custom_type_keys):
            return self._custom_type_keys[idx]
        return "github"

    def _on_custom_type_changed(self, _row: Adw.ComboRow, _param: object) -> None:
        lang = self._settings.language
        kind = self._get_selected_custom_kind()
        hint_keys = {
            "github": "custom_repo_hint_github",
            "apt_ppa": "custom_repo_hint_apt_ppa",
            "flatpak": "custom_repo_hint_flatpak",
        }
        self._custom_addr_entry.set_tooltip_text(t(hint_keys[kind], lang))
        self._custom_addr_entry.remove_css_class("error")

    def _on_custom_addr_changed(self, _entry: Adw.EntryRow) -> None:
        self._custom_addr_entry.remove_css_class("error")

    def _set_custom_repo_busy(self, busy: bool) -> None:
        self._custom_repo_busy = busy
        self._custom_add_btn.set_sensitive(not busy)
        self._custom_type_row.set_sensitive(not busy)
        self._custom_name_entry.set_sensitive(not busy)
        self._custom_addr_entry.set_sensitive(not busy)
        self._custom_spinner.set_visible(busy)
        if busy:
            self._custom_spinner.start()
        else:
            self._custom_spinner.stop()

    def _rebuild_custom_repo_rows(self) -> None:
        for row in self._custom_repo_rows:
            self._custom_repo_group.remove(row)
        self._custom_repo_rows.clear()

        lang = self._settings.language
        repos = self._settings.custom_repos
        self._custom_empty_label.set_visible(len(repos) == 0)

        for repo in repos:
            row = Adw.ActionRow()
            row.set_title(GLib.markup_escape_text(repo.name))
            row.set_subtitle(GLib.markup_escape_text(repo.address))

            badge = Gtk.Label(label=repo.badge_label)
            badge.add_css_class("badge")
            badge.add_css_class(repo.badge_css_class)
            badge.set_valign(Gtk.Align.CENTER)
            row.add_suffix(badge)

            toggle = Gtk.Switch()
            toggle.set_active(bool(repo.enabled))
            toggle.set_valign(Gtk.Align.CENTER)
            toggle.set_tooltip_text(t("custom_repo_toggle_tooltip", lang))
            toggle.connect("state-set", self._on_toggle_custom_repo, repo)
            row.add_suffix(toggle)

            del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            del_btn.add_css_class("flat")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.set_tooltip_text(t("custom_repo_delete_tooltip", lang))
            del_btn.connect("clicked", self._on_remove_custom_repo, repo)
            row.add_suffix(del_btn)

            self._custom_repo_group.add(row)
            self._custom_repo_rows.append(row)

    def _on_add_custom_repo(self, _widget: object) -> None:
        if self._custom_repo_busy:
            return
        lang = self._settings.language
        kind = self._get_selected_custom_kind()
        raw_addr = self._custom_addr_entry.get_text()
        raw_name = self._custom_name_entry.get_text()

        repo, err = validate_custom_repo_input(kind, raw_addr, raw_name, lang=lang)
        if err is not None or repo is None:
            self._custom_addr_entry.add_css_class("error")
            self._show_toast(err or t("custom_repo_err_empty", lang))
            return

        if self._settings.has_custom_repo(repo):
            self._custom_addr_entry.add_css_class("error")
            self._show_toast(t("custom_repo_err_duplicate", lang, name=repo.name))
            return

        self._set_custom_repo_busy(True)
        if repo.repo_type != "github":
            self._show_toast(t("custom_repo_adding", lang))

        def worker() -> None:
            ok, message = add_custom_repository(repo, lang=lang)
            GLib.idle_add(self._on_add_custom_repo_finished, repo, ok, message)

        threading.Thread(target=worker, daemon=True).start()

    def _on_add_custom_repo_finished(
        self, repo: CustomRepository, ok: bool, message: str
    ) -> bool:
        self._set_custom_repo_busy(False)
        if not ok:
            self._custom_addr_entry.add_css_class("error")
            self._show_toast(message)
            return False

        self._settings.add_custom_repo_entry(repo)
        save_settings(self._settings)
        self._custom_addr_entry.remove_css_class("error")
        self._custom_addr_entry.set_text("")
        self._custom_name_entry.set_text("")
        self._rebuild_custom_repo_rows()
        self._show_toast(message)
        return False

    def _on_toggle_custom_repo(
        self, _switch: Gtk.Switch, state: bool, repo: CustomRepository
    ) -> bool:
        self._settings.set_custom_repo_enabled(repo, state)
        save_settings(self._settings)
        return False

    def _on_remove_custom_repo(
        self, _btn: Gtk.Button, repo: CustomRepository
    ) -> None:
        if self._custom_repo_busy:
            return
        lang = self._settings.language
        self._set_custom_repo_busy(True)
        if repo.repo_type != "github":
            self._show_toast(t("custom_repo_removing", lang))

        def worker() -> None:
            ok, message = remove_custom_repository(repo, lang=lang)
            GLib.idle_add(self._on_remove_custom_repo_finished, repo, ok, message)

        threading.Thread(target=worker, daemon=True).start()

    def _on_remove_custom_repo_finished(
        self, repo: CustomRepository, ok: bool, message: str
    ) -> bool:
        self._set_custom_repo_busy(False)
        if not ok:
            self._show_toast(message)
            return False

        self._settings.remove_custom_repo_entry(repo)
        save_settings(self._settings)
        self._rebuild_custom_repo_rows()
        self._show_toast(message)
        return False

    def _rebuild_github_repo_rows(self) -> None:
        for row in self._github_rows:
            self._github_group.remove(row)
        self._github_rows.clear()

        repos = self._settings.github_repos
        self._github_empty_label.set_visible(len(repos) == 0)

        for owner_repo in repos:
            row = Adw.ActionRow()
            row.set_title(GLib.markup_escape_text(owner_repo))
            row.set_subtitle(GLib.markup_escape_text(format_github_repo_url(owner_repo)))

            icon = Gtk.Image.new_from_icon_name("folder-remote-symbolic")
            icon.add_css_class("dim-label")
            row.add_prefix(icon)

            del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            del_btn.add_css_class("flat")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.set_tooltip_text("Depoyu kaldır")
            del_btn.connect("clicked", self._on_remove_github_repo, owner_repo)
            row.add_suffix(del_btn)

            self._github_group.add(row)
            self._github_rows.append(row)

    def _show_toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self._toast_overlay.add_toast(toast)

    def _on_github_entry_changed(self, _entry: Adw.EntryRow) -> None:
        self._github_entry.remove_css_class("error")

    def _on_add_github_repo(self, _widget: object) -> None:
        raw_url = self._github_entry.get_text().strip()
        if not raw_url:
            self._github_entry.add_css_class("error")
            self._show_toast("Lütfen bir GitHub depo bağlantısı girin.")
            return

        added, _owner_repo, message = self._settings.add_github_repo(raw_url)
        if not added:
            self._github_entry.add_css_class("error")
            self._show_toast(message)
            return

        save_settings(self._settings)
        self._github_entry.remove_css_class("error")
        self._github_entry.set_text("")
        self._rebuild_github_repo_rows()
        self._show_toast(message)

    def _on_remove_github_repo(self, _btn: Gtk.Button, owner_repo: str) -> None:
        if self._settings.remove_github_repo(owner_repo):
            save_settings(self._settings)
            self._rebuild_github_repo_rows()
            self._show_toast(f"{owner_repo} kaldırıldı.")

    # ------------------------------------------------------------------ #
    # Olay İşleyiciler
    # ------------------------------------------------------------------ #
    def _on_sidebar_row_selected(
        self, _listbox: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]
    ) -> None:
        if row is None:
            self._stack.set_visible_child_name("welcome")
            return
        page_id = getattr(row, "page_id", "welcome")
        self._stack.set_visible_child_name(page_id)

    def _on_language_toggled(self, check: Gtk.CheckButton, code: str) -> None:
        if self._suppress_signals or not check.get_active():
            return
        self._settings.language = code
        save_settings(self._settings)

    def _on_theme_toggled(self, check: Gtk.CheckButton, theme_key: str) -> None:
        if self._suppress_signals or not check.get_active():
            return
        self._settings.theme = theme_key
        apply_theme(theme_key)
        save_settings(self._settings)

    def _on_repo_switch_changed(
        self, row: Adw.SwitchRow, _param: object, repo_key: str
    ) -> None:
        if self._suppress_signals:
            return
        self._settings.repos[repo_key] = bool(row.get_active())
        save_settings(self._settings)
        if self._on_repos_changed is not None:
            self._on_repos_changed()
