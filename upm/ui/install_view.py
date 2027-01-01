"""Mod 2: Kurulum Modu ekranı (dosya ile açılış / çift tıklama)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from upm import __app_name__
from upm.backends import BackendManager
from upm.models import OperationResult, PackageMetadata
from upm.utils.formatters import format_size, launch_command_detached


class InstallView(Adw.Bin):
    """İndirilen kurulum dosyaları için sade bilgi kartları ve tek tıkla kurulum ekranı."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        backend_manager: BackendManager,
        file_path: Path,
        icon_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self._toolbar_view = Adw.ToolbarView()
        self.set_child(self._toolbar_view)
        self._window = window
        self._manager = backend_manager
        self._file_path = file_path.resolve()
        self._icon_path = icon_path
        self._metadata: Optional[PackageMetadata] = None
        self._pulse_timer_id: Optional[int] = None
        self._launch_cmd: Optional[list[str]] = None

        self._build_header()
        self._build_body()
        self._load_metadata()

    # ------------------------------------------------------------------ #
    # Üst Çubuk
    # ------------------------------------------------------------------ #
    def _build_header(self) -> None:
        header = Adw.HeaderBar()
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

        self._ext_badge = Gtk.Label(label=self._file_path.suffix or "Paket")
        self._ext_badge.add_css_class("badge")
        self._ext_badge.add_css_class("badge-other")
        self._ext_badge.set_valign(Gtk.Align.CENTER)
        header.pack_end(self._ext_badge)

        self._toolbar_view.add_top_bar(header)

    # ------------------------------------------------------------------ #
    # Ana Gövde (Stack: İnceleniyor / Bilgi Kartları / Kuruluyor / Tamamlandı)
    # ------------------------------------------------------------------ #
    def _build_body(self) -> None:
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self._stack.set_vexpand(True)

        # 1. İnceleniyor sayfası
        loading_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        loading_box.set_valign(Gtk.Align.CENTER)
        loading_box.set_halign(Gtk.Align.CENTER)
        self._inspect_spinner = Gtk.Spinner()
        self._inspect_spinner.set_size_request(40, 40)
        loading_box.append(self._inspect_spinner)
        lbl = Gtk.Label(label="Kurulum dosyası inceleniyor...")
        lbl.add_css_class("title-4")
        loading_box.append(lbl)
        self._stack.add_named(loading_box, "loading")

        # 2. Bilgi Kartları sayfası
        self._info_outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(20)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        self._info_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        clamp.set_child(self._info_container)
        scrolled.set_child(clamp)
        self._info_outer.append(scrolled)

        # Alt butonlar: İptal & Kur
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        footer.set_halign(Gtk.Align.END)
        footer.set_margin_start(20)
        footer.set_margin_end(20)
        footer.set_margin_top(10)
        footer.set_margin_bottom(16)

        cancel_btn = Gtk.Button(label="İptal")
        cancel_btn.add_css_class("pill")
        cancel_btn.connect("clicked", lambda _b: self._window.close())
        footer.append(cancel_btn)

        self._install_btn = Gtk.Button(label="Kur")
        self._install_btn.add_css_class("suggested-action")
        self._install_btn.add_css_class("pill")
        self._install_btn.connect("clicked", self._on_install_clicked)
        footer.append(self._install_btn)

        self._info_outer.append(footer)
        self._stack.add_named(self._info_outer, "info")

        # 3. Kurulum İlerleme sayfası
        prog_clamp = Adw.Clamp()
        prog_clamp.set_maximum_size(700)
        prog_clamp.set_margin_top(24)
        prog_clamp.set_margin_bottom(24)
        prog_clamp.set_margin_start(16)
        prog_clamp.set_margin_end(16)

        prog_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self._prog_title = Gtk.Label(label="Kurulum yapılıyor...")
        self._prog_title.add_css_class("title-2")
        self._prog_title.set_halign(Gtk.Align.START)
        prog_box.append(self._prog_title)

        self._prog_bar = Gtk.ProgressBar()
        prog_box.append(self._prog_bar)

        log_scroll = Gtk.ScrolledWindow()
        log_scroll.set_vexpand(True)
        log_scroll.set_min_content_height(240)
        log_scroll.add_css_class("card")

        self._log_view = Gtk.TextView()
        self._log_view.set_editable(False)
        self._log_view.set_cursor_visible(False)
        self._log_view.set_monospace(True)
        self._log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._log_view.set_top_margin(10)
        self._log_view.set_bottom_margin(10)
        self._log_view.set_left_margin(12)
        self._log_view.set_right_margin(12)
        log_scroll.set_child(self._log_view)
        prog_box.append(log_scroll)

        prog_clamp.set_child(prog_box)
        self._stack.add_named(prog_clamp, "installing")

        # 4. Tamamlandı / Sonuç sayfası
        done_clamp = Adw.Clamp()
        done_clamp.set_maximum_size(680)
        done_clamp.set_margin_top(24)
        done_clamp.set_margin_bottom(24)
        done_clamp.set_margin_start(16)
        done_clamp.set_margin_end(16)

        done_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        done_box.set_valign(Gtk.Align.CENTER)

        self._done_status = Adw.StatusPage()
        done_box.append(self._done_status)

        done_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        done_btns.set_halign(Gtk.Align.CENTER)

        close_btn = Gtk.Button(label="Kapat")
        close_btn.add_css_class("pill")
        close_btn.connect("clicked", lambda _b: self._window.close())
        done_btns.append(close_btn)

        self._launch_btn = Gtk.Button(label="Uygulamayı Aç")
        self._launch_btn.add_css_class("suggested-action")
        self._launch_btn.add_css_class("pill")
        self._launch_btn.set_visible(False)
        self._launch_btn.connect("clicked", self._on_launch_clicked)
        done_btns.append(self._launch_btn)

        done_box.append(done_btns)

        self._done_log_expander = Gtk.Expander(label="Kurulum Günlüğünü Göster")
        done_log_scroll = Gtk.ScrolledWindow()
        done_log_scroll.set_min_content_height(150)
        done_log_scroll.set_max_content_height(260)
        done_log_scroll.add_css_class("card")

        self._done_log_view = Gtk.TextView()
        self._done_log_view.set_editable(False)
        self._done_log_view.set_cursor_visible(False)
        self._done_log_view.set_monospace(True)
        self._done_log_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._done_log_view.set_top_margin(8)
        self._done_log_view.set_bottom_margin(8)
        self._done_log_view.set_left_margin(10)
        self._done_log_view.set_right_margin(10)
        done_log_scroll.set_child(self._done_log_view)
        self._done_log_expander.set_child(done_log_scroll)
        done_box.append(self._done_log_expander)

        done_clamp.set_child(done_box)
        self._stack.add_named(done_clamp, "done")

        self._toolbar_view.set_content(self._stack)

    # ------------------------------------------------------------------ #
    # Dosya Üst Verilerini Arka Planda Okuma
    # ------------------------------------------------------------------ #
    def _load_metadata(self) -> None:
        self._inspect_spinner.start()
        self._stack.set_visible_child_name("loading")

        def worker() -> None:
            meta = self._manager.inspect_file(self._file_path)
            GLib.idle_add(self._populate_metadata, meta)

        threading.Thread(target=worker, daemon=True).start()

    def _populate_metadata(self, meta: PackageMetadata) -> bool:
        self._inspect_spinner.stop()
        self._metadata = meta

        # Uzantı rozetini güncelle
        self._ext_badge.set_label(meta.extension_badge or meta.package_type.value)
        for cls in ("badge-deb", "badge-flatpak", "badge-appimage", "badge-rpm", "badge-script", "badge-other"):
            self._ext_badge.remove_css_class(cls)
        self._ext_badge.add_css_class(meta.package_type.badge_css_class)

        while child := self._info_container.get_first_child():
            self._info_container.remove(child)

        # Üst başlık kartı
        hero_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        hero_box.set_halign(Gtk.Align.CENTER)
        hero_box.set_margin_bottom(4)

        pkg_icon = Gtk.Image.new_from_icon_name("package-x-generic-symbolic")
        pkg_icon.set_pixel_size(56)
        pkg_icon.add_css_class("accent")
        hero_box.append(pkg_icon)

        name_lbl = Gtk.Label(label=meta.name)
        name_lbl.add_css_class("title-1")
        name_lbl.set_wrap(True)
        name_lbl.set_justify(Gtk.Justification.CENTER)
        hero_box.append(name_lbl)

        if meta.description:
            desc_lbl = Gtk.Label(label=meta.description)
            desc_lbl.add_css_class("dim-label")
            desc_lbl.set_wrap(True)
            desc_lbl.set_justify(Gtk.Justification.CENTER)
            hero_box.append(desc_lbl)

        self._info_container.append(hero_box)

        # Uyarı kartı (varsa: .sh/.run güvenlik uyarısı veya rpm/alien bilgisi)
        if meta.warning_message:
            warn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            warn_box.add_css_class("warning-card")
            warn_icon = Gtk.Image.new_from_icon_name("dialog-warning-symbolic")
            warn_icon.set_pixel_size(22)
            warn_icon.set_valign(Gtk.Align.START)
            warn_box.append(warn_icon)

            warn_lbl = Gtk.Label(label=meta.warning_message)
            warn_lbl.set_wrap(True)
            warn_lbl.set_xalign(0)
            warn_lbl.set_hexpand(True)
            warn_box.append(warn_lbl)
            self._info_container.append(warn_box)

        # Temel Bilgi Kartı (Adw.PreferencesGroup)
        info_group = Adw.PreferencesGroup()
        info_group.set_title("Paket Bilgileri")

        self._add_info_row(
            info_group,
            "Uygulama Adı ve Sürümü",
            f"{meta.name} — {meta.version}",
            "application-x-executable-symbolic",
        )
        self._add_info_row(
            info_group,
            "Kaplayacağı Boyut",
            format_size(meta.size_bytes),
            "drive-harddisk-symbolic",
        )
        self._add_info_row(
            info_group,
            "Üreticisi / Geliştiricisi",
            meta.developer,
            "avatar-default-symbolic",
        )
        self._add_info_row(
            info_group,
            "Sistemde Nereye Kurulacağı",
            meta.install_location,
            "folder-symbolic",
        )
        self._add_info_row(
            info_group,
            "Paket Türü",
            f"{meta.package_type.value} ({meta.extension_badge or self._file_path.suffix})",
            "package-x-generic-symbolic",
        )
        self._info_container.append(info_group)

        # .run / .sh betikleri için içerik önizleme alanı
        if meta.is_script and meta.script_preview:
            expander = Gtk.Expander(label="Betik İçeriğini Önizle")
            preview_scroll = Gtk.ScrolledWindow()
            preview_scroll.set_min_content_height(180)
            preview_scroll.set_max_content_height(300)
            preview_scroll.add_css_class("card")

            preview_view = Gtk.TextView()
            preview_view.set_editable(False)
            preview_view.set_cursor_visible(False)
            preview_view.set_monospace(True)
            preview_view.set_wrap_mode(Gtk.WrapMode.NONE)
            preview_view.set_top_margin(8)
            preview_view.set_bottom_margin(8)
            preview_view.set_left_margin(10)
            preview_view.set_right_margin(10)
            preview_view.get_buffer().set_text(meta.script_preview)
            preview_scroll.set_child(preview_view)
            expander.set_child(preview_scroll)
            self._info_container.append(expander)

        self._install_btn.set_sensitive(meta.can_install)
        self._stack.set_visible_child_name("info")
        return False

    def _add_info_row(
        self,
        group: Adw.PreferencesGroup,
        title: str,
        value: str,
        icon_name: str,
    ) -> None:
        row = Adw.ActionRow()
        row.set_title(GLib.markup_escape_text(title))
        row.set_subtitle(GLib.markup_escape_text(value))
        row.set_subtitle_selectable(True)
        icon = Gtk.Image.new_from_icon_name(icon_name)
        icon.add_css_class("dim-label")
        row.add_prefix(icon)
        group.add(row)

    # ------------------------------------------------------------------ #
    # Kurulum Akışı
    # ------------------------------------------------------------------ #
    def _on_install_clicked(self, _btn: Gtk.Button) -> None:
        if not self._metadata:
            return
        if self._metadata.is_script:
            dialog = Adw.AlertDialog()
            dialog.set_heading("Kurulum Betiği Çalıştırılsın mı?")
            dialog.set_body(
                f'"{self._file_path.name}" dosyasına çalıştırma izni verilip yürütülecek. '
                "Yalnızca güvendiğiniz bir kaynaktan indirdiyseniz devam edin."
            )
            dialog.add_response("cancel", "İptal")
            dialog.add_response("run", "Güveniyorum, Kur")
            dialog.set_response_appearance("run", Adw.ResponseAppearance.SUGGESTED)
            dialog.set_default_response("cancel")
            dialog.set_close_response("cancel")
            dialog.connect("response", self._on_script_confirm_response)
            dialog.present(self._window)
            return

        self._start_install()

    def _on_script_confirm_response(
        self, _dialog: Adw.AlertDialog, response: str
    ) -> None:
        if response == "run":
            self._start_install()

    def _start_install(self) -> None:
        name = self._metadata.name if self._metadata else self._file_path.name
        self._prog_title.set_label(f"Kuruluyor: {name}")
        self._log_view.get_buffer().set_text("")
        self._stack.set_visible_child_name("installing")

        self._pulse_timer_id = GLib.timeout_add(120, self._pulse_progress)

        def append_log(line: str) -> None:
            def _ui() -> bool:
                buf = self._log_view.get_buffer()
                buf.insert(buf.get_end_iter(), line + "\n")
                mark = buf.create_mark(None, buf.get_end_iter(), False)
                self._log_view.scroll_to_mark(mark, 0.0, False, 0.0, 1.0)
                return False

            GLib.idle_add(_ui)

        def worker() -> None:
            result = self._manager.install_file(self._file_path, on_output=append_log)
            GLib.idle_add(self._on_install_finished, result)

        threading.Thread(target=worker, daemon=True).start()

    def _pulse_progress(self) -> bool:
        self._prog_bar.pulse()
        return True

    def _on_install_finished(self, result: OperationResult) -> bool:
        if self._pulse_timer_id is not None:
            GLib.source_remove(self._pulse_timer_id)
            self._pulse_timer_id = None

        if result.success:
            self._done_status.set_icon_name("emblem-ok-symbolic")
            self._done_status.set_title("Tamamlandı")
            self._done_status.set_description(result.message)
            self._launch_cmd = result.launch_command
            self._launch_btn.set_visible(bool(self._launch_cmd))
        else:
            self._done_status.set_icon_name("dialog-error-symbolic")
            self._done_status.set_title("Kurulum Başarısız")
            self._done_status.set_description(result.message)
            self._launch_cmd = None
            self._launch_btn.set_visible(False)

        self._done_log_view.get_buffer().set_text(result.logs or "Çıktı yok.")
        self._done_log_expander.set_visible(bool(result.logs.strip()))
        self._stack.set_visible_child_name("done")
        return False

    def _on_launch_clicked(self, _btn: Gtk.Button) -> None:
        if self._launch_cmd:
            launch_command_detached(self._launch_cmd)
            self._window.close()
