"""Clean raw reviews -> reviews.parquet, releases.parquet, app_stats.csv, app_coverage.csv.
Usage: python -I clean_reviews.py <apps.csv> <rawdir> <outdir>

The module is import-safe (pipeline runs only under __main__) so scripts/test_pii.py can unit-test mask().

AUDIT-A changes (2026-12-23, see work-logs/AUDIT-A.md):
- Apple dates are converted to Asia/Riyadh (SCHEMA rule 2), not UTC (Gate-1 R3).
- mask(): phone / national-ID / card patterns tolerate more separators (. _ / Arabic comma, parentheses,
  double spaces) and zero-width / bidi / keycap marks between digits; spaced or grouped national IDs;
  obfuscated e-mails; social-media handles -> [HANDLE]. Row order and review_uid are unchanged.
- Refuses to mint a new salt when reviews.parquet already exists (a new salt would silently change every
  review_uid and orphan all labels).
- Also writes app_coverage.csv (previously produced ad hoc), with evidence-based truncation_reason.
"""
import sys, re, json, hashlib, pathlib, secrets, unicodedata, datetime as dt
import pandas as pd

CUTOFF = dt.date(2020, 1, 1)
PLAY_MAX = 60000          # scrape_reviews.py --play-max default; only used to label truncation
TZ = "Asia/Riyadh"        # SCHEMA rule 2: calendar dates in Asia/Riyadh

DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_F = "\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufe0e\ufe0f\u20e3"   # zero-width, bidi, variation/keycap marks
_SP = rf"[\s.\-_/\u060c(){_F}]{{0,3}}"     # separators inside a phone number
_SN = rf"[ .\-{_F}]"                        # one separator inside a national ID
_SC = rf"[ .\-{_F}]{{0,2}}"                 # separators inside a card number
_HANDLE_OK = {  # Latin words that may follow a social-media cue and are NOT personal handles
    "app", "apps", "chat", "pay", "story", "stories", "ads", "ad", "account", "store", "link", "the", "and", "or",
    "tabby", "tamara", "urpay", "barq", "tiqmo", "stc", "stcpay", "stcbank", "d360", "alrajhi", "rajhi", "snb", "anb",
    "sab", "bsf", "alinma", "albilad", "aljazira", "saib", "sib", "vision", "riyad", "bank", "apple", "google", "play"}
_CUE = re.compile(r"((?:سناب\s?شات|سنابي|سناب|انستقرام|انستغرام|انستجرام|انستا|تويتر|تيك\s?توك|تلقرام|تليجرام|تيليجرام|تلغرام"
                  r"|\bsnap(?:chat)?\b|\binsta(?:gram)?\b|\btwitter\b|\btiktok\b|\btelegram\b)\s*[:：\-]?\s*@?)([A-Za-z][A-Za-z0-9_.]{2,})",
                  re.I)
def _cue_handle(m):
    return m.group(0) if m.group(2).lower().rstrip(".") in _HANDLE_OK else m.group(1) + "[HANDLE]"
PII = [  # (token, regex, replacement or None) -- order matters
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), None),
    ("EMAIL", re.compile(r"[\w.+-]+\s*(?:@|\(at\)|\[at\]|\{at\})\s*[\w-]+\s*(?:\.|\(dot\)|\[dot\]|\{dot\})\s*"
                         r"(?:com|net|org|edu|gov|info|me|io|co|sa)\b(?:\s*(?:\.|\(dot\)|\[dot\])\s*sa\b)?", re.I), None),
    ("EMAIL", re.compile(r"\b[\w.+-]+\s+at\s+(?:gmail|hotmail|yahoo|outlook|icloud|live|msn|aol)\s+dot\s+com\b", re.I), None),
    ("EMAIL", re.compile(r"[\w.+-]+(?:%40|@)(?:gmail|hotmail|yahoo|outlook|icloud|live|msn|aol)\b(?:\.[\w.-]+)?", re.I), None),
    ("HANDLE", re.compile(r"(?i)\b(?:instagram\.com|t\.me|twitter\.com|x\.com|snapchat\.com/add|tiktok\.com|facebook\.com|fb\.com)/@?[A-Za-z0-9_.]+"), None),
    ("HANDLE", re.compile(r"(?<![\w@])@[^\w\s]{0,3}[A-Za-z][A-Za-z0-9_.]{2,}"), None),
    ("HANDLE", _CUE, _cue_handle),
    ("IBAN", re.compile(r"\bSA(?:\s?\d){22}\b", re.I), None),
    ("PHONE", re.compile(rf"(?<!\d)(?:\+|00)?{_SP}9{_SP}6{_SP}6{_SP}(?:\(?0\)?{_SP})?5(?:{_SP}\d){{8}}(?!\d)"
                         rf"|(?<!\d)0{_SP}5(?:{_SP}\d){{8}}(?!\d)"), None),
    ("CARD", re.compile(rf"(?<!\d)(?:\d{_SC}){{11,18}}\d(?!\d)"), None),
    ("PHONE", re.compile(rf"(?<!\d)5(?:[ {_F}]?\d){{8}}(?!\d)"), None),
    ("NATID", re.compile(rf"(?<!\d)[12](?:\d{{9}}|(?:{_SN}\d){{9}}|\d{{3}}{_SN}\d{{3}}{_SN}\d{{3}}|\d{_SN}\d{{4}}{_SN}\d{{4}}"
                         rf"|{_SN}\d{{3}}{_SN}\d{{3}}{_SN}\d{{3}})(?!\d)"), None),
    ("NUM", re.compile(r"(?<!\d)(?!800\d{7}(?!\d))\d{9,}(?!\d)"), None),  # catch-all: any other 9+ digit run (800 hotlines allowed)
]
def norm_digits(t):
    """NFKC, then map every Unicode decimal digit (subscript, fullwidth, math, Arabic-Indic...) to ASCII (R1)."""
    t = unicodedata.normalize("NFKC", t)
    return "".join(str(d) if (d := unicodedata.digit(ch, None)) is not None else ch for ch in t).translate(DIG)
def mask(t):
    t = norm_digits(t if isinstance(t, str) else "")
    for tok, rx, fn in PII: t = rx.sub(fn or f"[{tok}]", t)
    return t

AR = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
LAT = re.compile(r"[A-Za-z]")
def lang(t):
    t = re.sub(r"\[[A-Z]+\]", " ", t)
    a, l = len(AR.findall(t)), len(LAT.findall(t))
    if a + l == 0: return "mixed"
    s = a / (a + l)
    return "ar" if s >= 0.5 else ("en" if s <= 0.1 else "mixed")  # 'en' = mostly Latin
LETTER = re.compile(r"[^\W\d_]", re.U)
def low(t):
    return len(t.split()) < 3 or not LETTER.search(re.sub(r"\[[A-Z]+\]", "", t))
def uid(store, rid, salt): return hashlib.sha256(f"{store}|{rid}|{salt}".encode()).hexdigest()

_LAUNCH = re.compile(r"^(?:0\.|1\.0(?:[.\-]|$))")   # launch-era build: 0.x or 1.0.x
def _vkey(v):
    n = [int(x) for x in re.findall(r"\d+", str(v))]; return tuple(n + [0] * (6 - len(n)))[:6]

def write_coverage(df, raw_rows, pre_cutoff, apple_pages, outdir):
    """app_coverage.csv: one row per app x store. truncation_reason vocabulary:
    play : scrape_cap (raw rows reached --play-max) | date_cutoff (scraper stopped at the 2020-01-01 floor)
           | app_launch (a launch-era build 0.x/1.0.x is among the versions first seen in the first 14 days)
           | feed_end (Google returned end-of-feed while the earliest builds are mature: older reviews may exist)
    apple: rss_500 (10 full pages = RSS cap) | rss_complete (last page < 50: feed exhausted)
           | rss_empty_page (RSS returned an empty page before the cap: truncated early, more reviews likely exist)"""
    out = []
    for (a, s), g in df.groupby(["app_key", "store"]):
        d0, d1 = g.review_date.min(), g.review_date.max()
        ff = d0.to_period("M") if d0.day == 1 else d0.to_period("M") + 1
        lf = d1.to_period("M") if d1.is_month_end else d1.to_period("M") - 1
        v = g.dropna(subset=["app_version"])
        fs = v.groupby("app_version").review_date.min()
        earliest = min(fs[fs == fs.min()].index, key=_vkey) if len(fs) else None
        early = fs[fs <= d0 + pd.Timedelta(days=14)].index
        if s == "play":
            n_raw, n_pre = raw_rows.get(a, 0), pre_cutoff.get((a, s), 0)
            if n_raw >= PLAY_MAX: reason, ev = "scrape_cap", f"raw rows {n_raw} = --play-max"
            elif n_pre > 0: reason, ev = "date_cutoff", f"{n_pre} raw rows before {CUTOFF}"
            elif any(_LAUNCH.match(x) for x in early):
                reason, ev = "app_launch", "launch-era build in first 14 days: " + ",".join(sorted((x for x in early if _LAUNCH.match(x)), key=_vkey)[:2])
            else: reason, ev = "feed_end", f"earliest build {earliest} (mature)"
        else:
            pg = apple_pages.get(a, [])
            if len(pg) >= 10 and sum(pg) >= 500: reason, ev = "rss_500", "10 pages x 50"
            elif pg and pg[-1] < 50: reason, ev = "rss_complete", f"{len(pg)} pages, last page {pg[-1]} < 50"
            else: reason, ev = "rss_empty_page", f"page {len(pg) + 1} empty after {len(pg)} full pages"
        out.append(dict(app_key=a, store=s, first_review_date=d0.date(), last_review_date=d1.date(),
                        first_full_month=str(ff) if ff <= lf else "", last_full_month=str(lf) if ff <= lf else "",
                        n_reviews_total=len(g), n_usable_ar=int(((g.lang_flag == "ar") & ~g.is_low_content).sum()),
                        truncation_reason=reason, earliest_version=earliest, reason_evidence=ev))
    pd.DataFrame(out).to_csv(outdir / "app_coverage.csv", index=False)

def main(argv):
    apps_csv, rawdir, outdir = map(pathlib.Path, argv[1:4])
    outdir.mkdir(parents=True, exist_ok=True)
    apps = pd.read_csv(apps_csv)
    salt_f = rawdir / ".salt"
    if not salt_f.exists():
        if (outdir / "reviews.parquet").exists():
            sys.exit(f"ERROR: {salt_f} is missing but {outdir / 'reviews.parquet'} exists. A new salt would change every "
                     "review_uid and orphan splits/labels. Restore the original salt file.")
        salt_f.write_text(secrets.token_hex(16))
    salt = salt_f.read_text().strip()

    rows, raw_rows, apple_pages = [], {}, {}
    for a in apps.itertuples():
        f = rawdir / f"play_{a.app_key}.jsonl"
        if f.exists():
            n = 0
            for l in f.open(encoding="utf-8"):
                r = json.loads(l); n += 1
                rows.append(dict(rid=r["reviewId"], app_key=a.app_key, store="play", date=pd.Timestamp(r["at"]).date(),  # Play 'at' is machine-local (Asia/Riyadh)
                    rating=r["score"], text=r["content"], app_version=r.get("reviewCreatedVersion"),
                    thumbs_up=r["thumbsUpCount"], has_dev_reply=bool(r.get("replyContent")),
                    dev_reply_date=pd.Timestamp(r["repliedAt"]).date() if r.get("repliedAt") else None))
            raw_rows[a.app_key] = n
        f = rawdir / f"apple_{a.app_key}.json"
        if f.exists():
            pages = json.load(f.open(encoding="utf-8")); apple_pages[a.app_key] = [len(pg) for pg in pages]
            for pg in pages:
                for e in pg:
                    d = pd.Timestamp(e["updated"]["label"]).tz_convert(TZ).date()
                    rows.append(dict(rid=e["id"]["label"], app_key=a.app_key, store="apple", date=d,
                        rating=int(e["im:rating"]["label"]), text=e["content"]["label"],   # Apple title deliberately excluded
                        app_version=e["im:version"]["label"], thumbs_up=None, has_dev_reply=False, dev_reply_date=None))
    df = pd.DataFrame(rows)
    df["review_uid"] = [uid(s, r, salt) for s, r in zip(df.store, df.rid)]
    df = df.drop(columns="rid").drop_duplicates("review_uid")
    pre_cutoff = df[df.date < CUTOFF].groupby(["app_key", "store"]).size().to_dict()
    n0 = len(df); df = df[df.date >= CUTOFF].copy()
    df["text"] = df.text.map(mask)
    df["text_len_words"] = df.text.str.split().str.len()
    df["lang_flag"] = df.text.map(lang)
    df["is_low_content"] = df.text.map(low)
    df["app_version"] = df.app_version.replace({"": None})   # dict form: replace("", None) forward-fills on pandas < 3
    df["review_date"] = pd.to_datetime(df.date)
    df["thumbs_up"] = df.thumbs_up.astype("Int64")
    cols = ["review_uid","app_key","store","review_date","rating","text","text_len_words","app_version","thumbs_up","has_dev_reply","dev_reply_date","lang_flag","is_low_content"]
    df = df[cols]; df["dev_reply_date"] = pd.to_datetime(df.dev_reply_date)
    df.to_parquet(outdir / "reviews.parquet", index=False)
    print("reviews", len(df), "dropped pre-2020", n0 - len(df))

    v = df.dropna(subset=["app_version"])
    rel = (v.groupby(["app_key","store","app_version"]).agg(first_seen_date=("review_date","min"), n_reviews=("review_uid","size"))
           .reset_index().rename(columns={"app_version":"version"}))
    rel.to_parquet(outdir / "releases.parquet", index=False); print("releases", len(rel))

    g = df.groupby(["app_key","store"])
    st = g.agg(n_total=("review_uid","size"), min_date=("review_date","min"), max_date=("review_date","max"),
               share_with_version=("app_version", lambda s: s.notna().mean()), share_dev_reply=("has_dev_reply","mean")).reset_index()
    ar = df[df.lang_flag == "ar"]
    st = st.merge(ar.groupby(["app_key","store"]).size().rename("n_ar").reset_index(), how="left")
    st = st.merge(ar[~ar.is_low_content].groupby(["app_key","store"]).size().rename("n_ar_usable").reset_index(), how="left")
    st[["n_ar","n_ar_usable"]] = st[["n_ar","n_ar_usable"]].fillna(0).astype(int)
    st["recommend_drop"] = st.n_ar_usable < 300
    st = st[["app_key","store","n_total","n_ar","n_ar_usable","min_date","max_date","share_with_version","share_dev_reply","recommend_drop"]]
    st.assign(share_with_version=st.share_with_version.round(3), share_dev_reply=st.share_dev_reply.round(3)).to_csv(outdir / "app_stats.csv", index=False)
    tot = st.groupby("app_key").n_ar_usable.sum()
    print(st.to_string()); print("per-app combined usable <300:", list(tot[tot < 300].index))

    write_coverage(df, raw_rows, pre_cutoff, apple_pages, outdir); print("app_coverage written")

if __name__ == "__main__":
    main(sys.argv)
