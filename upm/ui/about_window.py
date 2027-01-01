"""Ayrı Hakkında penceresi."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from upm import __app_name__, __repo_url__, __version__

GITHUB_URL = __repo_url__


class AboutWindow(Adw.Window):
    """Ana pencereden bağımsız, temiz ve ortalanmış Hakkında penceresi."""

    def __init__(
        self,
        application: Adw.Application,
        icon_path: Optional[Path] = None,
    ) -> None:
        super().__init__(application=application)
        self._icon_path = icon_path

        self.set_title("Hakkında")
        self.set_default_size(400, 360)
        self.set_resizable(False)

        self._build_ui()

    def _build_ui(self) -> None:
        toolbar_view = Adw.ToolbarView()

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="Hakkında", subtitle=""))
        toolbar_view.add_top_bar(header)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        outer.set_valign(Gtk.Align.CENTER)
        outer.set_halign(Gtk.Align.CENTER)
        outer.set_margin_top(24)
        outer.set_margin_bottom(28)
        outer.set_margin_start(28)
        outer.set_margin_end(28)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)

        if self._icon_path and self._icon_path.exists():
            icon_img = Gtk.Image.new_from_file(str(self._icon_path))
        else:
            icon_img = Gtk.Image.new_from_icon_name("system-software-install-symbolic")
        icon_img.set_pixel_size(96)
        card.append(icon_img)

        name_lbl = Gtk.Label(label=__app_name__)
        name_lbl.add_css_class("title-2")
        name_lbl.set_justify(Gtk.Justification.CENTER)
        card.append(name_lbl)

        version_badge = Gtk.Label(label=f"Sürüm {__version__}")
        version_badge.add_css_class("badge")
        version_badge.add_css_class("badge-flatpak")
        version_badge.set_halign(Gtk.Align.CENTER)
        card.append(version_badge)

        desc_lbl = Gtk.Label(
            label="Linux için evrensel paket kurucu ve temiz uygulama yöneticisi."
        )
        desc_lbl.add_css_class("dim-label")
        desc_lbl.set_wrap(True)
        desc_lbl.set_max_width_chars(36)
        desc_lbl.set_justify(Gtk.Justification.CENTER)
        desc_lbl.set_margin_top(4)
        card.append(desc_lbl)

        github_btn = Gtk.LinkButton.new_with_label(GITHUB_URL, GITHUB_URL)
        github_btn.set_halign(Gtk.Align.CENTER)
        github_btn.set_margin_top(6)
        card.append(github_btn)

        outer.append(card)
        toolbar_view.set_content(outer)
        self.set_content(toolbar_view)
