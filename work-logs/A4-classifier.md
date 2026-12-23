# A4 – jeb classifier, laws parsing, law decisions, alias dictionary

Status: all deliverables done and tested. Date 2026-12-22.

## 1. jeb: exact input format (from `models/jeb/model.py`, README, config; verified by reproducing README)

Repo `IJyad/jeb` = `model.py` (custom `nn.Module`, **no `trust_remote_code`**; plain PyTorch, I read all of it), `model.safetensors` (710,466,060 B, sha256 verified against the Hub ETag), `encoder/config.json` + `tokenizer/` (MARBERTv2), `config.json`, `jeb_config.json`, README, BENCHMARKS.md.
What `model.py` does: MARBERTv2 encoder -> 2-layer TransformerEncoder head (trained from scratch) -> `scorer` MLP giving one scalar per token. Loaded via `model.load(path, device)` (builds config from `encoder/`, loads safetensors; no network access).

**Prompt** (`ArabicDecisionModel.build`), one sequence per (text, question):

```
[CLS] <state text> [SEP] <instructions> [MASK] <key1>: <desc1> [MASK] <key2>: <desc2> ...
```

then `tokenizer(..., add_special_tokens=True)` wraps it again, so the real ids are
`[CLS][CLS] state [SEP] instructions [MASK] k1: d1 [MASK] k2: d2 ... [SEP]`.
The logit of option *i* is `scorer(head(encoder(ids)))` read **at option i's own [MASK] position**; probabilities = softmax over that question's options. Confidence = `(n*peak-1)/(n-1)`.

- Question dict: `{"id": {"type": "choice", "instructions": "<Arabic question>", "criteria": {key: description}}}`. Types: `choice` (softmax over options), `score` and `noul` are listed in the README but `model.py` only implements the `choice` path (type is ignored).
- Options are free text at request time (no retraining), README says keep <~20 options (trained on 2,3,4,6,8,10,12,16,20).
- **Each question needs its own sequence** (options live in the prompt) => no multi-question sharing; N questions = N forward passes (cheap, see benchmark).
- `max_len`: `model.predict` default 256; config says max_len 512 / head_max_len 192 (meaning of head_max_len undocumented). `model.predict` truncates the *tail* of the sequence, which silently deletes options for long texts (it returns an error dict). My wrapper truncates only the *state text* so all options always fit.
- Never generates text; output = probabilities only.

Code example (README form, English keys + Arabic descriptions):

```python
import sys; sys.path.insert(0, r"scripts"); import jeb_infer as J
m = J.load_model()                                  # cuda if available
q = {"id": "topic", "text_ar": "ما هو موضوع هذا المقال؟",
     "options": [{"id": "Finance", "key": "Finance", "text_ar": "اقتصاد ومال"},
                 {"id": "Sports",  "key": "Sports",  "text_ar": "رياضة"}]}
df = J.predict(["أعلنت الشركة عن أرباح قياسية في الربع الثالث"], q, model=m)   # text_idx, question_id, option_id, prob
```
`key` is optional; default key = the Arabic text itself (Arabic-only prompt).

**Verification**: `python scripts/jeb_infer.py --selftest`: wrapper vs `model.predict`: max |diff| 0.0000 (fp32) / 0.0002 (fp16). README example 1 reproduced (Finance, 0.981 vs README 0.982; confidence 0.978 = README). Example 2 (alarm intent) 0.9969 = README 0.997. Example 3 (sentiment) answer `neg` matches but confidence is 0.99 here vs 0.71 printed in the README (README number looks stale/illustrative; flagging, not an error in my wrapper since it equals `model.predict`).
(An early bug of mine – omitting the doubled CLS/trailing SEP – gave 0.01–0.03 diffs; fixed.)

## 2. Environment + benchmark

- torch 2.6.0+cu124 (installed from the official cu124 wheel), transformers, huggingface_hub, safetensors in `.venv`. `torch.cuda.is_available()` = **True**, RTX 2060 6 GB. Peak GPU memory in the benchmark: 957 MB.
- Install notes: the connection was slow/stalling; pip stalled on the 2.5 GB wheel, so I fetched it with `curl -C -` and installed the file. `hf download` of `model.safetensors` stalled at 100% without finalising (and the first resumed copy had a wrong hash); I re-downloaded with curl and verified sha256 == Hub ETag before moving it into `models/jeb`.
- Benchmark (1,000 short Arabic review-like texts (~8–12 words) × 1 question with 3 options, sorted by length, RTX 2060):

| precision | batch | time | throughput |
|---|---|---|---|
| fp16 autocast | 32 | 0.96 s | **1,041 texts/s** |
| fp16 autocast | 64 | 0.67 s | **1,496 texts/s** |
| fp32 | 32 | 1.87 s | 534 texts/s |

  Full 8-question run over 1,408 articles (median 49 words, up to 512 tokens) took ~33 s on GPU.
  Estimate for app reviews: 100k reviews × 1 question ≈ 1–2 min; × 5 questions ≈ 5–10 min.

## 3. Laws dataset and article parsing

`hf download IJyad/saudi-laws-data --repo-type dataset` -> `data/raw/laws/` (514 laws, `laws_catalog.json` with filename,title,category,description_*,keywords_*,year_hijri,royal_decree). Gated/proprietary: kept local; nothing printed beyond ≤230-char snippets for my own reading, none copied into logs.

`scripts/parse_laws.py` -> `data/processed/laws/articles.parquet`: **15,109 articles, 480/514 laws** (34 laws have no «المادة» headings: arrangements/decisions/rules; none in the banking subset). Columns: law_id (`L###` = catalog index), law_title, category, year (hijri), decree_no, article_no (int), article_heading (raw), article_text, n_words. Article words: median 41, mean 66, 914 articles >190 words.
Parsing rules: heading line = line beginning «المادة» + Arabic ordinal words/digits (parsed to int, incl. «الحادية عشرة», «السابعة والخمسون بعد المائة»); text = following lines until next heading or a «تعديلات المادة» block; amendment blocks («عدلت/أضيف/ألغي…», bullets) discarded; **first body occurrence per article number wins** (the files repeat each article in amendment history; so I keep the *original* text, not the latest amended wording); stubs <3 words skipped. Gaps within the banking subset (e.g. AML 14–16, 18, 28, 33, 50; Central Bank 8, 11, 13, 14, 16; Commercial Fraud 5, 13, 23, 25, 27) are articles that were stubs/repealed-and-restated in amendments; not fixed.

## 4. Banking-relevant subset (`scripts/build_subset.py` -> `banking_subset.csv`)

Rule: title regex (strong banking/finance/payments/consumer-finance/insurance/leasing/RE-finance/central bank/AML-CFT/e-commerce/data-privacy/debt-bankruptcy terms, any category) minus an exclude-title list (social insurance, customs, patents, trademarks, chambers, accounting profession, commercial registry, etc.); plus a text-density rule (≥40 banking-term hits and ≥12/1000 words) for laws in financial/commercial/real_estate/technology — the density rule added nothing beyond the title rule. Note: I did **not** restrict to the financial/commercial categories, because the key banking laws sit elsewhere (SAMA law, payments law and financial-supervision law are `administrative`/`constitutional`; AML/CFT/fraud are `criminal`).

**38 laws, 1,408 articles.** By category: commercial 11 laws/683 arts, administrative 5/89, financial 5/135, technology 5/120, criminal 4/175, constitutional 4/97, real_estate 4/109.
Laws: نظام البنك المركزي السعودي; نظام النقد العربى السعودى; نظام مراقبة البنوك; نظام مراقبة شركات التمويل; نظام مراقبة شركات التأمين التعاوني; تنظيم هيئة التأمين; نظام المدفوعات وخدماتها; نظام المعلومات الائتمانية; نظام الايجار التمويلي; نظام التمويل العقاري; نظام الرهن العقاري المسجل; نظام الرهن التجاري; نظام ضمان الحقوق بالأموال المنقولة; نظام المساهمات العقارية; نظام بيع وتأجير مشروعات عقارية على الخارطة; نظام صندوق التنمية العقارية (+1394هـ); نظام الإفلاس + لائحته; نظام الأوراق التجارية; نظام السوق المالية; نظام الرقابة المالية; نظام معالجة المنشآت المالية المهمة; نظام التجارة الإلكترونية; نظام التعاملات الإلكترونية; نظام حماية البيانات الشخصية; نظام نقل معلومات المتعاملين مع المنشآت الخاصة…; نظام مكافحة غسل الأموال; نظام مكافحة جرائم الإرهاب وتمويله + لائحته; نظام مكافحة الاحتيال المالي وخيانة الأمانة; نظام مكافحة الغش التجاري; نظام مكافحة جرائم المعلوماتية; تنظيم جمعية حماية المستهلك; تنظيم المركز الوطني لإدارة الدين; تنظيم بنك التصدير والاستيراد; نظام البنك السعودي للتسليف والادخار; نظام بنك المنشآت الصغيرة والمتوسطة. Full list with reasons: `banking_subset.csv`.
**Notable gap: no standalone consumer-protection law for banking** exists in the dataset (only the consumer-protection *association* regulation); SAMA consumer rules/circulars (e.g. banking-consumer protection principles, complaints handling) are not in this corpus. Expect weak positives for service availability/dispute deadlines/fee disclosure.

## 5. Typed questions and results

### 5a. As specified (binary: "yes"/"none") — FAILED the sanity check
Wording used (all start «هل … هذه المادة …؟»; options = [yes-sentence, «لا، لا علاقة لها بذلك»]), `scripts/run_law_decisions.py::QUESTIONS`:
- q_service_availability: هل تُلزم هذه المادة بضمان استمرارية الخدمة أو النظام وتوفرها للعملاء؟ / نعم، تُلزم باستمرارية الخدمة أو النظام وإتاحته
- q_dispute_timeline: هل تحدد هذه المادة إجراءات أو مدداً للنظر في الشكاوى أو المنازعات؟ / نعم، تحدد إجراءات أو مدداً للشكاوى والمنازعات
- q_fee_transparency: هل تُلزم هذه المادة بالإفصاح عن الرسوم أو التكاليف أو شروط العقد؟ / نعم، تُلزم بالإفصاح عن الرسوم أو التكاليف أو الشروط
- q_compensation: هل تمنح هذه المادة العميل تعويضاً أو استرداداً أو حقاً في الانتصاف؟ / نعم، تمنح العميل تعويضاً أو استرداداً أو انتصافاً
- q_consumer_protection: هل تحمي هذه المادة العميل أو المستهلك بوجه عام؟ / نعم، تحمي العميل أو المستهلك
- q_privacy_secrecy: هل تتعلق هذه المادة بسرية المعلومات المصرفية أو حماية البيانات الشخصية أو الخصوصية؟ / نعم، تتعلق بالسرية أو البيانات الشخصية
- q_penalty: هل تفرض هذه المادة عقوبة أو غرامة؟ / نعم، تفرض عقوبة أو غرامة
- q_licensing: هل تتعلق هذه المادة بترخيص أو إذن لمزاولة نشاط مالي؟ / نعم، تتعلق بالترخيص أو الإذن بمزاولة نشاط مالي

Outcome: P(yes) is high for most articles (mean 0.49–0.78; 1,000–1,300 of 1,408 above 0.5) and the top-10 are the same generic institutional/«يجوز …» articles for every question (e.g. Central Bank art. 10, E-Transactions art. 18, Financial Control art. 7). Against a keyword "silver" label the AUC was ≈ chance (mean 0.50; q_penalty 0.37, i.e. *inverted*). Changing the "none" wording to a contrastive one did not help (0.50). Consistent with the README's warning that bespoke questions outside intent/topic/sentiment/NLI get unreliable answers. Raw binary output kept in `law_decisions_binary_raw.parquet` (question_id × {yes,none}) for transparency; **do not use**.

### 5b. Shipped method: one multi-way topic question (the family jeb was trained on)
`q_topic`: «ما هو الموضوع الرئيسي لهذه المادة النظامية؟» with 13 options (Arabic descriptions as keys):
service_availability «استمرارية الخدمة وتوافرها للعملاء»; dispute_timeline «إجراءات الشكاوى والمنازعات ومددها»; fee_transparency «الإفصاح عن الرسوم والتكاليف وشروط العقد»; compensation «التعويض والاسترداد وجبر الضرر»; consumer_protection «حماية العميل والمستهلك»; privacy_secrecy «السرية والبيانات الشخصية والخصوصية»; penalty «العقوبات والغرامات»; licensing «الترخيص ومزاولة النشاط المالي»; plus 4 distractors x_board «صلاحيات المجلس والجهة الرقابية وتنظيمها», x_def «التعريفات ونطاق السريان», x_court «الاختصاص القضائي والإجراءات أمام المحاكم», x_collateral «الضمانات والرهن والديون»; and `none` «أحكام أخرى لا تدخل فيما سبق» (last, as requested). Run in both option orders and averaged (removes position bias). max_len 512.
Silver-label AUC (keyword labels, biased towards lexical hits, so only a rough guide): binary format 0.50 → 9-option topic 0.70 → 13-option, order-averaged **0.72** (service 0.56, dispute 0.74, fee 0.60, compensation 0.66, consumer 0.77, privacy 0.72, penalty 0.89, licensing 0.85). max_len 256 vs 512: no difference except service_availability.

Output `data/processed/laws/law_decisions.parquet` (40,832 rows): `law_id, article_no, question_id, option_id, prob, method`.
- `method=multiway_raw`: question_id `q_topic`, option_id = the 13 topic ids (probabilities sum to 1 per article).
- `method=multiway_derived`: for each of the 8 requested `q_*`: option_id `yes` = P(that topic), `none` = 1 − P. **These are rank scores, not calibrated probabilities** (P(yes) is rarely >0.5 except penalty/licensing/compensation). Use percentiles/ranks or top-k.
`law_id` → title/category via `articles.parquet`/`banking_subset.csv`. Top-10 per question (law, article number, prob only): `law_decisions_top10.csv`.

### 5c. Hand sanity check (I read the top 10 per question; counts = clearly on-topic)
| question | precision@10 | comment |
|---|---|---|
| q_penalty | 10/10 | all «يعاقب/غرامة» criminal-penalty articles (mostly CFT/fraud/cybercrime; e-commerce art. 18) |
| q_licensing | 10/10 | Banks Control art. 3,5; Capital Market 33,62; Finance Cos. 6,9; real-estate developer licensing; bankruptcy trustee licensing |
| q_privacy_secrecy | ~6/10 | Credit Info art. 6, Finance Cos. art. 15, PDPL art. 2,12, Capital Market art. 17 are right; rest weak |
| q_dispute_timeline | ~5/10 | Credit Info art. 8, Capital Market art. 25 (dispute committee), PDPL art. 34, E-commerce art. 22, Payments art. 13 right; CFT art. 23 not |
| q_consumer_protection | ~5/10 | consumer-association reg., credit-info (consumers), e-commerce art. 5, PDPL right; one repeal clause and some generic |
| q_compensation | ~2/10 | Commercial Fraud art. 22 (refund + damages) is a true hit; the rest are bankruptcy claim/creditor articles (false positives) |
| q_fee_transparency | ~2/10 | Finance Cos. art. 33 (early-settlement formula disclosure) correct; others are trustee fees/«الرقابة» |
| q_service_availability | ~1/10 | Payments art. 8 (access to payment systems) arguably; basically no signal. The corpus probably has no true "service continuity" article |

**Verdict:** penalty and licensing are usable; privacy, dispute, consumer-protection are moderate (use top-k and review); compensation, fee transparency and service availability should be treated as unreliable/exploratory — and may genuinely be rare in this corpus. Precision@10 is my judgement on 10 items each; no recall estimate.

## 6. Alias dictionary (`scripts/build_aliases.py` -> `data/processed/aliases/aliases.csv`)
483 rows, 18 apps, columns `app_key, alias, lang, kind (official|colloquial|misspelling|english|arabizi), ambiguous, safer_pattern`. 33 aliases flagged `ambiguous=true` with a safer replacement in `safer_pattern` (`|`-separated, e.g. «البلاد» -> «بنك البلاد|تطبيق بنك البلاد»; «الأول» -> «بنك الأول|ساب»; plain «stc»/«اس تي سي» -> «stc pay|stc bank»; «تبي» (= "wants" in Saudi dialect!) never use for Tabby; «برق»/«برك», «فيجن», «الاستثمار», «العربي», «الجزيرة», «الرياض», «الفرنسي», «الأهلي» (also the football club), «ساب»). Where an alias appeared both as ambiguous and non-ambiguous, ambiguous wins. SAB covers Alawwal merger names; SNB includes NCB/سامبا; ANB includes "arab national". Misspellings/arabizi are plausible generated variants, **not validated against real review text**; recommend a frequency check on the scraped reviews before adopting (drop any alias with 0 hits; inspect top-hit ambiguous ones). Case-insensitive match for Latin; normalise alef/ya/ta-marbuta/diacritics on both sides before matching.

## 7. Concerns for using jeb on app reviews
- Training data had tweets/dialect sentiment (ASTD, AJGT, Arabic Twitter) and MARBERTv2 is tweet-pretrained, so Saudi dialect should be fine; short reviews are cheap (~1,500/s fp16). Mixed Arabic/English or Arabizi reviews are out of domain («Arabic-only»).
- Reviews fit easily in 512 tokens; keep max_len 256–512 and keep question+options short (each option costs ~8–15 tokens).
- **Do not use yes/no "does it mention X" questions** (my law test shows chance-level). Use multi-way *topic/aspect* questions with 8–15 option phrases incl. distractors and an "other" option (what jeb was trained on: topic 7-way, intent up to 60 labels, sentiment 2–3 way), average both option orders, and read ranks not calibrated probabilities. Validate on ~200 hand-labelled reviews before trusting any label; the README itself says to fit a temperature on own data.
- Sentiment (pos/neg) is the safest use; add a neutral option and validate (ASTD/AJGT are mostly 2-class).

## Assumptions (conservative choices)
1. Output paths: the task wrote `R\processed\laws`; I used `R\data\processed\laws` (as in the main spec).
2. Options are serialised `<Arabic text>: <Arabic text>` unless `key` given (Arabic-only reading of the model card); the English-key README form is also supported and reproduces the card.
3. Default max_len 256 in `predict()` (model.predict default); law run used 512 (config max_len). Sequence structure replicates the tokenizer's doubled CLS/trailing SEP.
4. Law subset is wider than the two categories named in the brief (key banking laws sit in other categories); documented above. Article parsing keeps original (pre-amendment) text.
5. The binary yes/none format requested in the brief was run and rejected on evidence; the delivered `law_decisions.parquet` uses the multi-way topic format, with yes/none rows derived from it so the schema stays (law_id, article_no, question_id, option_id, prob).
6. Silver labels used only for choosing the format; precision numbers are my manual judgement.
7. Nothing from the dataset was uploaded; no token printed.

## Files
- scripts: `jeb_infer.py` (module+CLI: `--selftest`, `--bench`, `--text`), `parse_laws.py`, `build_subset.py`, `run_law_decisions.py`, `build_aliases.py`, `law_variants_eval.py`, `law_variants_eval2.py` (diagnostics)
- model: `models/jeb/`; raw laws: `data/raw/laws/`
- `data/processed/laws/`: `articles.parquet`, `banking_subset.csv`, `law_decisions.parquet`, `law_decisions_binary_raw.parquet`, `law_decisions_top10.csv`, `law_topic_multiway.parquet` (9-option diagnostic run)
- `data/processed/aliases/aliases.csv`
