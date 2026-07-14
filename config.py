# config.py - settings + secrets for the OilWatch desktop app.
"""Where OilWatch stores what it knows.

Two stores, on purpose:
  * Non-secret SETTINGS -> %APPDATA%\\OilWatch\\settings.json   (a plain dict)
  * SECRETS (ForeFlight password, SMTP app password) -> the Windows Credential
    Manager via the `keyring` library. Secrets NEVER touch settings.json, the log,
    or the console.

The settings dict shape is the single source of truth that engine.py, ui.py and the
scheduled --run all share. See DEFAULTS below for every key and its meaning.
"""
from __future__ import annotations

import json
import os

import keyring

# keyring "service" namespace + the two secret keys we store under it.
KEYRING_SERVICE = "OilWatch"
KEY_FF_PASSWORD = "foreflight_password"
KEY_SMTP_PASSWORD = "smtp_password"

# %APPDATA%\OilWatch\  (falls back to the user home if APPDATA is unset).
APP_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "OilWatch")
SETTINGS_PATH = os.path.join(APP_DIR, "settings.json")
LOG_PATH = os.path.join(APP_DIR, "oilwatch.log")

# Every setting the app understands, with safe defaults. The wizard fills these in.
DEFAULTS = {
    "configured": False,            # True once the setup wizard has completed
    "source": "foreflight",         # "foreflight" (auto-login) | "csv" (user file)
    "csv_path": "",                 # path to a ForeFlight export when source=="csv"
    "foreflight_user": "",          # ForeFlight username (password is in keyring)
    "tail": "",                     # aircraft tail to track, e.g. N2552X
    "oil_date": "",                 # ISO date of the last oil change, e.g. 2026-05-15
    "interval_hours": 50.0,         # oil-change interval
    "due_soon_remaining_hours": 10.0,
    "due_remaining_hours": 5.0,
    "notify_desktop": True,         # Windows pop-up (zero setup, default on)
    "notify_email": False,          # email digest (opt-in)
    "email_to": "",
    "email_cc": "",
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",                # usually == email_to (password is in keyring)
    "smtp_use_tls": True,
    "schedule_kind": "weekly",      # "weekly" | "every_n_days"
    "schedule_day": "MON",          # MON..SUN, used when schedule_kind=="weekly"
    "schedule_every_days": 7,       # used when schedule_kind=="every_n_days"
    "schedule_time": "07:00",       # HH:MM 24h local
    "start_at_login": False,
}


def ensure_dir() -> None:
    """Create %APPDATA%\\OilWatch\\ if it doesn't exist yet."""
    os.makedirs(APP_DIR, exist_ok=True)


def load_settings() -> dict:
    """Return the saved settings merged over DEFAULTS (so new keys always exist)."""
    data = dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as fh:
            data.update(json.load(fh))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return data


def save_settings(settings: dict) -> None:
    """Persist settings.json (secrets are never included - they live in keyring)."""
    ensure_dir()
    clean = {k: settings[k] for k in DEFAULTS if k in settings}
    with open(SETTINGS_PATH, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, indent=2)


# --- secrets (Windows Credential Manager) ---------------------------------

def set_foreflight_password(pw: str) -> None:
    keyring.set_password(KEYRING_SERVICE, KEY_FF_PASSWORD, pw or "")


def get_foreflight_password() -> str:
    return keyring.get_password(KEYRING_SERVICE, KEY_FF_PASSWORD) or ""


def set_smtp_password(pw: str) -> None:
    keyring.set_password(KEYRING_SERVICE, KEY_SMTP_PASSWORD, pw or "")


def get_smtp_password() -> str:
    return keyring.get_password(KEYRING_SERVICE, KEY_SMTP_PASSWORD) or ""


def wipe_secrets() -> None:
    """Delete both stored credentials (used by the uninstaller's 'wipe' option)."""
    for key in (KEY_FF_PASSWORD, KEY_SMTP_PASSWORD):
        try:
            keyring.delete_password(KEYRING_SERVICE, key)
        except keyring.errors.PasswordDeleteError:
            pass


# SMTP host/port presets the wizard offers per email provider.
EMAIL_PROVIDERS = {
    "Gmail": {"smtp_host": "smtp.gmail.com", "smtp_port": 587,
              "help": "https://support.google.com/accounts/answer/185833"},
    "Outlook/Office365": {"smtp_host": "smtp.office365.com", "smtp_port": 587,
                          "help": "https://support.microsoft.com/en-us/account-billing/5896805"},
    "Yahoo": {"smtp_host": "smtp.mail.yahoo.com", "smtp_port": 587,
              "help": "https://help.yahoo.com/kb/SLN15241.html"},
    "Other": {"smtp_host": "", "smtp_port": 587, "help": ""},
}
