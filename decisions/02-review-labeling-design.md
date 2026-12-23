# Decision 02: review-labeling design (2026-12-22)

## Trigger
A4 found that zero-shot jeb fails on yes/no questions. The orchestrator probed 5 review-style sentences with a 6-option friction question and got ~2/5 right (OTP, fees and feature requests all mislabeled as transfer failures). Not publishable.

## Outcome (Google + orchestrator)
1. **Distillation:** Claude agents label ~3,000–5,000 stratified reviews (rarest classes first; ≥150–250 per core class, ≥50–100 per minority class) using a written rubric with Saudi banking edge cases → fine-tune ONE multi-task MARBERTv2/jeb encoder with 6 sequence-classification heads (not [MASK] prompting) → label all reviews.
2. **Evaluation:**
   - **Human check: human-verified ~200 (verify mode, anchoring caveat).** Updated 2026-12-23 (A13). The first plan was 200–300 blind gold labels by a native Saudi speaker (Jyad), 50–100 of them double-labeled. Jyad chose VERIFY mode instead (option A in `work-logs/ORCHESTRATION.md`): Jyad checked 200 test_human reviews with the Opus answers pre-filled and confirmed or fixed each answer. Result in `reports/human-verification.md`: 2 of 1,200 answers changed; A6 headline macro-F1 0.753 [0.695, 0.805] against the human-verified labels. Anchoring: in a 4-review blind check the AI differed from Jyad's blind answer twice, and Jyad took the AI answer both times. Report these labels as "human-verified", never as blind gold.
   - **LLM silver:** the rest of the 550, LLM-adjudicated, reported SEPARATELY.
   - Report the comparison zero-shot vs. fine-tuned vs. LLM teacher with Wilson/bootstrap CIs.
   - Never call LLM labels "gold".
3. **Leakage:** split BEFORE labeling; MinHash near-duplicate grouping so template reviews stay in one split.
4. **Imbalance:** class-weighted or focal loss; thresholds tuned on validation; Macro-F1 + per-head PR-AUC.
5. **Calibration:** per-head temperature scaling on a validation split; ECE, Brier, reliability diagrams; a low-confidence bucket = "uncertain".
6. **Cross-family check:** DROPPED by Jyad (2026-12-23: no GLM). State the limitation: all silver labels are Claude-family; the human anchor is Jyad's human-verified ~200 (verify mode, anchoring caveat), not blind gold.
7. Disagreement audit: 10–15 real error examples with dialect phrasing.

## Google answer (verbatim)

For credibility with Saudi bank and fintech data hiring managers, your proposed architecture—
[Highlight start]
distilling a frontier LLM into a fast local MARBERTv2 encoder and benchmarking zero-shot vs. fine-tuned vs. teacher LLM—is strong only if you add a human-verified gold slice and stop calling LLM-adjudicated labels "gold."
[Highlight end]
In banking and fintech (where SAMA compliance, Sharia/fee claims, and customer-friction KPIs get scrutinized), hiring managers immediately spot circular evaluation when the same LLM family generates silver labels and defines the ground truth.
1. Credibility for Saudi Bank Data Hiring Managers
What lands well: Showing cost/latency awareness (an RTX 2060 can't run frontier APIs over 60k reviews cheaply), dialect handling (Najdi, Hijazi, Gulf slang, Arabizi, mixed English fintech terms), and a clear teacher-student distillation story.
What hurts credibility: Reporting Cohen's 
𝜅
𝜅
⁠ between two LLM annotators as proof of "gold" quality. LLM-vs-LLM agreement measures prompt/model consistency, not domain validity—especially on Saudi-specific nuances like murabaha/fee wording, Absher/Nafath login friction, or SAR-denominated disputes.
Portfolio upgrade that actually differentiates: Frame the final table around Human-Verified Gold (stratified) + Disagreement Audit (e.g., 10–15 real error examples with exact dialect phrasing and what the model confused).
2. Label Counts & Architecture: Multi-Task vs. One Model per Head
Single multi-task MARBERTv2 (recommended first) with a shared backbone and 6 task heads:
Why: Your 6 heads share strong representations (e.g., a review complaining about a 25 SAR international transfer fee overlaps friction type, Sharia/fee transparency, and churn intent). On an RTX 2060, 1 multi-task pass is vastly easier to serve and benchmark than 6 separate checkpoints.
When to split a head: If one head has severe label noise or much lower F1 after tuning (often unmet need or Sharia/fee transparency), train a dedicated binary/multi-class head or second checkpoint only for that task.
How many training labels per head:
3,000–5,000 stratified reviews is a solid starting ceiling for distillation, provided you stratify by rarest classes first (not just star rating).
Rule-of-thumb floor per class: Aim for 
≥
𝟏
𝟓
𝟎
–
𝟐
𝟓
𝟎
⁠ examples for core classes, 
≥
𝟓
𝟎
–
𝟏
𝟎
𝟎
⁠ for minority classes (like competitor mention or Sharia/fee transparency), and 
≥
𝟑
𝟎
𝟎
–
𝟓
𝟎
𝟎
⁠ for your 550-review eval split's support to keep confidence intervals usable.
Mask-LM zero-shot note: Don't force MARBERTv2's [MASK] prompt for 6-head classification—use a proper sequence-classification multi-head architecture for fine-tuning, and keep the zero-shot [MASK] probe only as a historical baseline.
3. Human Labels in the Gold Set: How Many?
Yes—you need real human labels in the gold set, ideally native/fluent Saudi Arabic speakers familiar with banking apps.
Concrete split for a 550-review eval set:
200–300 human-labeled reviews as your primary Human Gold set (double-annotated on a 50–100 review overlap to report human inter-annotator agreement, plus adjudication).
Remaining 250–350 reviews: LLM-adjudicated Silver/Audit set for wider tail coverage, reported separately so hiring managers see exact metrics on Human Gold vs. LLM Silver.
If time/budget is tight, 150 human-labeled reviews (stratified across rare heads) is still far more credible for a portfolio than 0, as long as you publish Wilson/bootstrap confidence intervals.
4. Concrete Pitfalls & Exact Mitigations
LLM label bias (and same-family blind spots):
Fix: Run a cross-family spot check (e.g., audit 50–100 Claude labels with a second distinct model family before finalizing guidelines), and lock a written annotation rubric with Saudi banking edge cases (e.g., "app crashed during transfer" = friction + not necessarily churn; "switching to STC Pay/Alinma" = competitor mention).
Train/eval leakage:
Fix: Split before any pseudo-labeling or deduplication tweaks. Deduplicate near-identical app-store reviews (copy-pasted OTP/update complaints and rating-farming templates) using MinHash/embeddings grouped into the same split, and keep app-version/time-slice awareness if you want to test temporal drift.
Class imbalance:
Fix: Use stratified multi-label/joint sampling for train/val/test, class-weighted or focal loss (or per-head pos_weight for binary heads), and tune decision thresholds on validation—never rely on accuracy; report Macro-F1 and per-head PR-AUC.
Calibration after fine-tuning:
Fix: Distilled encoders are notoriously overconfident. Fit temperature scaling (per head for binary/multi-label, scalar for multiclass) on a dedicated validation split, then report ECE (Expected Calibration Error) and Brier score alongside a reliability diagram. Use calibrated probabilities to route low-confidence rows to an "uncertain / review" bucket in your analytics output.
If you share a bit more context, I can map out the exact head loss weights, stratification recipe, and portfolio metric table:
Annotation budget & time (human hours vs. API spend)
Exact label schemas (multi-label vs. mutually exclusive per head)
Target story (analytics/BI insights vs. ML engineering/latency)
Skip to previous prompt
AI Mode response is ready
