"""Run jeb over every article of the banking subset -> law_decisions.parquet (+ inputs log, top-10 table).

Method: one 13-option topic question (TOPICS), run in both option orders and averaged (removes position bias);
the 8 typed questions are derived from it (yes = P(topic), none = 1 - P(topic)). Scores are rank scores, not
calibrated probabilities.

Inputs: data/processed/laws/articles.parquet (CURRENT article text, full length; FIX-C) restricted to the laws in
banking_subset.csv. Repealed / empty articles are skipped (FIX-C: the old parser had no such rows).

Truncation (FIX-C): articles.parquet keeps the full text; only the model input is truncated. jeb_infer truncates
the STATE (article text) to the token budget left after the question and all 13 options (max_len - 4 - suffix).
Every article's token count, budget and the number of tokens cut are written to law_decisions_inputs.parquet and
summarised on stdout - nothing is truncated silently.

Outputs (data/processed/laws/, IDs and scores only, no law text):
  law_decisions.parquet         law_id, article_no, article_key, question_id, option_id, prob, method
  law_decisions_inputs.parquet  law_id, article_no, article_key, text_status, n_words, n_state_tokens, state_budget,
                                truncated, tokens_cut, max_len
  law_decisions_top10.csv       question_id, rank, law_id, law_title, article_no, article_key, prob (top 10 per typed question)
"""
import sys, argparse
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jeb_infer as J

R = J.ROOT
OUT = R / "data" / "processed" / "laws"

NONE = {"id": "none", "text_ar": "لا، لا علاقة لها بذلك"}


def Q(qid, instr, yes):
    return {"id": qid, "text_ar": instr, "options": [{"id": "yes", "text_ar": yes}, dict(NONE)]}


# Binary wording of the 8 typed questions (kept for reference / the binary diagnostic run; not used by main()).
QUESTIONS = [
    Q("q_service_availability", "هل تُلزم هذه المادة بضمان استمرارية الخدمة أو النظام وتوفرها للعملاء؟", "نعم، تُلزم باستمرارية الخدمة أو النظام وإتاحته"),
    Q("q_dispute_timeline", "هل تحدد هذه المادة إجراءات أو مدداً للنظر في الشكاوى أو المنازعات؟", "نعم، تحدد إجراءات أو مدداً للشكاوى والمنازعات"),
    Q("q_fee_transparency", "هل تُلزم هذه المادة بالإفصاح عن الرسوم أو التكاليف أو شروط العقد؟", "نعم، تُلزم بالإفصاح عن الرسوم أو التكاليف أو الشروط"),
    Q("q_compensation", "هل تمنح هذه المادة العميل تعويضاً أو استرداداً أو حقاً في الانتصاف؟", "نعم، تمنح العميل تعويضاً أو استرداداً أو انتصافاً"),
    Q("q_consumer_protection", "هل تحمي هذه المادة العميل أو المستهلك بوجه عام؟", "نعم، تحمي العميل أو المستهلك"),
    Q("q_privacy_secrecy", "هل تتعلق هذه المادة بسرية المعلومات المصرفية أو حماية البيانات الشخصية أو الخصوصية؟", "نعم، تتعلق بالسرية أو البيانات الشخصية"),
    Q("q_penalty", "هل تفرض هذه المادة عقوبة أو غرامة؟", "نعم، تفرض عقوبة أو غرامة"),
    Q("q_licensing", "هل تتعلق هذه المادة بترخيص أو إذن لمزاولة نشاط مالي؟", "نعم، تتعلق بالترخيص أو الإذن بمزاولة نشاط مالي"),
]


TOPIC_Q_TEXT = "ما هو الموضوع الرئيسي لهذه المادة النظامية؟"
TOPICS = [("q_service_availability", "استمرارية الخدمة وتوافرها للعملاء"), ("q_dispute_timeline", "إجراءات الشكاوى والمنازعات ومددها"),
          ("q_fee_transparency", "الإفصاح عن الرسوم والتكاليف وشروط العقد"), ("q_compensation", "التعويض والاسترداد وجبر الضرر"),
          ("q_consumer_protection", "حماية العميل والمستهلك"), ("q_privacy_secrecy", "السرية والبيانات الشخصية والخصوصية"),
          ("q_penalty", "العقوبات والغرامات"), ("q_licensing", "الترخيص ومزاولة النشاط المالي"),
          ("x_board", "صلاحيات المجلس والجهة الرقابية وتنظيمها"), ("x_def", "التعريفات ونطاق السريان"),
          ("x_court", "الاختصاص القضائي والإجراءات أمام المحاكم"), ("x_collateral", "الضمانات والرهن والديون"),
          ("none", "أحكام أخرى لا تدخل فيما سبق")]


def topic_question(reverse=False):
    tp = TOPICS[::-1] if reverse else TOPICS
    return {"id": "q_topic", "text_ar": TOPIC_Q_TEXT, "options": [{"id": i, "text_ar": t} for i, t in tp]}


def multiway(m, texts, max_len):
    """One multi-way topic question; run in both option orders and average (removes position bias)."""
    ps = []
    for rev in (False, True):
        df = J.predict(texts, topic_question(rev), model=m, batch_size=16, max_len=max_len)
        ps.append(df.pivot(index="text_idx", columns="option_id", values="prob"))
    return (ps[0] + ps[1][ps[0].columns]) / 2


def input_log(m, arts, max_len):
    """Token count of each article (the model's state) vs the budget jeb_infer leaves for it (same rule as
    jeb_infer._encode: max_len - 4 - question/options suffix; identical for both option orders)."""
    instr, opts = J._prep_question(m, topic_question())
    budget = max_len - 4 - (len(instr) + sum(1 + len(o) for o in opts))
    n_tok = [len(J._tok_ids(m.tok, str(t))) for t in arts.article_text]
    log = arts[["law_id", "article_no", "article_key", "text_status", "n_words"]].copy()
    log["n_state_tokens"] = n_tok
    log["state_budget"] = budget
    log["truncated"] = log.n_state_tokens > budget
    log["tokens_cut"] = (log.n_state_tokens - budget).clip(lower=0)
    log["max_len"] = max_len
    return log


def top10(res, sub):
    titles = sub.set_index("law_id").title
    d = res[(res.method == "multiway_derived") & (res.option_id == "yes")]
    rows = []
    for q, g in d.groupby("question_id", sort=True):
        g = g.sort_values(["prob", "law_id", "article_no", "article_key"], ascending=[False, True, True, True]).head(10)
        for rank, r in enumerate(g.itertuples(), 1):
            rows.append({"question_id": q, "rank": rank, "law_id": r.law_id, "law_title": titles.get(r.law_id, ""),
                         "article_no": int(r.article_no), "article_key": r.article_key, "prob": round(float(r.prob), 3)})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="law_decisions.parquet")
    a = ap.parse_args()
    arts = pd.read_parquet(OUT / "articles.parquet")
    sub = pd.read_csv(OUT / "banking_subset.csv")
    arts = arts[arts.law_id.isin(sub.law_id)].reset_index(drop=True)
    n_all = len(arts)
    arts = arts[arts.article_text.fillna("").str.strip().ne("") & ~arts.is_repealed].reset_index(drop=True)
    print(f"subset articles {n_all}; scored {len(arts)} (skipped {n_all - len(arts)} repealed/empty)")
    if a.limit:
        arts = arts.head(a.limit)
    m = J.load_model()
    log = input_log(m, arts, a.max_len)
    print(f"model input: max_len {a.max_len}, state budget {int(log.state_budget.iloc[0])} tokens; "
          f"truncated {int(log.truncated.sum())}/{len(log)} articles "
          f"(tokens cut: total {int(log.tokens_cut.sum())}, median among truncated "
          f"{int(log[log.truncated].tokens_cut.median()) if log.truncated.any() else 0})")
    texts = arts.article_text.tolist()
    P = multiway(m, texts, a.max_len)
    base = {"law_id": arts.law_id.values, "article_no": arts.article_no.values, "article_key": arts.article_key.values}
    frames = []
    for opt in P.columns:
        frames.append(pd.DataFrame({**base, "question_id": "q_topic", "option_id": opt, "prob": P[opt].values,
                                    "method": "multiway_raw"}))
    for q, _ in TOPICS:
        if q.startswith("q_"):
            py = P[q].values
            for oid, pv in (("yes", py), ("none", 1 - py)):
                frames.append(pd.DataFrame({**base, "question_id": q, "option_id": oid, "prob": pv,
                                            "method": "multiway_derived"}))
    res = pd.concat(frames, ignore_index=True)
    res["prob"] = res.prob.astype("float32")
    res.to_parquet(OUT / a.out, index=False)
    if not a.limit and a.out == "law_decisions.parquet":
        log.to_parquet(OUT / "law_decisions_inputs.parquet", index=False)
        top10(res, sub).to_csv(OUT / "law_decisions_top10.csv", index=False, encoding="utf-8-sig")
    print("rows", len(res), "articles", len(arts))


if __name__ == "__main__":
    main()
