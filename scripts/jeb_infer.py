"""Batched inference wrapper around IJyad/jeb (models/jeb/model.py).

Input format (from model.py `build`):
    (tokenizer adds [CLS] ... [SEP]) so ids = [CLS][CLS] <state text> [SEP] <instructions> [MASK] <opt_key>: <opt_desc> [MASK] <opt_key>: <opt_desc> ...
The score of each option is the scorer output at that option's own [MASK]; probabilities are a softmax
over the options of ONE question. Each question therefore needs its own sequence (no sharing across questions).

Differences from model.predict(): batching, fp16 autocast, and *state-only truncation* (the original
truncates the tail of the sequence, which silently cuts off options for long texts).

CLI:  python jeb_infer.py --selftest | --bench [N] | --text "..." (uses a demo question)
"""
import argparse, os, sys, time
from pathlib import Path

import pandas as pd
import torch

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / "models" / "jeb"
DEFAULT_MAX_LEN = 256  # model.predict default; config says 512 (head_max_len 192) - see work log


def load_model(device=None):
    sys.path.insert(0, str(MODEL_DIR))
    import model as jeb_model  # models/jeb/model.py (reviewed: plain nn.Module, no remote code exec)
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    m = jeb_model.load(str(MODEL_DIR), device=device)
    m.eval()
    return m


def _tok_ids(tok, s):
    return tok(s, add_special_tokens=False)["input_ids"]


def _encode(m, text, q_pieces, max_len):
    """q_pieces = (instr_ids, [opt_ids,...]) precomputed. State is truncated so all options fit."""
    tok = m.tok
    instr_ids, opt_ids = q_pieces
    suffix_len = len(instr_ids) + sum(1 + len(o) for o in opt_ids)
    budget = max_len - 4 - suffix_len  # CLS CLS ... SEP ... SEP
    if budget < 8:
        raise ValueError(f"question+options need {suffix_len} tokens; raise max_len (now {max_len})")
    st = _tok_ids(tok, str(text))[:budget]
    ids = [tok.cls_token_id, tok.cls_token_id] + st + [tok.sep_token_id] + instr_ids  # model.build writes [CLS] and tokenizer adds another
    mpos = []
    for o in opt_ids:
        mpos.append(len(ids))
        ids += [m.mask_id] + o
    ids.append(tok.sep_token_id)  # tokenizer's own trailing [SEP]
    return ids, mpos


def _prep_question(m, question):
    tok = m.tok
    instr = _tok_ids(tok, question["text_ar"])
    opts = [_tok_ids(tok, f"{o.get('key', o['text_ar'])}: {o['text_ar']}") for o in question["options"]]
    return instr, opts


@torch.no_grad()
def predict(texts, question, batch_size=32, fp16=True, model=None, max_len=DEFAULT_MAX_LEN, progress=False):
    """question = {id, text_ar, options:[{id, text_ar}]} -> DataFrame(text_idx, question_id, option_id, prob).
    Each option is serialised as '<key>: <text_ar>'; key defaults to text_ar (Arabic-only) unless the
    option dict has a 'key' entry (README examples use English keys, e.g. 'Finance: اقتصاد ومال')."""
    m = model or load_model()
    dev = next(m.parameters()).device
    pieces = _prep_question(m, question)
    opt_ids = [o["id"] for o in question["options"]]
    n = len(opt_ids)
    enc = [_encode(m, t, pieces, max_len) for t in texts]
    order = sorted(range(len(texts)), key=lambda i: len(enc[i][0]))
    probs = torch.zeros(len(texts), n)
    use_amp = fp16 and dev.type == "cuda"
    for bi in range(0, len(order), batch_size):
        idx = order[bi:bi + batch_size]
        L = max(len(enc[i][0]) for i in idx)
        ids = torch.full((len(idx), L), m.tok.pad_token_id, dtype=torch.long)
        att = torch.zeros((len(idx), L), dtype=torch.long)
        mp = torch.tensor([enc[i][1] for i in idx])
        for r, i in enumerate(idx):
            s = enc[i][0]
            ids[r, :len(s)] = torch.tensor(s)
            att[r, :len(s)] = 1
        ids, att, mp = ids.to(dev), att.to(dev), mp.to(dev)
        with torch.autocast(device_type=dev.type, dtype=torch.float16, enabled=use_amp):
            h = m.enc(input_ids=ids, attention_mask=att).last_hidden_state
            h = m.head(h, src_key_padding_mask=~att.bool())
            sc = m.scorer(h).squeeze(-1)  # [B, L]
        logits = sc.float().gather(1, mp)  # [B, n]
        probs[torch.tensor(idx)] = torch.softmax(logits, -1).cpu()
        if progress and (bi // batch_size) % 50 == 0:
            print(f"  {bi}/{len(order)}", flush=True)
    P = probs.numpy()
    return pd.DataFrame({
        "text_idx": [i for i in range(len(texts)) for _ in range(n)],
        "question_id": question["id"],
        "option_id": opt_ids * len(texts),
        "prob": P.reshape(-1),
    })


def predict_many(texts, questions, **kw):
    """Several questions: one pass per question (the options live inside the sequence)."""
    m = kw.pop("model", None) or load_model()
    return pd.concat([predict(texts, q, model=m, **kw) for q in questions], ignore_index=True)


DEMO_Q = {"id": "topic", "text_ar": "ما هو موضوع هذا المقال؟",
          "options": [{"id": "Tech", "text_ar": "تقنية"}, {"id": "Finance", "text_ar": "اقتصاد ومال"},
                      {"id": "Politics", "text_ar": "سياسة"}, {"id": "Religion", "text_ar": "دين"},
                      {"id": "Medical", "text_ar": "طب وصحة"}, {"id": "Culture", "text_ar": "ثقافة"},
                      {"id": "Sports", "text_ar": "رياضة"}]}


def selftest():
    m = load_model()
    txt = "أعلنت الشركة عن أرباح قياسية في الربع الثالث من هذا العام"
    ref = m.predict(txt, {"topic": {"type": "choice", "instructions": DEMO_Q["text_ar"],
                                    "criteria": {"Tech": "تقنية", "Finance": "اقتصاد ومال", "Politics": "سياسة",
                                                 "Religion": "دين", "Medical": "طب وصحة", "Culture": "ثقافة",
                                                 "Sports": "رياضة"}}})["topic"]
    print("model.predict ref:", ref["answer"], ref["confidence"], ref["probabilities"])
    # my wrapper uses '<text_ar>: <text_ar>' - so for an apples-to-apples check use key=desc criteria
    q = dict(DEMO_Q)
    q["options"] = [{"id": o["id"], "text_ar": o["text_ar"]} for o in DEMO_Q["options"]]
    qk = dict(DEMO_Q)
    qk["options"] = [{"id": o["id"], "key": o["id"], "text_ar": o["text_ar"]} for o in DEMO_Q["options"]]
    for fp in (False, True):
        df = predict([txt], qk, model=m, fp16=fp)
        mine = dict(zip(df.option_id, df.prob.round(4)))
        d = max(abs(mine[k] - ref["probabilities"][k]) for k in mine)
        print(f"README-form (English keys) fp16={fp}: max|diff| vs model.predict = {d:.4f}  top={max(mine, key=mine.get)}")
    ref2 = m.predict(txt, {"topic": {"type": "choice", "instructions": q["text_ar"],
                                     "criteria": {o["text_ar"]: o["text_ar"] for o in q["options"]}}}, max_len=256)["topic"]
    for fp in (False, True):
        df = predict([txt], q, model=m, fp16=fp)
        mine = dict(zip(df.option_id, df.prob.round(4)))
        theirs = {o["id"]: ref2["probabilities"][o["text_ar"]] for o in q["options"]}
        d = max(abs(mine[k] - theirs[k]) for k in mine)
        print(f"wrapper fp16={fp}: max|diff| vs model.predict = {d:.4f}  top={max(mine, key=mine.get)}")


def bench(n=1000):
    m = load_model()
    import random
    random.seed(0)
    base = ["والله التطبيق ممتاز وسريع وما فيه مشاكل", "التحويل ما وصل وصار لي يومين انتظر والخدمة زفت",
            "ما قدرت ادخل على حسابي ابد، يقول خطأ", "رسوم البطاقة مرتفعة وما احد وضحها لي",
            "خدمة العملاء ردوا علي بسرعة وحلوا المشكلة", "التطبيق يعلق كل مرة اجي ادفع بالفاتورة"]
    texts = [random.choice(base) + " " + str(i) for i in range(n)]
    q = {"id": "sent", "text_ar": "ما هو شعور كاتب النص؟",
         "options": [{"id": "pos", "text_ar": "إيجابي"}, {"id": "neg", "text_ar": "سلبي"}, {"id": "none", "text_ar": "لا شيء مما سبق"}]}
    predict(texts[:64], q, model=m)
    for fp, bs in [(True, 32), (True, 64), (False, 32)]:
        if not torch.cuda.is_available() and fp:
            continue
        torch.cuda.synchronize() if torch.cuda.is_available() else None
        t = time.time()
        predict(texts, q, model=m, fp16=fp, batch_size=bs)
        torch.cuda.synchronize() if torch.cuda.is_available() else None
        dt = time.time() - t
        print(f"{n} short texts x 1 q  device={next(m.parameters()).device} fp16={fp} bs={bs}: {dt:.2f}s = {n/dt:.0f} texts/s")
    if torch.cuda.is_available():
        print("peak GPU mem MB:", torch.cuda.max_memory_allocated() // 2**20)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--bench", nargs="?", const=1000, type=int)
    ap.add_argument("--text")
    a = ap.parse_args()
    if a.selftest:
        selftest()
    elif a.bench:
        bench(a.bench)
    elif a.text:
        print(predict([a.text], DEMO_Q).to_string())
    else:
        ap.print_help()
