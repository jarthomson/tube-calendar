#!/usr/bin/env python3
"""Build an iCalendar feed of Tube engineering works and strikes.

Sources:
  1. TfL Unified API: planned closures and other disruptions for the chosen
     lines over the next N days (TfL also posts strikes here, usually a few
     days before they happen).
  2. strikes.json: strikes announced further ahead, maintained by hand.

No third-party dependencies, so it runs on a bare GitHub Actions runner.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
API = "https://api.tfl.gov.uk"
STRIKE_WORDS = re.compile(r"\b(strike|industrial action)\b", re.I)


@dataclass
class Event:
    uid: str
    start: datetime  # aware
    end: datetime  # aware
    summary: str
    description: str
    category: str  # "Strike" or "Engineering works" or "Disruption"


# ---------------------------------------------------------------- TfL API

def fetch_line_status(lines: list[str], start: datetime, end: datetime,
                      app_key: str | None = None) -> list[dict]:
    fmt = "%Y-%m-%dT%H:%M:%S"
    path = f"/Line/{','.join(lines)}/Status/{start.strftime(fmt)}/to/{end.strftime(fmt)}"
    params = {"detail": "false"}
    if app_key:
        params["app_key"] = app_key
    url = API + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "tube-calendar"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def parse_tfl_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:  # TfL sometimes omits the offset; it is UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def classify(status: dict, text: str) -> str:
    if STRIKE_WORDS.search(text):
        return "Strike"
    category = (status.get("disruption") or {}).get("category", "")
    severity = status.get("statusSeverityDescription", "")
    if category == "PlannedWork" or "Closure" in severity or "planned" in text.lower():
        return "Engineering works"
    return "Disruption"


def events_from_api(payload: list[dict]) -> list[Event]:
    events: dict[str, Event] = {}
    for line in payload:
        line_name = line.get("name", line.get("id", "Tube"))
        for status in line.get("lineStatuses", []):
            if status.get("statusSeverity") == 10:  # Good Service
                continue
            reason = (status.get("reason")
                      or (status.get("disruption") or {}).get("description")
                      or status.get("statusSeverityDescription", "Disruption")).strip()
            category = classify(status, reason)
            if category == "Disruption":  # live delays, not planned: skip
                continue
            severity = status.get("statusSeverityDescription", "Disruption")
            for period in status.get("validityPeriods", []):
                start = parse_tfl_time(period["fromDate"])
                end = parse_tfl_time(period["toDate"])
                if end <= start:
                    continue
                if category == "Strike":
                    summary = f"🪧 Tube strike ({line_name}: {severity})"
                else:
                    summary = f"🚧 {line_name}: {severity}"
                key = f"{line_name}|{start.isoformat()}|{end.isoformat()}|{reason}"
                uid = hashlib.sha1(key.encode()).hexdigest()[:20] + "@tube-calendar"
                events[uid] = Event(uid, start, end, summary, reason, category)
    return list(events.values())


# ---------------------------------------------------------- manual strikes

def events_from_strikes_file(path: Path) -> list[Event]:
    if not path.exists():
        return []
    out = []
    for item in json.loads(path.read_text()):
        if item.get("called_off"):
            continue
        start = datetime.fromisoformat(item["start"]).replace(tzinfo=LONDON)
        end = datetime.fromisoformat(item["end"]).replace(tzinfo=LONDON)
        title = item.get("title", "Tube strike")
        desc = item.get("notes", "") + "\nCheck tfl.gov.uk before travelling: strikes are sometimes called off."
        uid = f"strike-{start:%Y%m%d%H%M}@tube-calendar"
        out.append(Event(uid, start, end, f"🪧 {title}", desc.strip(), "Strike"))
    return out


def merge(api_events: list[Event], manual: list[Event]) -> list[Event]:
    """Keep TfL's own strike entries; drop a manual strike if TfL already covers it."""
    api_strikes = [e for e in api_events if e.category == "Strike"]
    kept = [m for m in manual
            if not any(a.start < m.end and m.start < a.end for a in api_strikes)]
    return sorted(api_events + kept, key=lambda e: e.start)


# ------------------------------------------------------------- iCalendar

def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line: str) -> str:
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur.decode("utf-8"))
            cur = b""
        cur += b
    parts.append(cur.decode("utf-8"))
    return "\r\n ".join(parts)


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def to_ics(events: list[Event], name: str, now: datetime) -> str:
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//tube-calendar//EN",
        "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(name)}", "X-WR-TIMEZONE:Europe/London",
        "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H",
    ]
    for e in events:
        lines += [
            "BEGIN:VEVENT", f"UID:{e.uid}", f"DTSTAMP:{_utc(now)}",
            f"DTSTART:{_utc(e.start)}", f"DTEND:{_utc(e.end)}",
            f"SUMMARY:{_escape(e.summary)}", f"DESCRIPTION:{_escape(e.description)}",
            f"CATEGORIES:{_escape(e.category)}", "TRANSP:TRANSPARENT",
        ]
        if e.category == "Strike":
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY",
                      f"DESCRIPTION:{_escape(e.summary)} tomorrow",
                      "TRIGGER:-P1D", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(l) for l in lines) + "\r\n"


# ------------------------------------------------------------------ main

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--lines", default=os.environ.get("TUBE_LINES", "central"))
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--strikes", type=Path, default=Path("strikes.json"))
    ap.add_argument("--out", type=Path, default=Path("public/tube.ics"))
    ap.add_argument("--name", default="Tube: Central line works + strikes")
    ap.add_argument("--from-file", type=Path, help="use a saved API response (testing)")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    lines = [l.strip() for l in args.lines.split(",") if l.strip()]
    if args.from_file:
        payload = json.loads(args.from_file.read_text())
    else:
        start = now.astimezone(LONDON).replace(hour=0, minute=0, second=0, microsecond=0)
        payload = fetch_line_status(lines, start, start + timedelta(days=args.days),
                                    os.environ.get("TFL_APP_KEY"))

    cutoff = now - timedelta(days=7)
    events = [e for e in merge(events_from_api(payload),
                               events_from_strikes_file(args.strikes))
              if e.end >= cutoff]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(to_ics(events, args.name, now), encoding="utf-8", newline="")
    print(f"Wrote {len(events)} events to {args.out}")
    for e in events:
        print(f"  {e.start.astimezone(LONDON):%a %d %b %H:%M}  {e.category:17} {e.summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
