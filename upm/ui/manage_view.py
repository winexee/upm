"""Mod 1: Yönetim ve Kaldırma Modu ekranı."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango

from upm import __app_name__
from upm.backends import BackendManager
from upm.config import AppSettings
from upm.models import InstalledApp, OperationResult
from upm.ui.cleanup_view import CleanupView
from upm.utils.formatters import format_size

_FILTER_OPTIONS = ("Tümü", "DEB", "Flatpak", "AppImage", "Diğer")


class ManageView(Adw.Bin):
    """Sistemde kurulu tüm uygulamaları listeler, filtreler ve çoklu kaldırma sunar."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        backend_manager: BackendManager,
        icon_path: Optional[Path] = None,
        settings: Optional[AppSettings] = None,
    ) -> None:
        super().__init__()
        self._toolbar_view = Adw.ToolbarView()
        self.set_child(self._toolbar_view)
        self._window = window
        self._manager = backend_manager
        self._icon_path = icon_path
        self._settings = settings

        self._all_apps: list[InstalledApp] = []
        self._selected_keys: set[str] = set()
        self._active_filter: str = "Tümü"
        self._search_query: str = ""
        self._row_checks: dict[str, Gtk.CheckButton] = {}
        self._cleanup_view: Optional[CleanupView] = None

        self._build_header()
        self._build_body()
        self.refresh_apps()

    # ------------------------------------------------------------------ #
    # Üst Çubuk (Adw.HeaderBar)
    # ------------------------------------------------------------------ #
    def _build_header(self) -> None:
        header = Adw.HeaderBar()
        # Başlığı sol tarafa simge ile yerleştirdiğimiz için orta başlığı boş bırak
        header.set_title_widget(Gtk.Box())

        brand_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        brand_box.set_valign(Gtk.Align.CENTER)
        if self._icon_path and self._icon_path.exists():
            icon_img = Gtk.Image.new_from_file(str(self._icon_path))
        else:
            icon_img = Gtk.Image.new_from_icon_name("system-software-install-symbolic")
        icon_img.set_pixel_size(24)
        brand_box.append(icon_img)

        title_lbl = Gtk.Label(label=__app_name__)
        title_lbl.add_css_class("heading")
        brand_box.append(title_lbl)
        header.pack_start(brand_box)

        # Sağ: [Arama] [Yenile] [Hamburger Menü (en sağda)]
        # GTK4 pack_end ilk eklenen öğeyi en sağa yerleştirir.
        menu = Gio.Menu()
        menu.append("Ayarlar", "app.settings")
        menu.append("Hakkında", "app.about")

        self._menu_btn = Gtk.MenuButton()
        self._menu_btn.set_icon_name("open-menu-symbolic")
        self._menu_btn.set_tooltip_text("Menü")
        self._menu_btn.set_menu_model(menu)
        header.pack_end(self._menu_btn)

        self._refresh_btn = Gtk.Button.new_from_icon_name("view-refresh-symbolic")
        self._refresh_btn.set_tooltip_text("Uygulama listesini yenile")
        self._refresh_btn.connect("clicked", lambda _b: self.refresh_apps())
        header.pack_end(self._refresh_btn)

        self._search_toggle = Gtk.ToggleButton()
        self._search_toggle.set_icon_name("system-search-symbolic")
        self._search_toggle.set_tooltip_text("Uygulama ara")
        header.pack_end(self._search_toggle)

        self._toolbar_view.add_top_bar(header)

        # Arama çubuğu
        self._search_bar = Gtk.SearchBar()
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Uygulama adı veya paket ile ara...")
        self._search_entry.set_hexpand(True)
        self._search_entry.set_width_chars(32)
        self._search_entry.connect("search-changed", self._on_search_changed)
        self._search_bar.set_child(self._search_entry)
        self._search_bar.connect_entry(self._search_entry)
        self._search_bar.set_key_capture_widget(self._window)

        self._search_toggle.bind_property(
            "active",
            self._search_bar,
            "search-mode-enabled",
            2,  # GObject.BindingFlags.BIDIRECTIONAL
        )
        self._toolbar_view.add_top_bar(self._search_bar)

    # ------------------------------------------------------------------ #
    # Ana Gövde (Stack: Liste / Yükleniyor / Kaldırılıyor / Sonuç)
    # ------------------------------------------------------------------ #
    def _build_body(self) -> None:
        self._main_stack = Gtk.Stack()
        self._main_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._main_stack.set_vexpand(True)

        # 1. Yükleniyor sayfası
        loading_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        loading_box.set_valign(Gtk.Align.CENTER)
        loading_box.set_halign(Gtk.Align.CENTER)
        self._load_spinner = Gtk.Spinner()
        self._load_spinner.set_size_request(40, 40)
        loading_box.append(self._load_spinner)
        lbl = Gtk.Label(label="Kurulu uygulamalar taranıyor...")
        lbl.add_css_class("title-4")
        loading_box.append(lbl)
        self._main_stack.add_named(loading_box, "loading")

        # 2. Uygulama listesi sayfası
        list_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Kompakt kaynak filtresi çubuğu
        filter_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        filter_bar.set_halign(Gtk.Align.CENTER)
        filter_bar.set_margin_top(12)
        filter_bar.set_margin_bottom(8)
        filter_bar.set_margin_start(16)
        filter_bar.set_margin_end(16)

        linked = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        linked.add_css_class("linked")
        first_btn: Optional[Gtk.ToggleButton] = None
        for option in _FILTER_OPTIONS:
            btn = Gtk.ToggleButton(label=option)
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self._on_filter_toggled, option)
            linked.append(btn)
        filter_bar.append(linked)

        self._count_label = Gtk.Label(label="")
        self._count_label.add_css_class("dim-label")
        self._count_label.add_css_class("caption")
        self._count_label.set_margin_start(8)
        filter_bar.append(self._count_label)
        list_page.append(filter_bar)

        # Kaydırılabilir uygulama listesi
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(860)
        clamp.set_margin_top(6)
        clamp.set_margin_bottom(20)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        self._list_stack = Gtk.Stack()
        self._listbox = Gtk.ListBox()
        self._listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._listbox.add_css_class("boxed-list")
        self._listbox.connect("row-activated", self._on_row_activated)
        self._list_stack.add_named(self._listbox, "rows")

        empty_status = Adw.StatusPage()
        empty_status.set_icon_name("system-search-symbolic")
        empty_status.set_title("Eşleşen Uygulama Bulunamadı")
        empty_status.set_description("Arama terimini veya kaynak filtresini değiştirmeyi deneyin.")
        self._list_stack.add_named(empty_status, "empty")

        clamp.set_child(self._list_stack)
        scrolled.set_child(clamp)
        list_page.append(scrolled)

        # Alt Aksiyon Şeridi (Gtk.Revealer)
        self._action_revealer = Gtk.Revealer()
        self._action_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_UP)
        self._action_revealer.set_transition_duration(220)
        self._action_revealer.set_reveal_child(False)

        action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        action_bar.add_css_class("action-bar-card")
        action_bar.set_margin_start(16)
        action_bar.set_margin_end(16)
        action_bar.set_margin_top(6)
        action_bar.set_margin_bottom(14)

        self._selected_label = Gtk.Label(label="0 uygulama seçildi")
        self._selected_label.add_css_class("heading")
        self._selected_label.set_halign(Gtk.Align.START)
        action_bar.append(self._selected_label)

        clear_btn = Gtk.Button(label="Seçimi Temizle")
        clear_btn.add_css_class("flat")
        clear_btn.connect("clicked", self._on_clear_selection)
        action_bar.append(clear_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        action_bar.append(spacer)

        self._uninstall_btn = Gtk.Button(label="Uygulamayı Kaldır")
        self._uninstall_btn.add_css_class("destructive-action")
        self._uninstall_btn.add_css_class("pill")
        self._uninstall_btn.connect("clicked", self._on_uninstall_clicked)
        action_bar.append(self._uninstall_btn)

        self._action_revealer.set_child(action_bar)
        list_page.append(self._action_revealer)

        self._main_stack.add_named(list_page, "list")

        # 3. Kaldırma İlerleme Sayfası
        progress_clamp = Adw.Clamp()
        progress_clamp.set_maximum_size(760)
        progress_clamp.set_margin_top(28)
        progress_clamp.set_margin_bottom(24)
        progress_clamp.set_margin_start(16)
        progress_clamp.set_margin_end(16)

        progress_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        self._progress_title = Gtk.Label(label="Uygulamalar kaldırılıyor...")
        self._progress_title.add_css_class("title-2")
        self._progress_title.set_halign(Gtk.Align.START)
        progress_box.append(self._progress_title)

        self._progress_bar = Gtk.ProgressBar()
        self._progress_bar.set_show_text(True)
        progress_box.append(self._progress_bar)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_vexpand(True)
        log_scroll.set_min_content_height(260)
        log_scroll.add_css_class("card")

        self._progress_log_view = Gtk.TextView()
        self._progress_log_view.set_editable(False)
        self._progress_log_view.set_cursor_visible(False)
        self._progress_log_view.set_monospace(True)
        self._progress_log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._progress_log_view.set_top_margin(10)
        self._progress_log_view.set_bottom_margin(10)
        self._progress_log_view.set_left_margin(12)
        self._progress_log_view.set_right_margin(12)
        log_scroll.set_child(self._progress_log_view)
        progress_box.append(log_scroll)

        progress_clamp.set_child(progress_box)
        self._main_stack.add_named(progress_clamp, "progress")

        self._toolbar_view.set_content(self._main_stack)

    # ------------------------------------------------------------------ #
    # Veri Yükleme ve Filtreleme
    # ------------------------------------------------------------------ #
    def refresh_apps(self) -> None:
        """Arka plan thread'inde kurulu uygulamaları yeniden tarar."""
        self._selected_keys.clear()
        self._update_action_bar()
        self._refresh_btn.set_sensitive(False)
        self._load_spinner.start()
        self._main_stack.set_visible_child_name("loading")

        def worker() -> None:
            enabled_repos = self._settings.repos if self._settings is not None else None
            apps = self._manager.list_all_installed(enabled_repos=enabled_repos)
            GLib.idle_add(self._on_apps_loaded, apps)

        threading.Thread(target=worker, daemon=True).start()

    def _on_apps_loaded(self, apps: list[InstalledApp]) -> bool:
        self._all_apps = apps
        self._load_spinner.stop()
        self._refresh_btn.set_sensitive(True)
        self._rebuild_list()
        self._main_stack.set_visible_child_name("list")
        return False

    def _on_filter_toggled(self, btn: Gtk.ToggleButton, option: str) -> None:
        if btn.get_active():
            self._active_filter = option
            self._rebuild_list()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_query = entry.get_text().strip().lower()
        self._rebuild_list()

    def _get_filtered_apps(self) -> list[InstalledApp]:
        filtered: list[InstalledApp] = []
        for app in self._all_apps:
            if self._active_filter != "Tümü":
                if app.package_type.filter_group != self._active_filter:
                    continue
            if self._search_query:
                haystack = f"{app.name} {app.app_id} {app.package_type.value}".lower()
                if self._search_query not in haystack:
                    continue
            filtered.append(app)
        return filtered

    def _rebuild_list(self) -> None:
        while child := self._listbox.get_first_child():
            self._listbox.remove(child)
        self._row_checks.clear()

        apps = self._get_filtered_apps()
        self._count_label.set_label(f"{len(apps)} uygulama")

        if not apps:
            self._list_stack.set_visible_child_name("empty")
            return

        self._list_stack.set_visible_child_name("rows")
        for app in apps:
            row = self._create_app_row(app)
            self._listbox.append(row)

    def _create_app_row(self, app: InstalledApp) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.app_key = app.unique_key  # type: ignore[attr-defined]
        row.set_activatable(True)

        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hbox.set_margin_top(10)
        hbox.set_margin_bottom(10)
        hbox.set_margin_start(12)
        hbox.set_margin_end(14)

        check = Gtk.CheckButton()
        check.set_active(app.unique_key in self._selected_keys)
        check.connect("toggled", self._on_check_toggled, app.unique_key)
        self._row_checks[app.unique_key] = check
        hbox.append(check)

        # Uygulama adı ve sürümü
        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_col.set_hexpand(True)

        name_lbl = Gtk.Label(label=app.name)
        name_lbl.set_halign(Gtk.Align.START)
        name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        name_lbl.add_css_class("heading")
        text_col.append(name_lbl)

        sub_text = f"Sürüm: {app.version}"
        if app.app_id and app.app_id.lower() != app.name.lower():
            sub_text += f"  •  {app.app_id}"
        sub_lbl = Gtk.Label(label=sub_text)
        sub_lbl.set_halign(Gtk.Align.START)
        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        sub_lbl.add_css_class("dim-label")
        sub_lbl.add_css_class("caption")
        text_col.append(sub_lbl)
        hbox.append(text_col)

        # Kaynak / paket türü rozeti
        badge = Gtk.Label(label=app.package_type.value)
        badge.add_css_class("badge")
        badge.add_css_class(app.package_type.badge_css_class)
        badge.set_valign(Gtk.Align.CENTER)
        hbox.append(badge)

        # Boyut (biliniyorsa)
        size_text = format_size(app.size_bytes) if app.size_bytes is not None else "—"
        size_lbl = Gtk.Label(label=size_text)
        size_lbl.add_css_class("dim-label")
        size_lbl.add_css_class("numeric")
        size_lbl.set_width_chars(9)
        size_lbl.set_xalign(1.0)
        size_lbl.set_valign(Gtk.Align.CENTER)
        hbox.append(size_lbl)

        row.set_child(hbox)
        return row

    # ------------------------------------------------------------------ #
    # Seçim ve Alt Şerit Yönetimi
    # ------------------------------------------------------------------ #
    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        key = getattr(row, "app_key", None)
        if key and key in self._row_checks:
            chk = self._row_checks[key]
            chk.set_active(not chk.get_active())

    def _on_check_toggled(self, check: Gtk.CheckButton, key: str) -> None:
        if check.get_active():
            self._selected_keys.add(key)
        else:
            self._selected_keys.discard(key)
        self._update_action_bar()

    def _on_clear_selection(self, _btn: Gtk.Button) -> None:
        self._selected_keys.clear()
        for chk in self._row_checks.values():
            chk.set_active(False)
        self._update_action_bar()

    def _update_action_bar(self) -> None:
        count = len(self._selected_keys)
        self._action_revealer.set_reveal_child(count > 0)
        if count == 0:
            return
        self._selected_label.set_label(f"{count} uygulama seçildi")
        self._uninstall_btn.set_label(
            "Uygulamayı Kaldır" if count == 1 else "Uygulamaları Kaldır"
        )

    def _get_selected_apps(self) -> list[InstalledApp]:
        return [a for a in self._all_apps if a.unique_key in self._selected_keys]

    # ------------------------------------------------------------------ #
    # Kaldırma Onayı ve Arka Plan İşlemi
    # ------------------------------------------------------------------ #
    def _on_uninstall_clicked(self, _btn: Gtk.Button) -> None:
        apps = self._get_selected_apps()
        if not apps:
            return

        dialog = Adw.AlertDialog()
        if len(apps) == 1:
            dialog.set_heading(f'"{apps[0].name}" Kaldırılsın mı?')
            body = (
                f"{apps[0].name} ({apps[0].package_type.value}) sistemden kaldırılacak. "
                "Kaldırma sonrasında artık dosyaları temizlemek için Gelişmiş Tarama yapabilirsiniz."
            )
        else:
            dialog.set_heading(f"{len(apps)} Uygulama Kaldırılsın mı?")
            preview_names = ", ".join(a.name for a in apps[:5])
            if len(apps) > 5:
                preview_names += f" ve {len(apps) - 5} uygulama daha"
            body = (
                f"Şu uygulamalar sistemden kaldırılacak:\n{preview_names}\n\n"
                "Gerektiğinde yönetici parolası (pkexec) istenecektir."
            )
        dialog.set_body(body)
        dialog.add_response("cancel", "İptal")
        dialog.add_response("remove", "Kaldır")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_confirm_uninstall_response, apps)
        dialog.present(self._window)

    def _on_confirm_uninstall_response(
        self,
        _dialog: Adw.AlertDialog,
        response: str,
        apps: list[InstalledApp],
    ) -> None:
        if response != "remove":
            return
        self._start_uninstall(apps)

    def _start_uninstall(self, apps: list[InstalledApp]) -> None:
        self._refresh_btn.set_sensitive(False)
        self._search_toggle.set_sensitive(False)
        self._progress_log_view.get_buffer().set_text("")
        self._progress_bar.set_fraction(0.0)
        self._progress_bar.set_text(f"0 / {len(apps)}")
        self._progress_title.set_label("Uygulamalar kaldırılıyor...")
        self._main_stack.set_visible_child_name("progress")

        def append_log(line: str) -> None:
            def _ui() -> bool:
                buf = self._progress_log_view.get_buffer()
                end_iter = buf.get_end_iter()
                buf.insert(end_iter, line + "\n")
                mark = buf.create_mark(None, buf.get_end_iter(), False)
                self._progress_log_view.scroll_to_mark(mark, 0.0, False, 0.0, 1.0)
                return False

            GLib.idle_add(_ui)

        def update_progress(idx: int, total: int, name: str) -> None:
            def _ui() -> bool:
                self._progress_title.set_label(f"Kaldırılıyor: {name}")
                self._progress_bar.set_fraction(idx / max(total, 1))
                self._progress_bar.set_text(f"{idx} / {total}")
                return False

            GLib.idle_add(_ui)

        def worker() -> None:
            results: list[OperationResult] = []
            removed_apps: list[InstalledApp] = []
            total = len(apps)
            for idx, app in enumerate(apps, start=1):
                update_progress(idx - 1, total, app.name)
                append_log(f"--- [{idx}/{total}] {app.name} ({app.package_type.value}) ---")
                res = self._manager.uninstall_app(app, on_output=append_log)
                results.append(res)
                if res.success:
                    removed_apps.append(app)
                update_progress(idx, total, app.name)

            GLib.idle_add(self._on_uninstall_finished, results, removed_apps)

        threading.Thread(target=worker, daemon=True).start()

    def _on_uninstall_finished(
        self,
        results: list[OperationResult],
        removed_apps: list[InstalledApp],
    ) -> bool:
        if self._cleanup_view is not None:
            self._main_stack.remove(self._cleanup_view)
            self._cleanup_view = None

        self._cleanup_view = CleanupView(
            window=self._window,
            results=results,
            removed_apps=removed_apps,
            on_return_home=self._return_to_list,
        )
        self._main_stack.add_named(self._cleanup_view, "cleanup")
        self._main_stack.set_visible_child_name("cleanup")
        return False

    def _return_to_list(self) -> None:
        self._search_toggle.set_sensitive(True)
        self.refresh_apps()
