# main.py - OilWatch entry point. Routes by argument:
#   (no args)  -> open the GUI (or the setup wizard on first run)
#   --run      -> headless: check oil, notify per settings, log, exit (used by the task)
#   --setup    -> force the setup wizard
"""Single entry point so the same executable serves the window AND the scheduled
run. Keep this file tiny - it only routes; the work lives in engine.py / ui.py.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys

import config


def _setup_logging():
    """Rotating log at %APPDATA%\\OilWatch\\oilwatch.log (max ~1 MB, 2 backups)."""
    config.ensure_dir()
    handler = logging.handlers.RotatingFileHandler(
        config.LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler],
                        format="%(asctime)s %(levelname)s %(message)s")


def run_headless() -> int:
    """The scheduled task path: compute status, deliver notifications, log, exit."""
    _setup_logging()
    import engine
    settings = config.load_settings()
    if not settings.get("configured"):
        logging.warning("--run called but app is not configured yet; nothing to do.")
        return 0
    logging.info("Headless run starting (source=%s, tail=%s).",
                 settings.get("source"), settings.get("tail"))
    result = engine.check_oil(settings, send=True, verbose=False)
    if result["ok"]:
        logging.info("OK tier=%s hours_since=%.1f remaining=%.1f flights=%d "
                     "desktop=%s email=%s", result["tier"], result["hours_since"],
                     result["remaining"], result["flights_counted"],
                     result["notified_desktop"], result["emailed"])
        # Cache the latest result so the GUI can show "last checked" instantly.
        try:
            import json
            import os
            with open(os.path.join(config.APP_DIR, "last_result.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(result, fh, indent=2)
        except Exception:
            pass
        return 0
    logging.error("Run failed: %s", result["error"])
    return 1


def main() -> int:
    args = set(sys.argv[1:])
    if "--run" in args:
        return run_headless()
    # GUI path (also handles --setup by forcing the wizard).
    import ui
    return ui.launch(force_setup="--setup" in args)


if __name__ == "__main__":
    sys.exit(main())
