"""Kaldırma sonrası sonuç ekranı ve Gelişmiş Tarama (artık dosya temizliği) görünümü."""

from __future__ import annotations

import threading
from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk, Pango

from upm.models import InstalledApp, LeftoverItem, OperationResult
from upm.scanner import LeftoverScanner
from upm.utils.formatters import format_size


class CleanupView(Gtk.Box):
    """Kaldırma sonuçlarını, detay loglarını ve Gelişmiş Tarama akışını yönetir."""

    def __init__(
        self,
        window: Adw.ApplicationWindow,
        results: Sequence[OperationResult],
        removed_apps: Sequence[InstalledApp],
        on_return_home: Callable[[], None],
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._window = window
        self._results = list(results)
        self._removed_apps = list(removed_apps)
        self._on_return_home = on_return_home
        self._scanner = LeftoverScanner()
        self._leftovers: list[LeftoverItem] = []
        self._check_map: dict[int, Gtk.CheckButton] = {}

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self._stack.set_vexpand(True)
        self.append(self._stack)

        self._build_summary_page()
        self._build_scanning_page()
        self._build_leftovers_page()
        self._build_done_page()

        self._stack.set_visible_child_name("summary")

    # ------------------------------------------------------------------ #
    # 1. Kaldırma Sonuç Özeti Sayfası
    # ------------------------------------------------------------------ #
    def _build_summary_page(self) -> None:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(760)
        clamp.set_margin_top(24)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)

        succeeded = [r for r in self._results if r.success]
        failed = [r for r in self._results if not r.success]

        if failed and not succeeded:
            icon_name = "dialog-error-symbolic"
            title = "Kaldırma İşlemi Başarısız Oldu"
            desc = f"{len(failed)} uygulama kaldırılamadı. Ayrıntıları aşağıda inceleyebilirsiniz."
        elif failed:
            icon_name = "dialog-warning-symbolic"
            title = "Kaldırma Kısmen Tamamlandı"
            desc = f"{len(succeeded)} uygulama kaldırıldı, {len(failed)} uygulamada hata oluştu."
        else:
            icon_name = "emblem-ok-symbolic"
            title = "Kaldırma Tamamlandı"
            desc = (
                f"{len(succeeded)} uygulama sistemden kaldırıldı. "
                "Geride kalan ayar ve önbellek dosyalarını bulmak için Gelişmiş Tarama yapabilirsiniz."
            )

        status = Adw.StatusPage()
        status.set_icon_name(icon_name)
        status.set_title(title)
        status.set_description(desc)
        status.set_vexpand(False)
        container.append(status)

        # İşlem sonuç kartı
        results_group = Adw.PreferencesGroup()
        results_group.set_title("İşlem Özeti")
        for res in self._results:
            row = Adw.ActionRow()
            row.set_title(GLib.markup_escape_text(res.target_name))
            row.set_subtitle(GLib.markup_escape_text(res.message))
            icon = Gtk.Image.new_from_icon_name(
                "emblem-ok-symbolic" if res.success else "dialog-error-symbolic"
            )
            icon.add_css_class("success" if res.success else "error")
            row.add_prefix(icon)
            results_group.add(row)
        container.append(results_group)

        # Detay log açılır alanı
        combined_logs = "\n\n".join(
            f"=== {r.target_name} ===\n{r.logs}" for r in self._results if r.logs.strip()
        )
        if combined_logs:
            expander = Gtk.Expander(label="Detaylı İşlem Günlüğünü Göster")
            log_scroll = Gtk.ScrolledWindow()
            log_scroll.set_min_content_height(180)
            log_scroll.set_max_content_height(300)
            log_scroll.add_css_class("card")

            text_view = Gtk.TextView()
            text_view.set_editable(False)
            text_view.set_cursor_visible(False)
            text_view.set_monospace(True)
            text_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
            text_view.set_top_margin(10)
            text_view.set_bottom_margin(10)
            text_view.set_left_margin(12)
            text_view.set_right_margin(12)
            text_view.get_buffer().set_text(combined_logs)
            log_scroll.set_child(text_view)
            expander.set_child(log_scroll)
            container.append(expander)

        # Aksiyon butonları: Ana Listeye Dön & Gelişmiş Tarama
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        btn_box.set_halign(Gtk.Align.CENTER)
        btn_box.set_margin_top(8)

        home_btn = Gtk.Button(label="Ana Listeye Dön")
        home_btn.add_css_class("pill")
        home_btn.connect("clicked", lambda _b: self._on_return_home())
        btn_box.append(home_btn)

        scan_btn = Gtk.Button(label="Gelişmiş Tarama")
        scan_btn.add_css_class("suggested-action")
        scan_btn.add_css_class("pill")
        scan_btn.set_sensitive(len(self._removed_apps) > 0)
        scan_btn.connect("clicked", self._on_start_advanced_scan)
        btn_box.append(scan_btn)

        container.append(btn_box)

        clamp.set_child(container)
        scrolled.set_child(clamp)
        self._stack.add_named(scrolled, "summary")

    # ------------------------------------------------------------------ #
    # 2. Tarama Sürüyor Sayfası
    # ------------------------------------------------------------------ #
    def _build_scanning_page(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)

        self._scan_spinner = Gtk.Spinner()
        self._scan_spinner.set_size_request(42, 42)
        box.append(self._scan_spinner)

        self._scan_label = Gtk.Label(label="Artık dosya ve klasörler taranıyor...")
        self._scan_label.add_css_class("title-3")
        box.append(self._scan_label)

        sub = Gtk.Label(
            label="Kullanıcı yapılandırma, önbellek, kısayol ve sistem dizinleri inceleniyor."
        )
        sub.add_css_class("dim-label")
        box.append(sub)

        self._stack.add_named(box, "scanning")

    # ------------------------------------------------------------------ #
    # 3. Artık Dosyalar Listesi Sayfası
    # ------------------------------------------------------------------ #
    def _build_leftovers_page(self) -> None:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(820)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(20)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        self._leftovers_content = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=16
        )
        clamp.set_child(self._leftovers_content)
        scrolled.set_child(clamp)
        outer.append(scrolled)

        # Alt eylem çubuğu
        self._cleanup_footer = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=12
        )
        self._cleanup_footer.add_css_class("action-bar-card")
        self._cleanup_footer.set_margin_start(16)
        self._cleanup_footer.set_margin_end(16)
        self._cleanup_footer.set_margin_top(8)
        self._cleanup_footer.set_margin_bottom(14)

        self._leftover_summary_label = Gtk.Label(label="")
        self._leftover_summary_label.set_halign(Gtk.Align.START)
        self._leftover_summary_label.set_hexpand(True)
        self._cleanup_footer.append(self._leftover_summary_label)

        back_btn = Gtk.Button(label="Ana Listeye Dön")
        back_btn.connect("clicked", lambda _b: self._on_return_home())
        self._cleanup_footer.append(back_btn)

        self._delete_leftovers_btn = Gtk.Button(label="Seçilenleri Temizle")
        self._delete_leftovers_btn.add_css_class("destructive-action")
        self._delete_leftovers_btn.connect("clicked", self._on_confirm_delete_leftovers)
        self._cleanup_footer.append(self._delete_leftovers_btn)

        outer.append(self._cleanup_footer)
        self._stack.add_named(outer, "leftovers")

    # ------------------------------------------------------------------ #
    # 4. Temizlik Tamamlandı Sayfası
    # ------------------------------------------------------------------ #
    def _build_done_page(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_start(24)
        box.set_margin_end(24)

        self._done_status = Adw.StatusPage()
        self._done_status.set_icon_name("emblem-ok-symbolic")
        self._done_status.set_title("Temizlik Tamamlandı")
        box.append(self._done_status)

        home_btn = Gtk.Button(label="Ana Listeye Dön")
        home_btn.add_css_class("suggested-action")
        home_btn.add_css_class("pill")
        home_btn.set_halign(Gtk.Align.CENTER)
        home_btn.connect("clicked", lambda _b: self._on_return_home())
        box.append(home_btn)

        self._stack.add_named(box, "done")

    # ------------------------------------------------------------------ #
    # Gelişmiş Tarama Akışı
    # ------------------------------------------------------------------ #
    def _on_start_advanced_scan(self, _btn: Gtk.Button) -> None:
        self._scan_label.set_label("Artık dosya ve klasörler taranıyor...")
        self._scan_spinner.start()
        self._stack.set_visible_child_name("scanning")

        def worker() -> None:
            items = self._scanner.scan(self._removed_apps)
            GLib.idle_add(self._on_scan_finished, items)

        threading.Thread(target=worker, daemon=True).start()

    def _on_scan_finished(self, items: list[LeftoverItem]) -> bool:
        self._scan_spinner.stop()
        self._leftovers = items
        self._check_map.clear()

        # Mevcut içeriği temizle
        while child := self._leftovers_content.get_first_child():
            self._leftovers_content.remove(child)

        if not items:
            empty = Adw.StatusPage()
            empty.set_icon_name("emblem-ok-symbolic")
            empty.set_title("Artık Dosya Bulunamadı")
            empty.set_description(
                "Kaldırılan uygulamalara ait temizlenebilir bir artık dosya veya klasör tespit edilmedi."
            )
            self._leftovers_content.append(empty)
            self._delete_leftovers_btn.set_visible(False)
            self._leftover_summary_label.set_label("Sistem temiz görünüyor.")
            self._stack.set_visible_child_name("leftovers")
            return False

        self._delete_leftovers_btn.set_visible(True)

        header_lbl = Gtk.Label(label="Bulunan Artık Dosya ve Klasörler")
        header_lbl.add_css_class("title-2")
        header_lbl.set_halign(Gtk.Align.START)
        self._leftovers_content.append(header_lbl)

        info_lbl = Gtk.Label(
            label=(
                "Yalnızca kaldırılan uygulamalara ait alt dosya ve klasörler listelenmiştir. "
                "Kritik sistem dizinleri otomatik olarak korunur. Silmek istediklerinizi seçin:"
            )
        )
        info_lbl.add_css_class("dim-label")
        info_lbl.set_wrap(True)
        info_lbl.set_xalign(0)
        self._leftovers_content.append(info_lbl)

        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")

        for idx, item in enumerate(items):
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            hbox.set_margin_top(10)
            hbox.set_margin_bottom(10)
            hbox.set_margin_start(12)
            hbox.set_margin_end(12)

            check = Gtk.CheckButton()
            check.set_active(item.selected)
            check.connect("toggled", self._on_leftover_toggled, idx)
            self._check_map[idx] = check
            hbox.append(check)

            info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            info_col.set_hexpand(True)

            path_lbl = Gtk.Label(label=str(item.path))
            path_lbl.set_halign(Gtk.Align.START)
            path_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            path_lbl.add_css_class("heading")
            info_col.append(path_lbl)

            meta_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            type_lbl = Gtk.Label(label=f"{item.item_type} • {item.matched_app}")
            type_lbl.add_css_class("dim-label")
            type_lbl.add_css_class("caption")
            meta_box.append(type_lbl)

            if item.requires_root:
                root_badge = Gtk.Label(label="Yönetici İzni Gerekir")
                root_badge.add_css_class("badge")
                root_badge.add_css_class("badge-root")
                meta_box.append(root_badge)

            info_col.append(meta_box)
            hbox.append(info_col)

            size_lbl = Gtk.Label(label=format_size(item.size_bytes))
            size_lbl.add_css_class("dim-label")
            size_lbl.add_css_class("numeric")
            hbox.append(size_lbl)

            row.set_child(hbox)
            listbox.append(row)

        self._leftovers_content.append(listbox)
        self._update_leftover_summary()
        self._stack.set_visible_child_name("leftovers")
        return False

    def _on_leftover_toggled(self, check: Gtk.CheckButton, idx: int) -> None:
        if 0 <= idx < len(self._leftovers):
            self._leftovers[idx].selected = check.get_active()
        self._update_leftover_summary()

    def _update_leftover_summary(self) -> None:
        selected = [i for i in self._leftovers if i.selected]
        total_size = sum(i.size_bytes for i in selected)
        has_root = any(i.requires_root for i in selected)
        extra = " (sistem öğeleri için parola istenir)" if has_root else ""
        self._leftover_summary_label.set_label(
            f"{len(selected)} öğe seçili • {format_size(total_size)}{extra}"
        )
        self._delete_leftovers_btn.set_sensitive(len(selected) > 0)

    def _on_confirm_delete_leftovers(self, _btn: Gtk.Button) -> None:
        selected = [i for i in self._leftovers if i.selected]
        if not selected:
            return
        total_size = sum(i.size_bytes for i in selected)

        dialog = Adw.AlertDialog()
        dialog.set_heading("Seçili Artık Dosyaları Sil?")
        dialog.set_body(
            f"Seçili {len(selected)} artık öğe ({format_size(total_size)}) kalıcı olarak silinecek. "
            "Bu işlem geri alınamaz."
        )
        dialog.add_response("cancel", "İptal")
        dialog.add_response("delete", "Kalıcı Olarak Sil")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_delete_dialog_response, selected)
        dialog.present(self._window)

    def _on_delete_dialog_response(
        self,
        _dialog: Adw.AlertDialog,
        response: str,
        selected: list[LeftoverItem],
    ) -> None:
        if response != "delete":
            return
        self._scan_label.set_label("Seçili artık dosya ve klasörler siliniyor...")
        self._scan_spinner.start()
        self._stack.set_visible_child_name("scanning")

        def worker() -> None:
            deleted_count, errors, reclaimed, _logs = self._scanner.delete_items(selected)
            GLib.idle_add(self._on_delete_finished, deleted_count, errors, reclaimed)

        threading.Thread(target=worker, daemon=True).start()

    def _on_delete_finished(
        self, deleted_count: int, errors: list[str], reclaimed_bytes: int
    ) -> bool:
        self._scan_spinner.stop()
        if errors and deleted_count == 0:
            self._done_status.set_icon_name("dialog-error-symbolic")
            self._done_status.set_title("Temizlik Tamamlanamadı")
            self._done_status.set_description("\n".join(errors[:5]))
        else:
            self._done_status.set_icon_name("emblem-ok-symbolic")
            self._done_status.set_title("Artık Dosyalar Temizlendi")
            desc = (
                f"{deleted_count} öğe güvenle silindi.\n"
                f"Toplam kurtarılan disk alanı: {format_size(reclaimed_bytes)}"
            )
            if errors:
                desc += f"\n\nUyarı: {len(errors)} öğe silinemedi."
            self._done_status.set_description(desc)

        self._stack.set_visible_child_name("done")
        return False
