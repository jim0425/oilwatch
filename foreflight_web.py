# Run with: python foreflight_web.py   (logs in and downloads the logbook CSV)
"""foreflight_web.py - log into ForeFlight Web weekly and pull the logbook CSV.

Jim's chosen model: OilWatch logs into plan.foreflight.com itself, exports the
logbook, and feeds the CSV to the same parser/alert pipeline. No emailed export
needed.

Credentials (from .env ONLY, never logged):
    FOREFLIGHT_USER   ForeFlight username (default jim.kasic@boulderiq.com)
    FOREFLIGHT_PASS   ForeFlight password

Login flow (mapped from the live site 2026-06-29):
    plan.foreflight.com/logbook -> redirects to login.foreflight.com
    React form: email -> "Next" -> password -> submit -> back to /logbook
    (OneTrust cookie banner is dismissed first; account is password-only / no MFA)

Uses Playwright (headless Chromium), ignore_https_errors for the corporate TLS
proxy. On any failure it saves a screenshot + HTML to logs/ for diagnosis and
returns None so run.py can fall back to the emailed-export path (Graph).
"""
from __future__ import annotations

import os
import re
import time

from dotenv import load_dotenv

load_dotenv()

LOGIN_START = "https://plan.foreflight.com/logbook"
HERE = os.path.dirname(os.path.abspath(__file__))
LOGDIR = os.path.join(HERE, "logs")


# --- Playwright browser location (critical for the packaged/frozen app) -------
# A PyInstaller build otherwise looks for Chromium INSIDE the app folder, which is
# empty. Pin Playwright to a stable PER-USER browser cache so (a) it persists across
# app updates and (b) the one-time download in _ensure_chromium() lands somewhere the
# next run can find. %LOCALAPPDATA%\ms-playwright is Playwright's normal default.
_BROWSERS_DIR = os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "ms-playwright")
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", _BROWSERS_DIR)


def _install_chromium(verbose: bool = True) -> None:
    """Download Chromium via Playwright's bundled driver. Works from source AND from a
    frozen PyInstaller build (no python.exe needed). Used on first run / if missing."""
    if verbose:
        print("[ff-web] Setting up the browser engine (one-time, ~1-2 min)...")
    from playwright._impl._driver import compute_driver_executable, get_driver_env
    drv = compute_driver_executable()
    args = list(drv) if isinstance(drv, (list, tuple)) else [drv]
    import subprocess
    subprocess.run([*args, "install", "chromium"], env=get_driver_env(), check=True)


def _launch_chromium(p, verbose: bool = True):
    """Launch headless Chromium, installing it first if this machine doesn't have it."""
    try:
        return p.chromium.launch(headless=True)
    except Exception as exc:
        msg = str(exc).lower()
        if "doesn't exist" in msg or "playwright install" in msg or "executable" in msg:
            _install_chromium(verbose)
            return p.chromium.launch(headless=True)
        raise


def is_configured() -> bool:
    return bool((os.getenv("FOREFLIGHT_PASS") or "").strip())


def _user() -> str:
    return (os.getenv("FOREFLIGHT_USER") or "jim.kasic@boulderiq.com").strip()


def _dump(page, tag: str):
    """Best-effort screenshot + HTML for debugging a failed run."""
    try:
        os.makedirs(LOGDIR, exist_ok=True)
        page.screenshot(path=os.path.join(LOGDIR, f"ff_{tag}.png"), full_page=True)
        with open(os.path.join(LOGDIR, f"ff_{tag}.html"), "w", encoding="utf-8") as fh:
            fh.write(page.content())
    except Exception:
        pass


def get_latest_export(verbose: bool = True):
    from inbox import Export  # reuse the dataclass
    from parser import looks_like_foreflight
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

    user, pw = _user(), os.getenv("FOREFLIGHT_PASS") or ""

    with sync_playwright() as p:
        browser = _launch_chromium(p, verbose=verbose)
        ctx = browser.new_context(ignore_https_errors=True, accept_downloads=True)
        page = ctx.new_page()
        page.set_default_timeout(45000)
        try:
            if verbose:
                print(f"[ff-web] Logging in as {user} ...")
            page.goto(LOGIN_START, wait_until="domcontentloaded", timeout=60000)

            # Dismiss the OneTrust cookie banner if it appears.
            for sel in ("#onetrust-accept-btn-handler", "#onetrust-reject-all-handler"):
                try:
                    page.click(sel, timeout=4000)
                    break
                except PWTimeout:
                    pass

            # --- email step ---
            page.wait_for_selector("input[type=email], input[type=text]", state="visible", timeout=30000)
            page.fill("input[type=email], input[type=text]", user)
            # Click a "Next"/"Continue" button if this is the email-first step.
            try:
                page.get_by_role("button", name=re.compile(r"next|continue", re.I)).first.click(timeout=6000)
            except PWTimeout:
                pass

            # --- password step ---
            page.wait_for_selector("input[type=password]", state="visible", timeout=30000)
            page.fill("input[type=password]", pw)
            try:
                page.get_by_role(
                    "button", name=re.compile(r"log ?in|sign ?in|next|continue|submit", re.I)
                ).first.click(timeout=6000)
            except PWTimeout:
                page.keyboard.press("Enter")

            # --- wait until we're back in the logbook app ---
            try:
                page.wait_for_url(re.compile(r"plan\.foreflight\.com/logbook"), timeout=60000)
            except PWTimeout:
                _dump(page, "after_login")
                if verbose:
                    print(f"[ff-web] Login did not land on /logbook (now at {page.url}). "
                          "Check FOREFLIGHT_PASS / saved logs/ff_after_login.png.")
                return None
            # The logbook is a SPA - 'networkidle' never settles (live sockets),
            # so just let the DOM render and give the app a moment.
            page.wait_for_load_state("domcontentloaded", timeout=30000)
            time.sleep(6)
            if os.getenv("FF_DEBUG"):
                _dump(page, "loggedin")

            # --- trigger the CSV export and capture the download ---
            if verbose:
                print("[ff-web] Logged in. Exporting logbook CSV ...")
            try:
                # 1. Click the "Export" nav link -> opens the "Export all logbook
                #    data?" confirm view (href="#/export").
                try:
                    page.click('a[href="#/export"]', timeout=15000)
                except PWTimeout:
                    page.get_by_role("link", name=re.compile(r"^\s*export\s*$", re.I)).first.click(timeout=15000)
                page.wait_for_selector("text=/export all logbook data/i", timeout=20000)

                # 2. Click the confirm Export button (a.btn in .bottom-buttons) ->
                #    triggers the CSV download.
                with page.expect_download(timeout=90000) as dl:
                    try:
                        page.click(".bottom-buttons a.btn", timeout=15000)
                    except PWTimeout:
                        page.get_by_role("link", name=re.compile(r"^\s*export\s*$", re.I)).last.click(timeout=15000)
                download = dl.value
                tmp = download.path()
                with open(tmp, "rb") as fh:
                    data = fh.read()
                fname = download.suggested_filename or "ForeFlightLogbook.csv"
            except PWTimeout:
                _dump(page, "export")
                if verbose:
                    print("[ff-web] Could not trigger the CSV download (export UI). "
                          "Saved logs/ff_export.png for a look.")
                return None

            if not looks_like_foreflight(data):
                _dump(page, "export")
                if verbose:
                    print(f"[ff-web] Downloaded {fname} ({len(data)} bytes) but it doesn't "
                          "look like a ForeFlight export. Saved diagnostics.")
                return None

            if verbose:
                print(f"[ff-web] Got {fname} ({len(data)} bytes).")
            return Export(
                csv_bytes=data, source="foreflight-web",
                subject="(logbook export)", sender="plan.foreflight.com",
                received=time.strftime("%Y-%m-%d %H:%M"), filename=fname,
            )
        finally:
            ctx.close()
            browser.close()


def _click_first(page, candidates, optional: bool = False):
    """Try a list of (kind, regex) locators; click the first that resolves."""
    from playwright.sync_api import TimeoutError as PWTimeout
    for kind, pat in candidates:
        try:
            rx = re.compile(pat, re.I)
            if kind == "role-tab":
                loc = page.get_by_role("tab", name=rx)
            elif kind == "role-button":
                loc = page.get_by_role("button", name=rx)
            else:
                loc = page.get_by_text(rx)
            loc.first.click(timeout=6000)
            return True
        except PWTimeout:
            continue
    if not optional:
        raise __import__("playwright").sync_api.TimeoutError("no export control matched")
    return False


if __name__ == "__main__":
    if not is_configured():
        print("ForeFlight web not configured: set FOREFLIGHT_PASS (and optionally "
              "FOREFLIGHT_USER) in .env.")
    else:
        exp = get_latest_export()
        print("RESULT:", "none" if not exp else
              f"{exp.source} {exp.filename} ({len(exp.csv_bytes)} bytes)")
