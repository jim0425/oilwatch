# Run with: python inbox.py   (connects with .env and prints the newest export found)
"""inbox.py - fetch the newest ForeFlight Logbook CSV export from Jim's mailbox.

Three ways to get the CSV, in priority order:

  1. LOCAL_CSV  - if set in .env (or OILWATCH_LOCAL_CSV env), read that file off
                  disk instead of touching email. This is how the sample run and
                  every dry-run works WITHOUT any mailbox credentials.
  2. Microsoft Graph - if GRAPH_CLIENT_ID / GRAPH_CLIENT_SECRET / GRAPH_TENANT_ID
                  are present (see graph_inbox.py). Preferred for boulderiq.com.
  3. IMAP       - fallback. Gmail (imap.gmail.com + App Password) or M365
                  (outlook.office365.com). Credentials from .env only.

We never log in to ForeFlight and never store the ForeFlight password - the data
arrives as an emailed .csv attachment, which is all we read.
"""
from __future__ import annotations

import email
import imaplib
import os
from dataclasses import dataclass
from email.header import decode_header, make_header
from typing import List, Optional, Tuple

from dotenv import load_dotenv

load_dotenv()


@dataclass
class Export:
    csv_bytes: bytes
    source: str          # "local" | "graph" | "imap"
    subject: str
    sender: str
    received: str
    filename: str


# --- local file (sample / dry-run) ----------------------------------------

def _local_csv() -> Optional[str]:
    p = (os.getenv("LOCAL_CSV") or os.getenv("OILWATCH_LOCAL_CSV") or "").strip()
    return p or None


def _from_local(path: str) -> Export:
    with open(path, "rb") as fh:
        data = fh.read()
    return Export(
        csv_bytes=data, source="local",
        subject="(local file)", sender="(local file)", received="(local file)",
        filename=os.path.basename(path),
    )


# --- IMAP fallback ---------------------------------------------------------

def _imap_config() -> Optional[dict]:
    host = (os.getenv("IMAP_HOST") or "").strip()
    user = (os.getenv("IMAP_USER") or "").strip()
    pw = os.getenv("IMAP_PASS") or ""
    if not (host and user and pw):
        return None
    return {
        "host": host,
        "port": int(os.getenv("IMAP_PORT", "993") or "993"),
        "user": user,
        "password": pw,
        "folder": (os.getenv("IMAP_FOLDER") or "INBOX").strip(),
        # IMAP search term to locate the export emails. Default matches ForeFlight.
        "from": (os.getenv("FOREFLIGHT_FROM") or "").strip(),
        "subject": (os.getenv("FOREFLIGHT_SUBJECT") or "Logbook").strip(),
    }


def _decode(s) -> str:
    try:
        return str(make_header(decode_header(s or "")))
    except Exception:
        return s or ""


def _csv_attachments(msg) -> List[Tuple[str, bytes]]:
    from parser import looks_like_foreflight
    out = []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        fname = _decode(part.get_filename() or "")
        ctype = (part.get_content_type() or "").lower()
        if fname.lower().endswith(".csv") or ctype in ("text/csv", "application/csv"):
            payload = part.get_payload(decode=True)
            # Content sniff: only a genuine ForeFlight logbook export counts.
            if payload and looks_like_foreflight(payload):
                out.append((fname or "export.csv", payload))
    return out


def _from_imap(cfg: dict) -> Optional[Export]:
    M = imaplib.IMAP4_SSL(cfg["host"], cfg["port"])
    try:
        M.login(cfg["user"], cfg["password"])
        M.select(cfg["folder"])

        criteria = []
        if cfg["from"]:
            criteria += ["FROM", cfg["from"]]
        if cfg["subject"]:
            criteria += ["SUBJECT", cfg["subject"]]
        if not criteria:
            criteria = ["ALL"]

        typ, data = M.search(None, *criteria)
        if typ != "OK" or not data or not data[0]:
            # widen the search if the filtered one found nothing
            typ, data = M.search(None, "ALL")
        ids = data[0].split() if data and data[0] else []
        # newest first
        for num in reversed(ids):
            typ, msg_data = M.fetch(num, "(RFC822)")
            if typ != "OK":
                continue
            msg = email.message_from_bytes(msg_data[0][1])
            atts = _csv_attachments(msg)
            if atts:
                fname, payload = atts[0]
                return Export(
                    csv_bytes=payload, source="imap",
                    subject=_decode(msg.get("Subject")),
                    sender=_decode(msg.get("From")),
                    received=_decode(msg.get("Date")),
                    filename=fname,
                )
        return None
    finally:
        try:
            M.logout()
        except Exception:
            pass


# --- public entry point ----------------------------------------------------

def get_latest_export(verbose: bool = True) -> Optional[Export]:
    """Return the newest ForeFlight CSV export, or None if none is reachable."""
    local = _local_csv()
    if local:
        if not os.path.exists(local):
            raise FileNotFoundError(f"LOCAL_CSV points to a missing file: {local}")
        if verbose:
            print(f"[inbox] LOCAL_CSV set -> reading {local} (no mailbox accessed).")
        return _from_local(local)

    # ForeFlight Web login (primary, when a password is configured): log in and
    # download the logbook CSV directly. Falls through to email if it fails.
    try:
        import foreflight_web
        if foreflight_web.is_configured():
            if verbose:
                print("[inbox] Using ForeFlight Web login (FOREFLIGHT_PASS configured).")
            exp = foreflight_web.get_latest_export(verbose=verbose)
            if exp:
                return exp
            if verbose:
                print("[inbox] ForeFlight Web login returned nothing - "
                      "falling back to the emailed export (Graph/IMAP).")
    except ImportError:
        pass

    # Microsoft Graph (fallback: read the last emailed/auto-exported CSV)
    try:
        import graph_inbox
        if graph_inbox.is_configured():
            if verbose:
                print("[inbox] Using Microsoft Graph (GRAPH_* configured).")
            return graph_inbox.get_latest_export(verbose=verbose)
    except ImportError:
        pass

    cfg = _imap_config()
    if cfg:
        if verbose:
            print(f"[inbox] Using IMAP {cfg['user']}@{cfg['host']} folder={cfg['folder']}.")
        return _from_imap(cfg)

    if verbose:
        print("[inbox] No mailbox configured (no LOCAL_CSV, no GRAPH_*, no IMAP_*).")
        print("        See CREDENTIALS-NEEDED.md to enable real email fetch.")
    return None


if __name__ == "__main__":
    exp = get_latest_export()
    if not exp:
        print("No export found.")
    else:
        print(f"source   : {exp.source}")
        print(f"subject  : {exp.subject}")
        print(f"from     : {exp.sender}")
        print(f"received : {exp.received}")
        print(f"filename : {exp.filename}")
        print(f"bytes    : {len(exp.csv_bytes)}")
