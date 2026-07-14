# engine.py - the one function the GUI and the scheduled --run both call.
"""OilWatch engine: turn a settings dict into an oil-status result (and optionally
notify). This wraps the proven personal-OilWatch modules (parser, oil, alert,
foreflight_web) WITHOUT changing their behavior.

Design: the rest of the app never imports parser/oil/alert directly - it calls
check_oil(settings, send=...) and renders the returned dict. That keeps the engine
swappable and the UI dumb.

Credentials: this module bridges the app's keyring-based secrets to the engine
modules, which read FOREFLIGHT_*/SMTP_* from the environment. We set those env vars
in-process (never to disk, never logged) just before delegating.
"""
from __future__ import annotations

import os
from datetime import date, datetime

import oil
import parser as ff_parser

import config


def _build_config(settings: dict) -> oil.Config:
    """Construct an oil.Config from the app settings (no oil_changes.json needed)."""
    return oil.Config(
        tail=settings.get("tail", "").strip(),
        interval_hours=float(settings.get("interval_hours", 50.0)),
        due_soon_remaining_hours=float(settings.get("due_soon_remaining_hours", 10.0)),
        due_remaining_hours=float(settings.get("due_remaining_hours", 5.0)),
        alert_to=settings.get("email_to", "").strip(),
        alert_cc=settings.get("email_cc", "").strip(),
        oil_changes=[{"date": settings.get("oil_date", "").strip()}],
    )


def _get_export(settings: dict, verbose: bool):
    """Fetch the logbook CSV per the chosen source. Returns an inbox.Export or raises."""
    source = settings.get("source", "foreflight")
    if source == "csv":
        path = (settings.get("csv_path") or "").strip()
        if not path or not os.path.exists(path):
            raise FileNotFoundError("No logbook CSV selected (or the file is missing).")
        with open(path, "rb") as fh:
            data = fh.read()
        if not ff_parser.looks_like_foreflight(data):
            raise ValueError("That file doesn't look like a ForeFlight logbook export.")
        from inbox import Export
        return Export(csv_bytes=data, source="csv", subject="(local file)",
                      sender="(local file)", received="(local file)",
                      filename=os.path.basename(path))

    # source == "foreflight": bridge keyring creds -> env vars foreflight_web reads.
    os.environ["FOREFLIGHT_USER"] = settings.get("foreflight_user", "").strip()
    os.environ["FOREFLIGHT_PASS"] = config.get_foreflight_password()
    import foreflight_web
    exp = foreflight_web.get_latest_export(verbose=verbose)
    if exp is None:
        raise RuntimeError("ForeFlight login/export failed (check username + password).")
    return exp


def check_oil(settings: dict, *, send: bool, verbose: bool = False) -> dict:
    """Compute N-hour oil status for the configured aircraft, optionally notifying.

    Args:
        settings: the app settings dict (see config.DEFAULTS for keys).
        send:     if True, deliver notifications (desktop pop-up and/or email) per
                  settings; if False, compute + return status only (used by the GUI's
                  "Check Now", which paints the result itself).
        verbose:  if True, print progress (used by the headless --run for the log).

    Returns the result dict documented in the build spec: ok/error/tier/hours_since/
    remaining/interval/flights_counted/flights[]/source_label/ran_at/notified_desktop/
    emailed. Never raises - failures come back as {"ok": False, "error": "..."}.
    """
    ran_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    result = {
        "ok": False, "error": "", "tier": "",
        "hours_since": 0.0, "remaining": 0.0,
        "interval": float(settings.get("interval_hours", 50.0)),
        "flights_counted": 0, "flights": [],
        "source_label": "", "ran_at": ran_at,
        "notified_desktop": False, "emailed": False,
    }
    try:
        cfg = _build_config(settings)
        if not cfg.tail:
            raise ValueError("No aircraft tail set.")
        oil_date = cfg.latest_oil_date
        if not oil_date:
            raise ValueError("No valid oil-change date set.")

        export = _get_export(settings, verbose)
        flights = ff_parser.parse_flights(export.csv_bytes)
        total, included = ff_parser.sum_time_since(flights, cfg.tail, oil_date)
        status = oil.assess(total, len(included), cfg)

        result.update(
            ok=True,
            tier=status.tier,
            hours_since=status.hours_since,
            remaining=status.remaining,
            interval=cfg.interval_hours,
            flights_counted=status.flights_counted,
            flights=[{"date": f.raw_date, "from": f.frm, "to": f.to,
                      "hours": f.total_time} for f in included],
            source_label=(f"csv:{export.filename}" if export.source == "csv"
                          else "foreflight-web"),
        )

        if send:
            if settings.get("notify_desktop", True):
                result["notified_desktop"] = _notify_desktop(status, cfg)
            if settings.get("notify_email", False):
                result["emailed"] = _send_email(status, included, cfg, export, settings)
    except Exception as exc:  # never bubble a raw exception to the UI/task
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def _notify_desktop(status, cfg) -> bool:
    """Fire a Windows desktop notification with the current status. Best-effort."""
    try:
        from notify import notify
        title = f"OilWatch - {cfg.tail}: {oil.LABEL.get(status.tier, status.tier)}"
        msg = (f"{status.hours_since:.1f} h since oil, {status.remaining:.1f} h to "
               f"{cfg.interval_hours:.0f} h.")
        notify(title, msg)
        return True
    except Exception:
        return False


def _send_email(status, included, cfg, export, settings: dict) -> bool:
    """Send the email digest via alert.py, bridging keyring/settings -> env vars."""
    try:
        os.environ["SMTP_HOST"] = settings.get("smtp_host", "").strip()
        os.environ["SMTP_PORT"] = str(settings.get("smtp_port", 587))
        os.environ["SMTP_USER"] = settings.get("smtp_user", "").strip() or settings.get("email_to", "").strip()
        os.environ["SMTP_PASS"] = config.get_smtp_password()
        os.environ["SMTP_USE_TLS"] = "true" if settings.get("smtp_use_tls", True) else "false"
        os.environ["ALERT_FROM"] = settings.get("email_to", "").strip()
        os.environ["DRY_RUN"] = "false"  # the app's own notify_email flag is the gate
        import importlib
        import alert
        importlib.reload(alert)  # re-read the env we just set
        res = alert.send_digest(status, included, cfg, export=export, do_send=True)
        return bool(res.get("sent"))
    except Exception:
        return False
