"""UPM Adw.Application ve ana pencere yönetimi."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk

from upm import __app_id__, __app_name__
from upm.backends import BackendManager
from upm.config import AppSettings, apply_theme, load_settings
from upm.ui.about_window import AboutWindow
from upm.ui.install_view import InstallView
from upm.ui.manage_view import ManageView
from upm.ui.settings_window import SettingsWindow

_APP_CSS = """
.badge {
    font-size: 0.78em;
    font-weight: 700;
    padding: 3px 9px;
    border-radius: 999px;
    letter-spacing: 0.02em;
}
.badge-deb {
    background-color: alpha(#d70a53, 0.14);
    color: #b80846;
}
.badge-flatpak {
    background-color: alpha(#3584e4, 0.15);
    color: #1c71d8;
}
.badge-appimage {
    background-color: alpha(#26a269, 0.15);
    color: #1d8354;
}
.badge-rpm {
    background-color: alpha(#e66100, 0.15);
    color: #c64600;
}
.badge-snap {
    background-color: alpha(#9141ac, 0.15);
    color: #813d9c;
}
.badge-script {
    background-color: alpha(#e5a50a, 0.18);
    color: #9c6a00;
}
.badge-other {
    background-color: alpha(@window_fg_color, 0.10);
    color: alpha(@window_fg_color, 0.78);
}
.badge-root {
    background-color: alpha(#e01b24, 0.15);
    color: #c01c28;
}
.action-bar-card {
    background-color: @card_bg_color;
    border-radius: 14px;
    padding: 10px 16px;
    box-shadow: 0 2px 10px alpha(black, 0.12);
    border: 1px solid alpha(@window_fg_color, 0.08);
}
.warning-card {
    background-color: alpha(#f5c211, 0.15);
    border: 1px solid alpha(#e5a50a, 0.45);
    border-radius: 12px;
    padding: 12px 14px;
}
"""


def find_app_icon_path() -> Optional[Path]:
    """Uygulamanın vektör simge dosyasını (io.github.upm.svg) bulur."""
    candidates = [
        Path(__file__).resolve().parent.parent / "data" / "io.github.upm.svg",
        Path("/app/share/upm/data/io.github.upm.svg"),
        Path("/usr/share/upm/data/io.github.upm.svg"),
        Path.home() / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "io.github.upm.svg",
        Path("/usr/share/icons/hicolor/scalable/apps/io.github.upm.svg"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


class UPMApplication(Adw.Application):
    """Universal Package Manager (UPM) ana GTK4/Libadwaita uygulaması."""

    def __init__(self, initial_file: Optional[Path] = None) -> None:
        super().__init__(
            application_id=__app_id__,
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self._initial_file = initial_file
        self._backend_manager = BackendManager()
        self._settings: AppSettings = load_settings()
        self._icon_path = find_app_icon_path()
        self._css_loaded = False
        self._manage_view: Optional[ManageView] = None
        self._settings_window: Optional[SettingsWindow] = None
        self._about_window: Optional[AboutWindow] = None

        self._register_actions()

    def _register_actions(self) -> None:
        settings_action = Gio.SimpleAction.new("settings", None)
        settings_action.connect("activate", self._on_open_settings)
        self.add_action(settings_action)

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_open_about)
        self.add_action(about_action)

    def do_activate(self) -> None:
        apply_theme(self._settings.theme)
        self._ensure_css()

        window = Adw.ApplicationWindow(application=self)
        window.set_title(__app_name__)

        if self._initial_file is not None:
            # Mod 2: Kurulum Modu
            window.set_default_size(680, 620)
            view = InstallView(
                window=window,
                backend_manager=self._backend_manager,
                file_path=self._initial_file,
                icon_path=self._icon_path,
            )
            window.set_content(view)
        else:
            # Mod 1: Yönetim ve Kaldırma Modu
            window.set_default_size(900, 660)
            self._manage_view = ManageView(
                window=window,
                backend_manager=self._backend_manager,
                icon_path=self._icon_path,
                settings=self._settings,
            )
            window.set_content(self._manage_view)

        window.present()

    def _on_open_settings(self, _action: Gio.SimpleAction, _param: object) -> None:
        if self._settings_window is not None:
            self._settings_window.present()
            return

        win = SettingsWindow(
            application=self,
            settings=self._settings,
            icon_path=self._icon_path,
            on_repos_changed=self._on_repos_changed,
        )
        win.connect("close-request", self._on_settings_closed)
        self._settings_window = win
        win.present()

    def _on_settings_closed(self, _win: SettingsWindow) -> bool:
        self._settings_window = None
        return False

    def _on_open_about(self, _action: Gio.SimpleAction, _param: object) -> None:
        if self._about_window is not None:
            self._about_window.present()
            return

        win = AboutWindow(
            application=self,
            icon_path=self._icon_path,
        )
        win.connect("close-request", self._on_about_closed)
        self._about_window = win
        win.present()

    def _on_about_closed(self, _win: AboutWindow) -> bool:
        self._about_window = None
        return False

    def _on_repos_changed(self) -> None:
        if self._manage_view is not None:
            self._manage_view.refresh_apps()

    def _ensure_css(self) -> None:
        if self._css_loaded:
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        provider = Gtk.CssProvider()
        provider.load_from_string(_APP_CSS)
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self._css_loaded = True
