import json
import os
from datetime import datetime, timezone
from pathlib import Path

TEAM = os.environ.get("TEAM", "Team")
OUT = Path(os.environ.get("ICS_OUT", "docs/team.ics"))
DATA = Path("data/games.json")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")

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

for idx, g in enumerate(games):
    dt = g.get("date_time")
    if not dt:
        continue
    try:
        d = datetime.fromisoformat(dt)
    except ValueError:
        continue
    if g.get("time"):
        h,m = map(int, g["time"].split(":"))
        d = d.replace(hour=h, minute=m)
    start = d.astimezone(timezone.utc)
    end = start.replace(minute=start.minute + 90)
    uid = f"dmhl-{TEAM.lower()}-{start.strftime('%Y%m%dT%H%M%SZ')}-{idx}@github.com"
    title = f"{TEAM} Hockey"
    if g.get("opponent"):
        title += f" vs {g['opponent']}"
    summary = title
    desc = f"DMHL schedule.\nSource: {PUBLIC_URL or 'https://www.dmhl.ca/stats'}"
    lines += [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}",
        f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}",
        f"SUMMARY:{esc(summary)}",
        f"DESCRIPTION:{esc(desc)}",
        "BEGIN:VALARM",
        "TRIGGER:-PT120M",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{esc(summary)}",
        "END:VALARM",
        "END:VEVENT",
    ]

lines.append("END:VCALENDAR")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
print(f"Wrote {OUT} with {len(games)} games")
