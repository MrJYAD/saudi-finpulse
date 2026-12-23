"""Shared loader for AUDIT-L checks: final labels + batch metadata (+ text, only for candidate files)."""
import json, re, unicodedata
from pathlib import Path
import pandas as pd

R = Path(r".")
S = Path(r"scratch\AUDIT-L")
HEADS = ["friction", "churn_intent", "competitor", "unmet_need", "escalation", "sharia_fee_transparency"]


def load(final_dir=None):
    final_dir = Path(final_dir) if final_dir else R / "data/processed/labeling/silver/final"
    rows = []
    for p in sorted(final_dir.glob("*.jsonl")):
        for k, l in enumerate(open(p, encoding="utf-8")):
            if l.strip():
                d = json.loads(l); d["batch"] = p.stem; d["pos"] = k; rows.append(d)
    fin = pd.DataFrame(rows)
    meta = {}
    for p in sorted((R / "data/processed/labeling/batches").glob("*.jsonl")):
        for l in open(p, encoding="utf-8"):
            if l.strip():
                d = json.loads(l); meta[d["review_uid"]] = d
    fin["app_key"] = fin.review_uid.map(lambda u: meta[u]["app_key"])
    fin["rating"] = fin.review_uid.map(lambda u: meta[u]["rating"])
    fin["text"] = fin.review_uid.map(lambda u: meta[u]["text"])
    fin["split"] = fin.batch.str.replace(r"_\d+$", "", regex=True)
    return fin


AR_DIAC = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")


def norm(t):
    t = unicodedata.normalize("NFKC", t)
    t = AR_DIAC.sub("", t)
    t = re.sub("[إأآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي")
    t = t.lower()
    t = re.sub(r"(.)\1{2,}", r"\1", t)
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"_", " ", t)
    return re.sub(r"\s+", " ", t).strip()
