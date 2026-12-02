import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TEAM = os.environ.get("TEAM", "Team")
OUT = Path(os.environ.get("ICS_OUT", "docs/team.ics"))
DATA = Path("data/games.json")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
TIMEZONE = ZoneInfo(os.environ.get("TIMEZONE", "America/Toronto"))

def esc(s):
    return str(s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

data = json.loads(DATA.read_text(encoding="utf-8"))
games = data.get("games", [])

lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//54585 DMHL Calendar//EN",
    f"X-WR-CALNAME:DMHL {TEAM}",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
]

seen = set()
for g in games:
    gid = g.get("game_id")
    date = g.get("date")
    tv = g.get("time")
    if not gid or gid in seen or not date or not tv:
        continue
    seen.add(gid)

    h, m = map(int, tv.split(":"))
    y, mo, d = map(int, date.split("-"))
    start_local = datetime(y, mo, d, h, m, tzinfo=TIMEZONE)
    start = start_local.astimezone(timezone.utc)
    end = start + timedelta(minutes=90)

    summary = TEAM if not g.get("opponent") else f"{TEAM} vs {g['opponent']}"
    description = f"DMHL schedule. Source: {PUBLIC_URL or 'https://www.dmhl.ca/stats'}"
    location = g.get("location")

    lines += [
        "BEGIN:VEVENT",
        f"UID:dmhl-{TEAM.lower().replace(' ','-')}-{gid}@github.com",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}",
        f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}",
        f"SUMMARY:{esc(summary)}",
    ]

    if location:
        lines.append(f"LOCATION:{esc(location)}")

    lines += [
        f"DESCRIPTION:{esc(description)}",
        "BEGIN:VALARM",
        "TRIGGER:-PT3H",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{esc(summary)} - 3 hours",
        "END:VALARM",
        "BEGIN:VALARM",
        "TRIGGER:-PT2H",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{esc(summary)} - 2 hours",
        "END:VALARM",
        "BEGIN:VALARM",
        "TRIGGER:-PT1H20M",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{esc(summary)} - 1 hour 20 minutes",
        "END:VALARM",
        "END:VEVENT",
    ]

lines.append("END:VCALENDAR")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
print(f"Wrote {OUT} with {len(seen)} unique events")
