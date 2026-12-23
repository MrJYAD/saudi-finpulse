"""Find Google Play package IDs and Apple App Store IDs for the candidate Saudi bank/fintech apps.
Writes data/raw/app_candidates.csv for human review. One search per app, polite pauses."""
import csv, json, sys, time, pathlib, urllib.parse, urllib.request
from google_play_scraper import search

OUT = pathlib.Path(sys.argv[1])
APPS = [
    ("al_rajhi", "Al Rajhi Bank"), ("snb", "SNB AlAhli mobile"), ("riyad", "Riyad Bank mobile"),
    ("alinma", "alinma bank"), ("sab", "SAB mobile banking"), ("bsf", "Banque Saudi Fransi"),
    ("stc_bank", "stc bank"), ("urpay", "urpay"), ("d360", "D360 Bank"), ("tabby", "tabby"),
    ("tamara", "Tamara"), ("barq", "Barq wallet"), ("tiqmo", "tiqmo"), ("anb", "anb mobile"),
    ("albilad", "Bank Albilad"), ("aljazira", "Bank AlJazira"), ("saib", "SAIB mobile"),
    ("vision_bank", "Vision Bank"),
]

def itunes(term):
    q = urllib.parse.urlencode({"term": term, "country": "sa", "entity": "software", "limit": 3})
    with urllib.request.urlopen("https://itunes.apple.com/search?" + q, timeout=30) as r:
        return json.load(r).get("results", [])

rows = []
for key, term in APPS:
    try:
        g = search(term, lang="ar", country="sa", n_hits=3)
    except Exception as e:
        g = []; print("play error", key, e)
    try:
        a = itunes(term)
    except Exception as e:
        a = []; print("apple error", key, e)
    for rank, h in enumerate(g[:3]):
        rows.append({"key": key, "store": "play", "rank": rank, "id": h.get("appId"), "title": h.get("title"),
                     "developer": h.get("developer"), "score": h.get("score"), "installs": h.get("installs")})
    for rank, h in enumerate(a[:3]):
        rows.append({"key": key, "store": "apple", "rank": rank, "id": h.get("trackId"), "title": h.get("trackName"),
                     "developer": h.get("sellerName"), "score": h.get("averageUserRating"),
                     "installs": h.get("userRatingCount")})
    print(key, "play:", [h.get("appId") for h in g[:3]], "apple:", [h.get("trackId") for h in a[:3]])
    time.sleep(3)

with OUT.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader(); w.writerows(rows)
print("saved", OUT, len(rows), "rows")
