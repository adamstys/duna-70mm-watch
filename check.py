#!/usr/bin/env python3
"""Hlídač lístků: Duna: část třetí, 70mm, Cinema City Flora (IMAX).

Stahuje program z veřejného API cinemacity.cz, porovná ho s uloženým stavem
(state.json) a pošle zprávu do Slacku (volitelně i ntfy / Telegram), když:
  - přibude nové 70mm představení v prodeji,
  - vyprodané představení má znovu volná místa.
Pouze standardní knihovna Pythonu.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

FILM_ID = os.environ.get("FILM_ID", "8105s2r")
CINEMA_ID = os.environ.get("CINEMA_ID", "1052")          # Cinema City Flora
REQUIRED_ATTR = os.environ.get("REQUIRED_ATTR", "70-mm")
# Kapacita sálu pro přepočet obsazenosti na počet míst (API vrací jen poměr).
# Nenastavená Actions variable dorazí jako prázdný řetězec; 0 = jen procenta.
CAPACITY = int(os.environ.get("HALL_CAPACITY", "").strip() or 409)
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
TG_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
SLACK_URL = os.environ.get("SLACK_WEBHOOK_URL", "").strip()
STATE_FILE = os.environ.get("STATE_FILE", "state.json")

API = "https://www.cinemacity.cz/cz/data-api-service/v1/quickbook/10101"
FILM_URL = f"https://www.cinemacity.cz/films/duna-cast-treti/{FILM_ID}"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
DAYS = ["po", "út", "st", "čt", "pá", "so", "ne"]


def get_json(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Nepodařilo se stáhnout {url}: {last}")


def fetch_events():
    until = (date.today() + timedelta(days=365)).isoformat()
    dates = get_json(
        f"{API}/dates/in-cinema/{CINEMA_ID}/until/{until}?attr=&lang=cs_CZ"
    )["body"]["dates"]
    events, failed = {}, 0
    for d in dates:
        try:
            body = get_json(
                f"{API}/film-events/in-cinema/{CINEMA_ID}/at-date/{d}"
                f"?attr=&lang=cs_CZ")["body"]
        except RuntimeError as e:
            failed += 1
            print(e, file=sys.stderr)
            continue
        for ev in body.get("events", []):
            if ev.get("filmId") != FILM_ID:
                continue
            if REQUIRED_ATTR not in (ev.get("attributeIds") or []):
                continue
            events[str(ev["id"])] = {
                "dt": ev.get("eventDateTime"),
                "hall": ev.get("auditorium", ""),
                "ratio": ev.get("availabilityRatio"),
                "soldOut": bool(ev.get("soldOut")),
                # bookingLink je jen pro POST (v prohlížeči vrací 404);
                # tahle adresa otevře rovnou výběr sedadel.
                "link": ev.get("bookingRouterLaunchLink")
                or (f"https://www.cinemacity.cz/cz/booking-router/launch/"
                    f"{CINEMA_ID}/{ev['id']}?lang=cs"),
            }
        time.sleep(0.3)
    if dates and failed == len(dates):
        raise RuntimeError("Všechny dotazy na program selhaly.")
    return events


def available(ev):
    return not ev["soldOut"] and (ev["ratio"] is None or ev["ratio"] > 0)


def seats(ev):
    if ev["soldOut"]:
        return "vyprodáno"
    r = ev["ratio"]
    if r is None:
        return "volná místa neznámá"
    pct = round(r * 100)
    if CAPACITY:
        return f"~{round(r * CAPACITY)} volných ({pct} %)"
    return f"{pct} % volných"


def when(ev):
    t = datetime.fromisoformat(ev["dt"])
    return f"{DAYS[t.weekday()]} {t.day}.{t.month}. {t:%H:%M}"


def line(ev, style):
    """Jeden řádek = jeden termín, odkaz schovaný pod slovem Koupit."""
    text = f"{when(ev)} – {seats(ev)}"
    if style == "slack":
        return f"• {text} – <{ev['link']}|Koupit>"
    if style == "html":   # Telegram
        return f'{text} – <a href="{ev["link"]}">Koupit</a>'
    # ntfy (Markdown): odrážka, aby každý termín zůstal na vlastním řádku
    return f"- {text} – [Koupit]({ev['link']})"


def chunks(lines, limit=3500):
    out, cur = [], ""
    for ln in lines:
        if cur and len((cur + ln).encode("utf-8")) + 1 > limit:
            out.append(cur)
            cur = ""
        cur += ("\n" if cur else "") + ln
    if cur:
        out.append(cur)
    return out


def post(url, payload):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace").strip()[:200]
        raise RuntimeError(f"Odeslání selhalo: HTTP {e.code} {detail}") from None


def post_slack(payload):
    # Na chybnou adresu Slack odpoví přesměrováním na dokumentaci a HTTP 200;
    # skutečně přijatou zprávu potvrzuje jen tělo "ok".
    if post(SLACK_URL, payload) != "ok":
        raise RuntimeError("Slack zprávu nepřijal – SLACK_WEBHOOK_URL není platná "
                           "adresa webhooku (https://hooks.slack.com/services/T…/B…/…).")


def notify(title, evs, empty="Zatím žádné 70mm termíny."):
    """Jedna notifikace, co řádek to termín (dělí se jen při překročení limitu)."""
    if not (SLACK_URL or NTFY_TOPIC or (TG_TOKEN and TG_CHAT)):
        raise RuntimeError("Není nastaven SLACK_WEBHOOK_URL (ani ntfy či Telegram) "
                           "– není kam poslat.")
    if SLACK_URL:
        for part in chunks([line(e, "slack") for e in evs] or [empty], 30000):
            post_slack({"text": f"*{title}*\n{part}",
                        "unfurl_links": False, "unfurl_media": False})
    if NTFY_TOPIC:
        for part in chunks([line(e, "md") for e in evs] or [empty]):
            post(NTFY_SERVER, {"topic": NTFY_TOPIC, "title": title,
                               "message": part, "markdown": True,
                               "click": FILM_URL, "priority": 4,
                               "tags": ["movie_camera"]})
    if TG_TOKEN and TG_CHAT:
        for part in chunks([line(e, "html") for e in evs] or [empty]):
            post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                 {"chat_id": TG_CHAT, "parse_mode": "HTML",
                  "text": f"<b>{title}</b>\n{part}",
                  "disable_web_page_preview": True})


def main():
    first_run = not os.path.exists(STATE_FILE)
    old = {}
    if not first_run:
        with open(STATE_FILE, encoding="utf-8") as f:
            old = json.load(f)

    now = fetch_events()
    key = lambda i: now[i]["dt"] or ""
    new = sorted((i for i in now if i not in old and available(now[i])), key=key)
    back = sorted((i for i in now if i in old and available(now[i])
                   and not available(old[i])), key=key)
    print(f"70mm představení: {len(now)}, nová: {len(new)}, uvolněná: {len(back)}")

    if first_run:
        avail = sorted((i for i in now if available(now[i])), key=key)
        notify(f"Duna 70mm – hlídání spuštěno ({len(avail)} termínů v prodeji)",
               [now[i] for i in avail])
    else:
        if new:
            notify(f"Duna 70mm – nové termíny ({len(new)})",
                   [now[i] for i in new])
        if back:
            notify(f"Duna 70mm – uvolněná místa ({len(back)})",
                   [now[i] for i in back])

    # Stav zapisujeme až po úspěšném odeslání, aby se notifikace neztratila.
    # Proběhlá představení z API zmizí, ve stavu je necháme jen do jejich času.
    today = date.today().isoformat()
    merged = {i: e for i, e in old.items()
              if i not in now and (e.get("dt") or "") >= today}
    merged.update(now)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
