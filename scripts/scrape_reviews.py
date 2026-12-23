"""Polite public-review collector (Google Play + Apple RSS).
Usage: python -I scrape_reviews.py <apps.csv> <rawdir> [--apps a,b] [--play-max N] [--stores play,apple]
Play: resumable jsonl (+ .state.json continuation token). User names/avatars are NOT written."""
import argparse, csv, json, pathlib, time, urllib.request, datetime as dt, sys
from google_play_scraper import reviews, Sort

CUTOFF = dt.datetime(2020, 1, 1)
p = argparse.ArgumentParser()
p.add_argument("apps"); p.add_argument("rawdir")
p.add_argument("--apps-filter", default=""); p.add_argument("--play-max", type=int, default=60000)
p.add_argument("--stores", default="play,apple"); p.add_argument("--sleep", type=float, default=1.5)
a = p.parse_args()
raw = pathlib.Path(a.rawdir); raw.mkdir(parents=True, exist_ok=True)
apps = list(csv.DictReader(open(a.apps, encoding="utf-8")))
if a.apps_filter: apps = [x for x in apps if x["app_key"] in a.apps_filter.split(",")]

def log(*x): print(*x, flush=True)

def play(app):
    key = app["app_key"]; f = raw / f"play_{key}.jsonl"; st = raw / f"play_{key}.state.json"
    n, token, done = 0, None, False
    if st.exists():
        s = json.loads(st.read_text()); n, done = s["n"], s.get("done", False)
        token = None
        if s.get("token"):
            from google_play_scraper.features.reviews import _ContinuationToken
            token = _ContinuationToken(**s["token"])
    if done: log(key, "play already done", n); return
    fails, sleep = 0, a.sleep
    with f.open("a", encoding="utf-8") as out:
        while n < a.play_max:
            try:
                rs, token = reviews(app["play_id"], lang="ar", country="sa", sort=Sort.NEWEST, count=200, continuation_token=token)
                fails = 0
            except Exception as e:
                fails += 1; log(key, "error", type(e).__name__, str(e)[:80], "retry", fails)
                if fails > 6: log(key, "giving up (resumable)"); return
                sleep = min(sleep * 2, 30); time.sleep(sleep * fails); continue
            if not rs: done = True; break
            for r in rs:
                d = {k: r.get(k) for k in ("reviewId", "content", "score", "thumbsUpCount", "reviewCreatedVersion", "appVersion", "replyContent")}
                d["at"] = r["at"].isoformat(); d["repliedAt"] = r["repliedAt"].isoformat() if r.get("repliedAt") else None
                out.write(json.dumps(d, ensure_ascii=False) + "\n")
            out.flush(); n += len(rs)
            oldest = min(r["at"] for r in rs)
            st.write_text(json.dumps({"n": n, "done": False, "token": {k: getattr(token, k) for k in token.__slots__} if token else None}))
            if n % 2000 < 200: log(key, "play", n, oldest.date())
            if oldest < CUTOFF or token is None: done = True; break
            time.sleep(sleep)
    st.write_text(json.dumps({"n": n, "done": done or n >= a.play_max, "token": None}))
    log(key, "play finished", n)

def apple(app):
    key = app["app_key"]; f = raw / f"apple_{key}.json"
    if f.exists(): log(key, "apple exists"); return
    pages = []
    for pg in range(1, 11):
        url = f"https://itunes.apple.com/sa/rss/customerreviews/page={pg}/id={app['apple_id']}/sortby=mostrecent/json"
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research; polite)"})
                with urllib.request.urlopen(req, timeout=30) as r: j = json.load(r)
                break
            except Exception as e:
                log(key, "apple err", pg, str(e)[:60]); j = None; time.sleep(5 * (attempt + 1))
        time.sleep(2)
        if j is None: break
        ents = j.get("feed", {}).get("entry", [])
        if isinstance(ents, dict): ents = [ents]
        ents = [e for e in ents if "im:rating" in e]
        if not ents: break
        for e in ents: e.pop("author", None)   # drop user names/uris
        pages.append(ents)
    f.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    log(key, "apple reviews", sum(map(len, pages)))

for app in apps:
    if "play" in a.stores: play(app)
    if "apple" in a.stores: apple(app)
