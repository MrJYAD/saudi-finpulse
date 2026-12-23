"""AUDIT-F step 9: SAMA recall probe in the population. train_pool rows the model calls `none` (P<0.5) whose text
names an outside body AND uses a complaint word. Counts printed; a random 15 written to a READ file (no predictions)."""
import sys, re
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(r".")
RUN = ROOT / "models/a6/20261223-071506"
SCR = Path(__file__).parent
sys.path.insert(0, str(ROOT / "scripts"))
import ar_text as AT  # noqa: E402

BODY = re.compile(r"(ساما|(^|\s)[وبلف]?ل?سما(\s|$)|بنك (السعودي )?المركزي|المركزي السعودي|مؤسسه النقد|موسسه النقد|"
                  r"حمايه المستهلك|وزاره التجاره|وزاره الماليه|النيابه|الشرطه|محكمه|دعوي|دعوه قضائيه|قضيه|محامي|"
                  r"الجهات (المختصه|المعنيه|الرسميه)|sama|central bank)")
VERB = re.compile(r"(شكوي|شكوى|شكاوي|اشتكي|اشتكيت|بشتكي|راح اشتكي|ابلغ|بلغت|بلاغ|رفعت|برفع|ارفع|سارفع|سأرفع|قدمت|بقدم|اقدم|تقدمت)")
CP = pd.read_parquet(RUN / "out/predictions/a6_corpus_predictions.parquet",
                     columns=["review_uid", "split", "escalation__mentions_sama_or_formal_complaint"])
TP = CP[CP.split == "train_pool"]
R = pd.read_parquet(ROOT / "data/processed/reviews/reviews.parquet", columns=["review_uid", "app_key", "rating", "text"])
X = TP.merge(R, on="review_uid")
X["norm"] = X.text.map(AT.normalize)
X["body"] = X.norm.str.contains(BODY)
X["verb"] = X.norm.str.contains(VERB)
p = X.escalation__mentions_sama_or_formal_complaint
print("train_pool:", len(X), "| body", int(X.body.sum()), "| body&verb", int((X.body & X.verb).sum()),
      "| body&verb&P<0.5", int((X.body & X.verb & (p < 0.5)).sum()), "| body&verb&P>=0.5", int((X.body & X.verb & (p >= 0.5)).sum()))
cand = X[X.body & X.verb & (p < 0.5)]
rng = np.random.default_rng(31)
s = cand.iloc[rng.choice(len(cand), size=min(15, len(cand)), replace=False)].copy()
s["rid"] = [f"R{i + 1}" for i in range(len(s))]
s[["rid", "review_uid", "escalation__mentions_sama_or_formal_complaint"]].to_parquet(SCR / "f9_KEY.parquet", index=False)
with open(SCR / "f9_READ.txt", "w", encoding="utf-8") as fh:
    for r in s.itertuples():
        fh.write(f"{r.rid} | {r.app_key} | {r.rating}* | {' '.join(str(r.text).split())}\n")
print("P(SAMA) distribution of candidates:", np.percentile(cand.escalation__mentions_sama_or_formal_complaint, [10, 50, 90]).round(3))
