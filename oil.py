# Run with: python -m unittest test_oil   (this module is pure logic - no network)
"""oil.py - the 50-hour oil-change math + tiered classification + de-dup engine.

Mirrors deadlines.py from the CO-SOS-Tracker: pure, unit-testable, no I/O beyond
reading the JSON config. The watcher computes hours flown since the latest oil
change and classifies a tier; the de-dup engine decides whether an escalation
email should actually go out this run.

    OK         remaining > due_soon_remaining_hours
    DUE_SOON   remaining <= due_soon_remaining_hours
    DUE        remaining <= due_remaining_hours
    OVERDUE    hours_since >= interval_hours  (remaining <= 0)

De-dup rule (acceptance criterion #2):
  * An escalation email is sent only when the tier ENTERS a new action tier that
    has not already been alerted for the CURRENT oil cycle.
  * Logging a new oil change (a newer date in oil_changes.json) RESETS the cycle,
    so the next time the aircraft creeps back into DUE_SOON it alerts again.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))

# --- tier labels (ordered least -> most urgent) ---
OK = "OK"
DUE_SOON = "DUE_SOON"
DUE = "DUE"
OVERDUE = "OVERDUE"

ACTION_TIERS = (DUE_SOON, DUE, OVERDUE)
_RANK = {OK: 0, DUE_SOON: 1, DUE: 2, OVERDUE: 3}

LABEL = {
    OK: "OK",
    DUE_SOON: "DUE SOON",
    DUE: "DUE",
    OVERDUE: "OVERDUE",
}
EMOJI = {OK: "[ OK ]", DUE_SOON: "[DUE SOON]", DUE: "[ DUE ]", OVERDUE: "[OVERDUE]"}


@dataclass
class Config:
    tail: str
    interval_hours: float
    due_soon_remaining_hours: float
    due_remaining_hours: float
    alert_to: str
    alert_cc: str
    oil_changes: List[dict]

    @property
    def latest_oil_date(self) -> Optional[date]:
        dates = []
        for oc in self.oil_changes:
            try:
                dates.append(date.fromisoformat(str(oc.get("date")).strip()))
            except (ValueError, AttributeError):
                continue
        return max(dates) if dates else None


def load_config(path: Optional[str] = None) -> Config:
    path = path or os.path.join(HERE, "oil_changes.json")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return Config(
        tail=data.get("tail", "N2552X"),
        interval_hours=float(data.get("interval_hours", 50.0)),
        due_soon_remaining_hours=float(data.get("due_soon_remaining_hours", 10.0)),
        due_remaining_hours=float(data.get("due_remaining_hours", 5.0)),
        alert_to=data.get("alert_to", "jim.kasic@boulderiq.com"),
        alert_cc=data.get("alert_cc", ""),
        oil_changes=data.get("oil_changes", []),
    )


@dataclass
class Status:
    tail: str
    oil_date: Optional[date]
    hours_since: float
    interval_hours: float
    remaining: float        # interval - hours_since (can go negative)
    tier: str
    flights_counted: int


def classify(hours_since: float, cfg: Config) -> str:
    remaining = cfg.interval_hours - hours_since
    if remaining <= 0:
        return OVERDUE
    if remaining <= cfg.due_remaining_hours:
        return DUE
    if remaining <= cfg.due_soon_remaining_hours:
        return DUE_SOON
    return OK


def assess(hours_since: float, flights_counted: int, cfg: Config) -> Status:
    remaining = round(cfg.interval_hours - hours_since, 2)
    return Status(
        tail=cfg.tail,
        oil_date=cfg.latest_oil_date,
        hours_since=round(hours_since, 2),
        interval_hours=cfg.interval_hours,
        remaining=remaining,
        tier=classify(hours_since, cfg),
        flights_counted=flights_counted,
    )


def needs_action(tier: str) -> bool:
    return tier in ACTION_TIERS


def is_escalation(tier: str, prev_tier: Optional[str]) -> bool:
    """True if `tier` is a more urgent action tier than what we last alerted."""
    if not needs_action(tier):
        return False
    return _RANK.get(tier, 0) > _RANK.get(prev_tier or OK, 0)


# --- persisted state / de-dup ---------------------------------------------

def load_state(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError):
        return {}


def reconcile_state(state: dict, status: Status) -> dict:
    """Reset the alerted tier when a NEW oil change was logged (date changed)."""
    cur_oil = status.oil_date.isoformat() if status.oil_date else None
    if state.get("oil_date") != cur_oil:
        # new oil cycle -> forget what we alerted previously
        return {"oil_date": cur_oil, "alerted_tier": None}
    return state


def should_alert(state: dict, status: Status, force: bool = False) -> bool:
    if force:
        return True
    return is_escalation(status.tier, state.get("alerted_tier"))


def update_state(state: dict, status: Status, sent: bool) -> dict:
    state = dict(state)
    state["oil_date"] = status.oil_date.isoformat() if status.oil_date else None
    if sent and needs_action(status.tier):
        state["alerted_tier"] = status.tier
    state.setdefault("alerted_tier", state.get("alerted_tier"))
    state["hours_since"] = status.hours_since
    state["remaining"] = status.remaining
    state["tier"] = status.tier
    state["last_run"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    return state


def save_state(path: str, state: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
