# scheduler.py - register/remove the per-user Windows Scheduled Task.
"""OilWatch installs ONE Windows Scheduled Task named "OilWatch" that launches the
app in headless mode (OilWatch.exe --run) on the pilot's chosen cadence. We shell
out to schtasks.exe (no admin needed for a per-user task) rather than pull in a
heavier dependency.

The task action is the running executable + " --run". When running from source
(python), it's pythonw.exe main.py --run; when frozen (PyInstaller), it's the exe.
"""
from __future__ import annotations

import subprocess
import sys

TASK_NAME = "OilWatch"


def _run_command() -> str:
    """The command the task should execute, quoted for schtasks /TR."""
    if getattr(sys, "frozen", False):
        # PyInstaller build: the exe itself, in --run mode.
        return f'"{sys.executable}" --run'
    # Dev/source: use pythonw.exe (no console window) on main.py.
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    import os
    main_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
    return f'"{pyw}" "{main_py}" --run'


def register(settings: dict) -> tuple[bool, str]:
    """Create/replace the scheduled task from settings. Returns (ok, message)."""
    when = []
    if settings.get("schedule_kind") == "every_n_days":
        n = int(settings.get("schedule_every_days", 7))
        when = ["/SC", "DAILY", "/MO", str(max(1, n))]
    else:
        day = (settings.get("schedule_day") or "MON").upper()
        when = ["/SC", "WEEKLY", "/D", day]
    start_time = settings.get("schedule_time", "07:00")

    cmd = ["schtasks", "/Create", "/TN", TASK_NAME, *when, "/ST", start_time,
           "/F", "/TR", _run_command()]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            return True, "Scheduled task created."
        return False, (out.stderr or out.stdout or "schtasks failed").strip()
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def unregister() -> tuple[bool, str]:
    """Delete the scheduled task (used by Settings changes and the uninstaller)."""
    try:
        out = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                             capture_output=True, text=True, timeout=30)
        return (out.returncode == 0), (out.stderr or out.stdout or "").strip()
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def exists() -> bool:
    """True if the OilWatch task is currently registered."""
    try:
        out = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME],
                             capture_output=True, text=True, timeout=30)
        return out.returncode == 0
    except Exception:
        return False
