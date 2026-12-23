"""Shared helpers for SAMA/GASTAT downloaders: polite session, F5-challenge detection, SharePoint list paging."""
import re, time, json, pathlib, datetime as dt
import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW_SAMA = ROOT / "data" / "raw" / "sama"
RAW_GASTAT = ROOT / "data" / "raw" / "gastat"
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept-Language": "en"}
SAMA = "https://www.sama.gov.sa"

class Challenge(Exception):
    pass

def is_challenge(r):
    return b"TSPD" in r.content[:20000] or b"Request Rejected" in r.content[:2000]

def get(session, url, want=None, tries=6, pause=2.0, **kw):
    """GET with retries. If a bot challenge/network error appears, back off (never try to solve the challenge)."""
    for i in range(tries):
        try:
            time.sleep(pause)
            r = session.get(url, headers=HEAD, timeout=kw.pop("timeout", 90) if False else 90)
            if r.status_code == 404:
                return r
            if is_challenge(r) or r.status_code >= 500:
                raise Challenge(f"challenge/{r.status_code}")
            if want == "pdf" and not r.content.startswith(b"%PDF"):
                raise Challenge("not a pdf")
            return r
        except (requests.exceptions.RequestException, Challenge) as e:
            wait = 20 * (i + 1)
            print(f"  retry {i+1} {url[-60:]} ({e}); sleeping {wait}s", flush=True)
            time.sleep(wait)
    raise RuntimeError("giving up on " + url)

def sp_list_rows(session, page_url, max_pages=200):
    """Walk a SharePoint list-view web part page (ListData JSON embedded in HTML) following NextHref."""
    url = page_url; rows = []
    for _ in range(max_pages):
        r = get(session, url)
        t = r.text
        fr = re.findall(r'"FileRef": "([^"]+)".{0,1500}?"SAMAFilePublishDate": "([^"]*)"', t, flags=re.S)
        for ref, pub in fr:
            rows.append({"file_ref": ref.replace("\\u002f", "/"), "publish_date": pub})
        m = re.search(r'"NextHref" : "([^"]+)"', t)
        if not m: break
        url = page_url.split("?")[0] + m.group(1).replace("\\u0026", "&").replace("&amp;", "&")
    return rows
