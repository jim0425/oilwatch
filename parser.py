# Run with: python parser.py <export.csv>   (standalone dump of parsed N2552X rows)
"""parser.py - read a ForeFlight Logbook CSV export and pull out flight rows.

ForeFlight exports a single CSV that contains TWO stacked tables:

    ForeFlight Logbook Import,<instruction text>,...
    (blank)
    Aircraft Table,,,...
    AircraftID,EquipmentType,TypeCode,Year,Make,Model,...      <- aircraft header
    N2552X,aircraft,C182,...                                   <- aircraft rows
    (blank)
    Flights Table,,,...
    Date,AircraftID,From,To,Route,TimeOut,...,TotalTime,PIC,...  <- flights header
    2026-05-18,N2552X,KBDU,KBJC,,,,,,,,3.4,3.4,...               <- flight rows

We do NOT hard-code column positions. We locate the "Flights Table" marker,
take the next non-empty row as the header, map columns by NAME (normalized),
and read flights until the next blank line / next table / EOF. This survives
ForeFlight adding or reordering columns between app versions.

Pure parsing - no network, no email. `inbox.py` hands us the bytes; this turns
them into typed rows.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date
from typing import List, Optional


@dataclass
class Flight:
    raw_date: str
    flight_date: Optional[date]
    aircraft_id: str
    frm: str
    to: str
    total_time: float


def looks_like_foreflight(csv_bytes: bytes) -> bool:
    """True if these bytes look like a ForeFlight logbook export.

    Used by the inbox readers to pick the RIGHT csv attachment by content,
    independent of the email's sender or subject line.
    """
    try:
        head = csv_bytes[:4096].decode("utf-8-sig", errors="replace").lower()
    except Exception:
        return False
    return ("foreflight logbook import" in head) or ("flights table" in head)


def _norm(name: str) -> str:
    """Normalize a header cell for matching: lowercase, strip, drop spaces/underscores."""
    return "".join(ch for ch in (name or "").strip().lower() if ch.isalnum())


def _parse_date(text: str) -> Optional[date]:
    text = (text or "").strip()
    if not text:
        return None
    # ForeFlight uses YYYY-MM-DD, but tolerate a couple of common variants.
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d"):
        try:
            from datetime import datetime
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_float(text: str) -> float:
    text = (text or "").strip()
    if not text:
        return 0.0
    try:
        return float(text)
    except ValueError:
        return 0.0


def _find_flights_table(rows: List[List[str]]) -> int:
    """Return the index of the Flights Table HEADER row, or -1 if not found."""
    for i, row in enumerate(rows):
        first = (row[0] if row else "").strip().lower()
        if first.startswith("flights table"):
            # header is the next row that actually has a "date" column
            for j in range(i + 1, len(rows)):
                if any(_norm(c) == "date" for c in rows[j]):
                    return j
            return -1
    # Fallback: no explicit marker - find any header row containing both
    # "date" and a total-time column.
    for i, row in enumerate(rows):
        norms = {_norm(c) for c in row}
        if "date" in norms and ({"totaltime", "total"} & norms):
            return i
    return -1


def parse_flights(csv_bytes: bytes) -> List[Flight]:
    """Parse the Flights Table out of a ForeFlight export. Returns all flights."""
    text = csv_bytes.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    hdr_idx = _find_flights_table(rows)
    if hdr_idx < 0:
        raise ValueError(
            "Could not find a ForeFlight 'Flights Table' (no Date/TotalTime header). "
            "Is this actually a ForeFlight Logbook CSV export?"
        )

    header = rows[hdr_idx]
    cols = {_norm(name): idx for idx, name in enumerate(header)}

    def col(*candidates: str) -> Optional[int]:
        for c in candidates:
            if c in cols:
                return cols[c]
        return None

    c_date = col("date")
    c_ac = col("aircraftid", "aircraft", "tail", "registration")
    c_from = col("from", "departure")
    c_to = col("to", "destination", "arrival")
    c_total = col("totaltime", "total", "totaltimeofflight", "flighttime")

    if c_date is None or c_ac is None or c_total is None:
        raise ValueError(
            f"ForeFlight flights header missing required columns. "
            f"Found: {list(cols.keys())[:20]}"
        )

    flights: List[Flight] = []
    for row in rows[hdr_idx + 1:]:
        if not row or not any(cell.strip() for cell in row):
            break  # blank line ends the flights block
        first = row[0].strip().lower()
        if first.endswith("table") or first.startswith("foreflight"):
            break  # a new section started

        def get(idx: Optional[int]) -> str:
            return row[idx] if idx is not None and idx < len(row) else ""

        raw_date = get(c_date)
        flights.append(
            Flight(
                raw_date=raw_date,
                flight_date=_parse_date(raw_date),
                aircraft_id=get(c_ac).strip(),
                frm=get(c_from).strip(),
                to=get(c_to).strip(),
                total_time=_parse_float(get(c_total)),
            )
        )
    return flights


def flights_for_tail(flights: List[Flight], tail: str) -> List[Flight]:
    t = (tail or "").strip().lower()
    return [f for f in flights if f.aircraft_id.strip().lower() == t]


def sum_time_since(flights: List[Flight], tail: str, since: date):
    """Sum TotalTime for `tail` flights dated AFTER `since` (the oil-change date).

    Returns (total_hours, included_flights). 'After' is strictly greater than the
    oil-change date - a flight on the oil-change day itself is not counted.
    """
    included = [
        f for f in flights_for_tail(flights, tail)
        if f.flight_date is not None and f.flight_date > since
    ]
    included.sort(key=lambda f: f.flight_date)
    total = round(sum(f.total_time for f in included), 2)
    return total, included


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("usage: python parser.py <foreflight_export.csv> [TAIL]")
        sys.exit(1)
    path = sys.argv[1]
    tail = sys.argv[2] if len(sys.argv) > 2 else "N2552X"
    with open(path, "rb") as fh:
        data = fh.read()
    fl = parse_flights(data)
    mine = flights_for_tail(fl, tail)
    print(f"Parsed {len(fl)} total flights; {len(mine)} for {tail}.")
    for f in mine:
        print(f"  {f.raw_date:>12}  {f.aircraft_id:<8} {f.frm:>5}->{f.to:<5}  {f.total_time:>5.1f} h")
