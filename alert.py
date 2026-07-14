# Run with: imported by run.py  (SMTP transport + digest builder)
"""alert.py - build the OilWatch status digest and email it (or dry-run print).

Transport is lifted straight from the CO-SOS-Tracker alert.py that already
delivers Jim's mail through M365 (smtp.office365.com:587, STARTTLS, with an
unverified-context retry for the TLS-intercepting proxy). Differences here:

  * DRY_RUN gate: even with SMTP configured, NOTHING is sent unless DRY_RUN=false
    in .env. Every call prints a loud banner showing the active send mode.
  * CC support: ALERT_CC (or oil_changes.json alert_cc) is honored.

All credentials come from .env only - never hardcoded, never logged.
"""
from __future__ import annotations

import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage

from dotenv import load_dotenv

import oil

load_dotenv()


def _dry_run() -> bool:
    # DRY_RUN defaults TRUE. Only the explicit strings below turn real sending on.
    return (os.getenv("DRY_RUN", "true").strip().lower() not in ("0", "false", "no", "off"))


def _banner(dry: bool, will_send: bool) -> None:
    bar = "#" * 64
    mode = "DRY RUN - no email will be sent" if dry else "LIVE - real email WILL be sent"
    print(bar)
    print(f"#  OilWatch send mode: {mode}")
    if not dry and will_send:
        print("#  (DRY_RUN=false in .env) -> delivering for real")
    elif dry and will_send:
        print("#  Escalation/forced -> would send, but DRY_RUN is on. Preview only.")
    print(bar)


def build_digest(status: oil.Status, included, cfg: oil.Config, export=None):
    """Return (subject, body). `included` is the list of counted Flight rows."""
    tier = status.tier
    label = oil.LABEL.get(tier, tier)
    od = status.oil_date.isoformat() if status.oil_date else "(none logged)"

    subject = (f"[OilWatch] {cfg.tail}: {status.hours_since:.1f}h since oil "
               f"({status.remaining:+.1f}h to {cfg.interval_hours:.0f}h) - {label}")

    L = []
    L.append(f"OilWatch - {cfg.tail} oil-change monitor")
    L.append(f"Generated {datetime.now():%Y-%m-%d %H:%M}")
    L.append("=" * 60)
    L.append("")
    L.append(f"  STATUS         : {oil.EMOJI.get(tier,'')} {label}")
    L.append(f"  Last oil change: {od}")
    L.append(f"  Hours since    : {status.hours_since:.1f} h")
    L.append(f"  Interval       : {cfg.interval_hours:.0f} h")
    L.append(f"  Remaining      : {status.remaining:.1f} h"
             + ("  (OVERDUE)" if status.remaining <= 0 else ""))
    L.append(f"  Flights counted: {status.flights_counted}")
    if export is not None:
        L.append(f"  Source export  : {export.filename}  [{export.source}]  {export.received}")
    L.append("")

    if tier == oil.OVERDUE:
        L.append("  >> Oil change is OVERDUE. Change it before the next flight.")
    elif tier == oil.DUE:
        L.append("  >> Oil change is DUE now - schedule it immediately.")
    elif tier == oil.DUE_SOON:
        L.append("  >> Oil change due soon - plan it in the next few hours flown.")
    else:
        L.append("  >> Plenty of margin. No action needed.")
    L.append("")

    if included:
        L.append("-" * 60)
        L.append(f"Flights counted since {od} (newest last):")
        for f in included:
            L.append(f"  {f.raw_date:>12}  {f.frm:>5}->{f.to:<5}  {f.total_time:>5.1f} h")
        L.append(f"  {'':>12}  {'':>5}  {'':>5}  {'-'*5}")
        L.append(f"  {'TOTAL':>12}  {'':>5}  {'':>5}  {status.hours_since:>5.1f} h")
        L.append("")

    L.append("=" * 60)
    L.append("OilWatch logs into ForeFlight read-only once a week, exports your")
    L.append("logbook, and emails this summary. It never files, pays, schedules,")
    L.append("or changes anything in ForeFlight.")
    return subject, "\n".join(L)


def _smtp_config():
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        return None
    user = os.getenv("SMTP_USER", "").strip()
    return {
        "host": host,
        "port": int(os.getenv("SMTP_PORT", "587") or "587"),
        "user": user,
        "password": os.getenv("SMTP_PASS", ""),
        "use_tls": os.getenv("SMTP_USE_TLS", "true").strip().lower() in ("1", "true", "yes"),
        "from": os.getenv("ALERT_FROM", "").strip() or user,
    }


def send_digest(status, included, cfg, export=None, do_send=True):
    """Print the digest; send it via SMTP only if do_send AND DRY_RUN is false.

    `do_send` is the de-dup decision from run.py (escalation or --force). DRY_RUN
    is the master safety gate on top of it.
    """
    subject, body = build_digest(status, included, cfg, export)
    dry = _dry_run()
    _banner(dry, will_send=do_send)

    print(f"\nSubject: {subject}\n")
    print(body)

    if not do_send:
        print("\n[alert] No escalation this run (tier unchanged / OK) - nothing to send.")
        return {"sent": False, "reason": "no escalation", "dry_run": dry}

    if dry:
        print("\n[alert] DRY_RUN is ON - preview only, no email sent. "
              "Set DRY_RUN=false in .env to deliver.")
        return {"sent": False, "reason": "dry_run", "dry_run": True}

    cfg_smtp = _smtp_config()
    if not cfg_smtp:
        print("\n[alert] SMTP not configured in .env - cannot send. Printed above instead.")
        return {"sent": False, "reason": "smtp not configured", "dry_run": False}

    to_addr = cfg.alert_to or cfg_smtp["from"]
    cc_addr = cfg.alert_cc or os.getenv("ALERT_CC", "").strip()

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg_smtp["from"]
    msg["To"] = to_addr
    if cc_addr:
        msg["Cc"] = cc_addr
    msg.set_content(body)
    recipients = [a for a in [to_addr] + ([cc_addr] if cc_addr else []) if a]

    def _deliver(ctx):
        if cfg_smtp["use_tls"]:
            with smtplib.SMTP(cfg_smtp["host"], cfg_smtp["port"], timeout=30) as s:
                s.starttls(context=ctx)
                if cfg_smtp["user"]:
                    s.login(cfg_smtp["user"], cfg_smtp["password"])
                s.send_message(msg, to_addrs=recipients)
        else:
            with smtplib.SMTP_SSL(cfg_smtp["host"], cfg_smtp["port"], timeout=30, context=ctx) as s:
                if cfg_smtp["user"]:
                    s.login(cfg_smtp["user"], cfg_smtp["password"])
                s.send_message(msg, to_addrs=recipients)

    try:
        try:
            _deliver(ssl.create_default_context())
        except ssl.SSLError:
            print("[alert] TLS verification failed (intercepting proxy) - "
                  "retrying with relaxed certificate check.")
            _deliver(ssl._create_unverified_context())
    except Exception as exc:
        print(f"[alert] FAILED to send email: {exc}")
        return {"sent": False, "reason": f"smtp error: {exc}", "dry_run": False}

    print(f"\n[alert] Sent OilWatch digest to {to_addr}"
          + (f" (cc {cc_addr})" if cc_addr else "") + ".")
    return {"sent": True, "to": to_addr, "cc": cc_addr, "dry_run": False}
