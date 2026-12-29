#!/usr/bin/env python3
"""Fetch latest real-time scores & top performers from public ESPN scoreboard APIs.
Auto-enables/disables leagues by active season (e.g., MLB off-season in winter).
Outputs clean data.json consumed by Apps in Toss mini-app with ZERO server cost.
"""
import json
import urllib.request
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))

LEAGUES = [
    ("soccer", "EPL", "eng.1", "축구", "프리미어리그"),
    ("soccer", "LaLiga", "esp.1", "축구", "라리가"),
    ("soccer", "Bundesliga", "ger.1", "축구", "분데스리가"),
    ("soccer", "SerieA", "ita.1", "축구", "세리에A"),
    ("soccer", "Ligue1", "fra.1", "축구", "리그 1"),
    ("basketball", "NBA", "nba", "농구", "NBA"),
    ("hockey", "NHL", "nhl", "아이스하키", "NHL"),
    ("baseball", "MLB", "mlb", "야구", "MLB"),
]

# Season window check (month 1..12)
def is_in_season(sport_key, now_kst):
    m = now_kst.month
    if sport_key == "baseball":
        return 3 <= m <= 11
    if sport_key == "hockey":
        return m >= 10 or m <= 6
    if sport_key == "basketball":
        return m >= 10 or m <= 6
    return True  # European soccer nearly year-round

def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (SportsDaily/1.0)"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))

def parse_event(ev, sport_cat, league_label):
    comp = (ev.get("competitions") or [{}])[0]
    competitors = comp.get("competitors") or []
    home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0] if competitors else {})
    away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1] if len(competitors) > 1 else {})

    def team_info(c):
        t = c.get("team") or {}
        return {
            "name": t.get("shortDisplayName") or t.get("displayName") or "",
            "abbr": t.get("abbreviation") or "",
            "score": str(c.get("score") or "0"),
            "logo": t.get("logo") or "",
            "winner": bool(c.get("winner")),
        }

    status_obj = (ev.get("status") or {}).get("type") or {}
    state = status_obj.get("state") or "pre"  # pre / in / post
    detail = status_obj.get("shortDetail") or status_obj.get("detail") or ""

    # Top performers / leaders
    leaders_out = []
    for c in competitors:
        t_abbr = (c.get("team") or {}).get("abbreviation") or ""
        for ld in (c.get("leaders") or [])[:2]:
            l_name = ld.get("shortDisplayName") or ld.get("displayName") or ""
            items = ld.get("leaders") or []
            if items:
                top = items[0]
                ath = top.get("athlete") or {}
                p_name = ath.get("shortName") or ath.get("displayName") or ""
                val = top.get("displayValue") or ""
                if p_name and val:
                    leaders_out.append({
                        "team": t_abbr,
                        "stat": l_name,
                        "player": p_name,
                        "value": val,
                    })

    # Convert event date to KST display string
    date_iso = ev.get("date") or ""
    kst_str = ""
    if date_iso:
        try:
            dt = datetime.fromisoformat(date_iso.replace("Z", "+00:00")).astimezone(KST)
            kst_str = dt.strftime("%m/%d %H:%M")
        except Exception:
            kst_str = date_iso[:16]

    # Soccer goal scorers (from details)
    events_log = []
    if sport_cat == "축구":
        for d in (comp.get("details") or [])[:6]:
            t_type = ((d.get("type") or {}).get("text") or "")
            if "Goal" in t_type or "Penalty" in t_type:
                clk = ((d.get("clock") or {}).get("displayValue") or "")
                aths = d.get("athletesInvolved") or []
                scorer = aths[0].get("shortName") if aths else ""
                if scorer:
                    events_log.append(f"⚽ {scorer} ({clk})")

    return {
        "id": str(ev.get("id") or ""),
        "league": league_label,
        "sport": sport_cat,
        "state": state,
        "status": detail,
        "timeKst": kst_str,
        "home": team_info(home),
        "away": team_info(away),
        "leaders": leaders_out[:4],
        "goals": events_log,
    }

def main():
    now_kst = datetime.now(KST)
    payload = {
        "updatedAt": now_kst.strftime("%Y-%m-%d %H:%M KST"),
        "seasonLabel": f"{now_kst.year}년 {now_kst.month}월 겨울 시즌",
        "activeSports": [],
        "inactiveSports": [],
        "games": [],
    }

    sport_counts = {}
    for sport_key, code, slug, cat_kr, label in LEAGUES:
        if not is_in_season(sport_key, now_kst):
            if cat_kr not in payload["inactiveSports"]:
                payload["inactiveSports"].append(cat_kr)
            continue
        url = f"https://site.api.espn.com/apis/site/v2/sports/{sport_key}/{slug}/scoreboard"
        try:
            data = fetch_json(url)
            evs = data.get("events") or []
            parsed = [parse_event(ev, cat_kr, label) for ev in evs]
            if parsed:
                payload["games"].extend(parsed)
                sport_counts[cat_kr] = sport_counts.get(cat_kr, 0) + len(parsed)
                if cat_kr not in payload["activeSports"]:
                    payload["activeSports"].append(cat_kr)
        except Exception as e:
            print(f"WARN {code}: {e}")

    # Sort: live first, then post (recent results), then pre (upcoming)
    order = {"in": 0, "post": 1, "pre": 2}
    payload["games"].sort(key=lambda g: (order.get(g["state"], 9), g["timeKst"]))

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"WROTE data.json: {len(payload['games'])} games | active={payload['activeSports']} | inactive={payload['inactiveSports']}")

if __name__ == "__main__":
    main()
