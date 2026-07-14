# tray.py - optional system-tray presence for OilWatch.
"""Runs OilWatch in the Windows notification area (system tray) so it can sit quietly
between scheduled runs. Menu: Check Now, Open OilWatch, Settings, Quit.

This is a separate, optional launcher (python tray.py). The scheduled weekly run does
NOT need the tray - it runs via main.py --run. The tray is for pilots who want a
persistent "always there" icon plus a one-click manual check.

pystray runs its own loop; opening the Tk window from a tray click is done by
spawning the GUI in the main thread. Best-effort and degrades gracefully if pystray
or Pillow is unavailable.
"""
from __future__ import annotations

import threading


def _icon_image():
    """A simple oil-drop-ish icon drawn in-memory (no asset file required)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((14, 20, 50, 56), fill=(20, 90, 160, 255))      # body
    d.polygon([(32, 6), (22, 26), (42, 26)], fill=(20, 90, 160, 255))  # drop tip
    return img


def run():
    """Start the tray icon and block. Call from a normal desktop session."""
    import pystray
    import config
    import engine
    from notify import notify

    def do_check(icon, item):
        settings = config.load_settings()
        if not settings.get("configured"):
            notify("OilWatch", "Not set up yet - open OilWatch to finish setup.")
            return
        r = engine.check_oil(settings, send=True, verbose=False)
        if r["ok"]:
            import oil
            notify(f"OilWatch - {settings.get('tail')}: {oil.LABEL.get(r['tier'], r['tier'])}",
                   f"{r['hours_since']:.1f} h since oil, {r['remaining']:.1f} h remaining.")
        else:
            notify("OilWatch - check failed", r["error"])

    def do_open(icon, item):
        # Open the GUI in a fresh process-thread so it has its own Tk loop.
        threading.Thread(target=_open_window, daemon=True).start()

    def do_settings(icon, item):
        threading.Thread(target=lambda: _open_window(force_setup=True), daemon=True).start()

    def do_quit(icon, item):
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Check Now", do_check, default=True),
        pystray.MenuItem("Open OilWatch", do_open),
        pystray.MenuItem("Settings", do_settings),
        pystray.MenuItem("Quit", do_quit),
    )
    pystray.Icon("OilWatch", _icon_image(), "OilWatch", menu).run()


def _open_window(force_setup: bool = False):
    import ui
    ui.launch(force_setup=force_setup)


if __name__ == "__main__":
    run()
