# A14: naming check of reports/x-drafts.md

Date: 2026-12-23. Checked against Jyad's naming rule for public text: name no vendors, models or infrastructure (no "Claude", "Opus", "Anthropic", "RunPod", "GPU pod", "MARBERTv2", "jeb", "DuckDB", "Streamlit", "Docker", and no dollar costs of compute); say "AI agents" instead. `reports/x-drafts.md` was **not edited**. Line numbers refer to the file as it stood at 13:33 on 2026-12-23.

Method: a case-insensitive scan for every banned term and for related tool names (Hugging Face, Python, Parquet, Google, SQL, SARIMAX, Ridge, LightGBM, MCP, GLM, IBM, dollar amounts), then a read of every post.

## Violations: 12 names on 6 lines, in 4 of the 14 posts

| # | Line | Post | Text (quoted from the draft) | Banned names | Neutral wording (suggestion only) |
|---|---|---|---|---|---|
| 1 | 42 | English 5/7, caveat | "Caveat: a Claude Opus reader verified them, the human check is pending, …" | Claude, Opus | "Caveat: an AI agent verified them, no human has checked this list, …" |
| 2 | 52 | English 7/7 | "Method: Claude Opus labels (two passes plus adjudication) trained a MARBERTv2 classifier: 0.767 macro-F1 on held-out reviews." | Claude, Opus, MARBERTv2 | "Method: two independent AI-agent labeling passes plus adjudication trained a fine-tuned Arabic language model: …" |
| 3 | 54 | English 7/7, caveat | "Caveat: the test labels are Claude's too, and the human check is pending." | Claude | "Caveat: AI agents wrote the test labels too, …" |
| 4 | 88 | Arabic 5/7, caveat | «التأكيد كان بقراءة Claude Opus، …» | Claude, Opus | «التأكيد كان بقراءة وكيل ذكاء اصطناعي، …» |
| 5 | 98 | Arabic 7/7 | «الطريقة: تصنيفات Claude Opus (قراءتين مستقلتين وبعدها تحكيم) درّبت عليها نموذج MARBERTv2، …» | Claude, Opus, MARBERTv2 | «الطريقة: وكلاء ذكاء اصطناعي صنّفوا التقييمات (قراءتين مستقلتين وبعدها تحكيم)، ودرّبت عليها نموذج عربي، …» |
| 6 | 100 | Arabic 7/7, caveat | «تنبيه: تصنيفات الاختبار نفسها من Claude، …» | Claude | «تنبيه: تصنيفات الاختبار نفسها من الذكاء الاصطناعي، …» |

Count by name: Claude 6, Opus 4, MARBERTv2 2. No post names Anthropic, RunPod, a GPU or pod, jeb, DuckDB, Streamlit or Docker, and none gives a compute cost. Rewording changes post lengths, so re-check the 276-character budget in the drafts' line 9 after any edit.

## Checked, not counted

- **X and LinkedIn** (lines 1, 3, 9) appear in the posting instructions, not in post text, and name where to post, not what built the project.
- **"fine-tuned Arabic classifier"** (line 36) is generic. It names no model.
- **"SQL"** (lines 56 and 102: "Dashboard and the SQL behind every chart", «مع SQL ورا كل رسم») is a query language, not a vendor or product. It is borderline only under the "non-technical where possible" style rule. Jyad's call; the HF article says "the query and table behind it" instead.

## Outside the naming rule (noticed while checking; not violations of it)

- **Stale "human check pending".** Lines 42 and 54, and in Arabic lines 88 («والمراجعة البشرية ما خلصت للحين») and 100 («والتحقق البشري ما خلص»), say the human check is pending. `reports/human-verification.md` (regenerated 2026-12-23 18:14) shows 200 of 200 reviews verified. For post 7/7 the human-verified score is 0.753 (95% CI 0.695 to 0.805; `reports/human-verification.md` line 17) beside the 0.767 on AI labels. For post 5/7 the caveat still holds in substance: the VERIFY round did not cover the 431-review competitor list, so "no human has checked this list" is the accurate wording.
- **macro-F1 without a gloss** (lines 52 and 98). Jyad's style rule allows metrics such as F1 only with a plain-language gloss.
- **Quoted review-like phrases** (line 34: "deleted it" / "closed my account"; line 80: «حذفته» / «قفلت حسابي»). These read as quotes. If they are invented paraphrases, the privacy rule used for the HF article asks to label them as paraphrased.
