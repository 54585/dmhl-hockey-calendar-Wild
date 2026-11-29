import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.async_api import async_playwright

SCHEDULE_URL = "https://www.dmhl.ca/stats#/533/schedule?season_id=11106"
TIMEZONE = ZoneInfo(os.environ.get("TIMEZONE", "America/Toronto"))
TEAM = os.environ.get("TEAM", "").strip()
OUT = Path("data/games.json")
RAW = Path("data/raw_schedule.txt")
DEBUG = Path("data/debug_page.html")

MONTHS = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"

def uniq(items):
    seen = set()
    out = []
    for x in items:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out

def parse_dates(text, now):
    patterns = [
        rf"\b({MONTHS})\s+(\d{{1,2}})(?:,\s*(\d{{4}}))?\b",
        r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\b",
        r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b",
    ]
    values = []
    for p in patterns:
        for m in re.finditer(p, text, re.I):
            try:
                s = m.group(0)
                if re.match(rf"^{MONTHS}", s, re.I):
                    month = datetime.strptime(m.group(1)[:3], "%b").month
                    day = int(m.group(2))
                    year = int(m.group(3) or now.year)
                    if not m.group(3) and month < now.month - 3:
                        year += 1
                    values.append(datetime(year, month, day, tzinfo=TIMEZONE))
                elif "-" in s and m.group(1).isdigit() and len(m.group(1)) == 4:
                    values.append(datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=TIMEZONE))
                else:
                    a,b,c = map(int, m.groups())
                    year = c + 2000 if c < 100 else c
                    values.append(datetime(year, a, b, tzinfo=TIMEZONE))
            except Exception:
                pass
    return uniq([v.isoformat() for v in values])

def normalize_text(text):
    return re.sub(r"\s+", " ", text or "").strip()

def parse_time(text):
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*([AaPp][Mm])\b", text)
    if not m:
        return None
    h = int(m.group(1))
    minute = int(m.group(2) or 0)
    ap = m.group(3).upper()
    if h == 12:
        h = 0
    if ap == "PM":
        h += 12
    return h, minute

def likely_opponent(text):
    t = normalize_text(text)
    if not t:
        return None
    m = re.search(r"\b(?:vs?\.?|versus|against)\s+([A-Za-z0-9&' ._-]{2,50})", t, re.I)
    if m:
        return m.group(1).strip(" -|")
    return None

async def collect():
    if not TEAM:
        raise SystemExit("TEAM environment variable is required")

    now = datetime.now(TIMEZONE)

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={"width": 1440, "height": 1000})

        responses = []
        async def on_response(resp):
            url = resp.url.lower()
            ct = (resp.headers.get("content-type") or "").lower()
            if any(k in url for k in ("schedule", "fixture", "game", "event", "stats", "api")) and ("json" in ct or "application" in ct):
                try:
                    body = await resp.text()
                    if len(body) < 2_000_000:
                        responses.append({"url": resp.url, "body": body[:200_000]})
                except Exception:
                    pass

        page.on("response", on_response)
        try:
            response = await page.goto(
                SCHEDULE_URL.split("#", 1)[0],
                wait_until="domcontentloaded",
                timeout=90_000,
            )
            await page.wait_for_timeout(3_000)
            await page.evaluate("window.location.hash = '/533/schedule?season_id=11106'")
            await page.wait_for_timeout(10_000)
        except Exception as exc:
            DEBUG.parent.mkdir(parents=True, exist_ok=True)
            DEBUG.write_text(
                json.dumps({
                    "error": repr(exc),
                    "url": page.url,
                    "title": await page.title(),
                    "content_length": len(await page.content()),
                }, indent=2),
                encoding="utf-8",
            )
            await browser.close()
            raise

        last_height = 0
        stable = 0
        for _ in range(80):
            await page.evaluate("""
                () => {
                  window.scrollTo(0, document.body.scrollHeight);
                  for (const el of document.querySelectorAll("*")) {
                    if (el.scrollHeight > el.clientHeight && el.clientHeight > 250) {
                      el.scrollTop = el.scrollHeight;
                    }
                  }
                }
            """)
            await page.wait_for_timeout(700)
            height = await page.evaluate("document.body.scrollHeight")
            if height == last_height:
                stable += 1
            else:
                stable = 0
            last_height = height
            if stable >= 5:
                break

        body = await page.locator("body").inner_text()
        RAW.write_text(body, encoding="utf-8")
        DEBUG.write_text(await page.content(), encoding="utf-8")
        await browser.close()

    lines = [normalize_text(x) for x in body.splitlines() if normalize_text(x)]
    games = []
    for i, line in enumerate(lines):
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(TEAM)}(?![A-Za-z0-9])", line, re.I):
            window = " | ".join(lines[max(0, i-6):min(len(lines), i+7)])
            dates = parse_dates(window, now)
            tm = parse_time(window)
            opp = likely_opponent(window)
            if dates:
                for ds in dates:
                    item = {
                        "team": TEAM,
                        "date": ds[:10],
                        "date_time": ds,
                        "time": f"{tm[0]:02d}:{tm[1]:02d}" if tm else None,
                        "opponent": opp,
                        "source_text": window[:1500],
                    }
                    games.append(item)

    dedup = {}
    for g in games:
        key = (g["team"], g["date_time"], g.get("opponent"), g.get("source_text"))
        dedup[key] = g

    games = list(dedup.values())
    games.sort(key=lambda x: (x["date_time"], x.get("opponent") or ""))

    payload = {
        "checked_at": now.isoformat(),
        "team": TEAM,
        "games": games,
        "captured_responses": responses[:30],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"team": TEAM, "games_found": len(games)}))

if __name__ == "__main__":
    import asyncio
    try:
        asyncio.run(collect())
    except Exception as exc:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        Path("data/error.txt").write_text(
            repr(exc),
            encoding="utf-8",
        )
        raise
