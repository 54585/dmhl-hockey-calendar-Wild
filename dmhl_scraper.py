import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from playwright.async_api import async_playwright

SCHEDULE_URL = "https://www.dmhl.ca/stats#/533/schedule?season_id=11106"
TIMEZONE = ZoneInfo(os.environ.get("TIMEZONE", "America/Toronto"))
TEAM = os.environ.get("TEAM", "").strip()
OUT = Path("data/games.json")
HISTORY = Path("data/game_history.json")
RAW = Path("data/raw_schedule.txt")
DEBUG = Path("data/debug_page.html")
MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"

def normalize_text(text): return re.sub(r"\s+", " ", text or "").strip()
def norm_key(text): return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()

def parse_dates(text, now):
    vals=[]
    patterns=[
        rf"\b({MONTHS})\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?\b",
        r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b",
        r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"]
    for p in patterns:
        for m in re.finditer(p,text,re.I):
            try:
                s=m.group(0)
                if re.match(rf"^{MONTHS}",s,re.I):
                    mo=datetime.strptime(m.group(1)[:3],"%b").month
                    yr=int(m.group(3) or now.year)
                    vals.append(datetime(yr,int(m.group(2)),mo,tzinfo=TIMEZONE))
                elif len(m.group(1))==4 and "-" in s:
                    vals.append(datetime(int(m.group(1)),int(m.group(2)),int(m.group(3)),tzinfo=TIMEZONE))
                else:
                    a,b,c=map(int,m.groups()); yr=c+2000 if c<100 else c
                    vals.append(datetime(yr,a,b,tzinfo=TIMEZONE))
            except Exception: pass
    seen=set(); out=[]
    for d in vals:
        k=d.strftime("%Y-%m-%d")
        if k not in seen: seen.add(k); out.append(d)
    return out

def parse_time(text):
    m=re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([AaPp][Mm])\b",text)
    if not m: return None
    h,mi=int(m.group(1)),int(m.group(2) or 0)
    if m.group(3).upper()=="AM": h=0 if h==12 else h
    else: h=h if h==12 else h+12
    return h,mi

def parse_explicit_game_time(text):
    m = re.search(r"on\s+(\d{4}-\d{1,2}-\d{1,2})\s+at\s+(\d{1,2}):(\d{2})", text, re.I)
    if not m:
        return None, None
    return m.group(1), f"{int(m.group(2)):02d}:{int(m.group(3)):02d}"

def parse_location(text):
    for part in [x.strip() for x in text.split("|") if x.strip()]:
        m = re.search(r"\bPreview\s+(.+?)(?:\s+RS)?$", part, re.I)
        if m:
            value = normalize_text(m.group(1))
            if value and value.lower() not in {"preview"}:
                return value
    return None

def parse_opponent(text):
    t=normalize_text(text); team=re.escape(TEAM)
    m=re.search(rf"\b([^|]+?)\s+vs\s+{team}\b",t,re.I)
    if m: return normalize_text(m.group(1))
    m=re.search(rf"\b{team}\s+vs\s+([^|]+)",t,re.I)
    if m: return normalize_text(re.sub(r"\s+on\s+.*$","",m.group(1),flags=re.I))
    return None

def make_game_id(team,opponent,location_hint,date,time_value):
    if opponent:
        basis=f"{norm_key(team)}|{norm_key(opponent)}|{norm_key(location_hint)}"
    else:
        basis=f"{norm_key(team)}|{date}|{time_value or ''}|{norm_key(location_hint)}"
    return hashlib.sha1(basis.encode()).hexdigest()[:20]

async def collect():
    if not TEAM: raise SystemExit("TEAM environment variable is required")
    now=datetime.now(TIMEZONE)
    async with async_playwright() as p:
        browser=await p.chromium.launch()
        page=await browser.new_page(viewport={"width":1440,"height":1000})
        try:
            await page.goto(SCHEDULE_URL.split("#",1)[0],wait_until="domcontentloaded",timeout=90000)
            await page.wait_for_timeout(3000)
            await page.evaluate("window.location.hash = '/533/schedule?season_id=11106'")
            await page.wait_for_timeout(10000)
            stable=0; last=0
            for _ in range(80):
                await page.evaluate("""() => {
                  window.scrollTo(0, document.body.scrollHeight);
                  for (const el of document.querySelectorAll("*"))
                    if (el.scrollHeight > el.clientHeight && el.clientHeight > 250)
                      el.scrollTop = el.scrollHeight;
                }""")
                await page.wait_for_timeout(700)
                h=await page.evaluate("document.body.scrollHeight")
                stable=stable+1 if h==last else 0; last=h
                if stable>=5: break
            body=await page.locator("body").inner_text()
            RAW.parent.mkdir(parents=True,exist_ok=True); RAW.write_text(body,encoding="utf-8")
            DEBUG.write_text(await page.content(),encoding="utf-8")
        finally:
            await browser.close()

    lines=[normalize_text(x) for x in body.splitlines() if normalize_text(x)]
    games={}
    team_rx=rf"(?<![A-Za-z0-9]){re.escape(TEAM)}(?![A-Za-z0-9])"
    for i,line in enumerate(lines):
        if not re.search(team_rx,line,re.I): continue
        window_lines=lines[max(0,i-5):min(len(lines),i+6)]
        window=" | ".join(window_lines)
        dates=parse_dates(window,now)
        if not dates: continue
        explicit_date, explicit_time = parse_explicit_game_time(window)
        if explicit_date:
            dates=[datetime.fromisoformat(explicit_date).replace(tzinfo=TIMEZONE)]
        tm=parse_time(window)
        tv=explicit_time or (f"{tm[0]:02d}:{tm[1]:02d}" if tm else None)
        opp=parse_opponent(window)
        location=parse_location(window)
        hint=next((x for x in window_lines if TEAM.lower() in x.lower()),window[:200])
        for d in dates:
            date=d.strftime("%Y-%m-%d")
            gid=make_game_id(TEAM,opp,hint,date,tv)
            games[gid]={"game_id":gid,"team":TEAM,"date":date,"time":tv,"opponent":opp,"location":location,"source_text":window[:1200]}

    prior={}
    if HISTORY.exists():
        try: prior=json.loads(HISTORY.read_text(encoding="utf-8")).get("games",{})
        except Exception: pass
    for gid,g in games.items():
        p=prior.get(gid,{})
        g["first_seen"]=p.get("first_seen",now.isoformat())
        g["last_seen"]=now.isoformat()
        prior[gid]={"team":TEAM,"opponent":g.get("opponent"),"location":g.get("location"),"date":g["date"],"time":g.get("time"),"first_seen":g["first_seen"],"last_seen":g["last_seen"]}

    ordered=sorted(games.values(),key=lambda g:(g["date"],g.get("time") or "",g.get("opponent") or ""))
    HISTORY.parent.mkdir(parents=True,exist_ok=True)
    HISTORY.write_text(json.dumps({"team":TEAM,"games":prior},indent=2),encoding="utf-8")
    OUT.write_text(json.dumps({"checked_at":now.isoformat(),"team":TEAM,"games":ordered},indent=2),encoding="utf-8")
    print(json.dumps({"team":TEAM,"games_found":len(ordered),"unique_game_ids":len(ordered)}))

if __name__=="__main__":
    import asyncio
    try: asyncio.run(collect())
    except Exception as exc:
        OUT.parent.mkdir(parents=True,exist_ok=True); Path("data/error.txt").write_text(repr(exc),encoding="utf-8"); raise
