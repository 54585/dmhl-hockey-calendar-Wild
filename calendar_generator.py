import json, os
from datetime import datetime, timezone, timedelta
from pathlib import Path
TEAM=os.environ.get("TEAM","Team"); OUT=Path(os.environ.get("ICS_OUT","docs/team.ics")); DATA=Path("data/games.json"); PUBLIC_URL=os.environ.get("PUBLIC_URL","")
def esc(s): return str(s or "").replace("\\","\\\\").replace(";","\\;").replace(",","\\,").replace("\n","\\n")
games=json.loads(DATA.read_text(encoding="utf-8")).get("games",[])
lines=["BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//54585 DMHL Calendar//EN",f"X-WR-CALNAME:DMHL {TEAM}","CALSCALE:GREGORIAN","METHOD:PUBLISH"]
seen=set()
for g in games:
    gid=g.get("game_id"); date=g.get("date"); tv=g.get("time")
    if not gid or gid in seen or not date or not tv: continue
    seen.add(gid)
    h,m=map(int,tv.split(":"))
    start_local=datetime.fromisoformat(f"{date}T{h:02d}:{m:02d}:00-05:00")
    start=start_local.astimezone(timezone.utc); end=start+timedelta(minutes=90)
    summary=TEAM if not g.get("opponent") else f"{TEAM} vs {g['opponent']}"
    lines += ["BEGIN:VEVENT",f"UID:dmhl-{TEAM.lower().replace(' ','-')}-{gid}@github.com",f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",f"DTSTART:{start.strftime('%Y%m%dT%H%M%SZ')}",f"DTEND:{end.strftime('%Y%m%dT%H%M%SZ')}",f"SUMMARY:{esc(summary)}",f"DESCRIPTION:{esc('DMHL schedule. Source: '+(PUBLIC_URL or 'https://www.dmhl.ca/stats'))}","BEGIN:VALARM","TRIGGER:-PT120M","ACTION:DISPLAY",f"DESCRIPTION:{esc(summary)}","END:VALARM","END:VEVENT"]
lines.append("END:VCALENDAR"); OUT.parent.mkdir(parents=True,exist_ok=True); OUT.write_text("\r\n".join(lines)+"\r\n",encoding="utf-8"); print(f"Wrote {OUT} with {len(seen)} unique events")
