"""Build work-logs/A14-numbers.csv: one row per number (group) in reports/hf-article.md.

Checks: (1) the anchor finds exactly one sentence in the article, (2) every token of the number field
appears in that sentence, (3) the excerpt appears verbatim in the cited source line, (4) completeness:
every digit token and number word in the article is covered by some row of its sentence.
Run from the finpulse root: python -I build_trace.py
I1 (2026-12-23): rows for "Why they leave", the naming-rule rewording, README lines after finding 8 moved by 2.
"""
import csv, re, sys
from pathlib import Path

ROOT = Path.cwd()
ART = ROOT / "reports" / "hf-article.md"
OUT = ROOT / "work-logs" / "A14-numbers.csv"

# (number, anchor in the article sentence, source file, line, verbatim excerpt of that line, note)
M = [
    # title
    ("Two (clocks)", "# Two Clocks", "space/fp/masthead.py", 35, "how <em>two calendars</em> move card spending", "two clocks = the two calendars; the app's calendar chart is titled 'Two clocks' (masthead.py line 103); same title in the front matter"),
    ("62,000", "# Two Clocks", "README.md", 13, "the 62,559 Google Play Arabic reviews", "rounded down from 62,559 for the working title; same title in the front matter"),
    # hook
    ("27th; 2018", "paid salaries on the 27th", "reports/forecast-methods.md", 71, "The 27th with Ministry of Finance weekend shifts from 2018", ""),
    ("late 2016", "from late 2016, a solar calendar", "reports/forecast-methods.md", 70, "Solar (Burj) dates 2016-10..2017-12", "before that a Hijri date (line 69: Hijri-25th approximation to 2016-09)"),
    ("two (Eids); about 11 days", "the two Eids still follow", "reports/forecast-methods.md", 282, "Ramadan moves ~11 days a year.", "'earlier' each year: space/fp/masthead.py line 113; the two Eids = Eid al-Fitr and Eid al-Adha (README.md line 100)"),
    ("2016 and 2026", "Between 2016 and 2026", "reports/forecast-methods.md", 282, "Over 2016–26 it has only crossed Jun→Feb", ""),
    # chart marker 1
    ("Two (clocks); four (tabs)", "[CHART: Two clocks", "README.md", 18, "## The four tabs", "chart title 'Two clocks · ساعتان' at space/fp/masthead.py line 103"),
    # intro
    ("two (sources); one (calendar table)", "I joined two public sources", "README.md", 11, "FinPulse joins two public Saudi sources through one calendar table.", ""),
    ("January 2016", "monthly from January 2016", "README.md", 14, "monthly national values from 2016-01 to 2026-11 (131 months)", ""),
    ("2020", "monthly from January 2016", "reports/forecast-methods.md", 29, "2020-05-10 → 2026-12-13", "first weekly week 2020-05-10; the models train from 2020-08-02"),
    ("62,559", "Arabic reviews from one app store", "README.md", 13, "62,559 Google Play Arabic reviews", ""),
    ("one (app store)", "Arabic reviews from one app store", "README.md", 130, "One store and one window for comparisons.", ""),
    ("18", "Arabic reviews from one app store", "README.md", 13, "Arabic reviews of 18 banking, wallet and buy-now-pay-later (BNPL) apps", ""),
    ("March 2025 and November 2026", "Arabic reviews from one app store", "README.md", 13, "posted between 2025-03-01 and 2026-11-30", ""),
    ("95%", "Each headline number below carries its 95%", "README.md", 31, "each with its sample size and 95% confidence interval", ""),
    # card spending
    ("333 weeks from August 2020 to December 2026", "over 333 weeks", "README.md", 37, "These estimates come from 333 weeks of national POS data, 2020-08 to 2026-12.", ""),
    ("23% (95% CI 21% to 25%)", "Salary week runs 23% higher", "work-logs/AUDIT-E.md", 89, "salary week **+23%** [21, 25] (whole week);", "also README.md line 37"),
    ("12% (95% CI 10% to 13%)", "Salary week runs 23% higher", "work-logs/AUDIT-E.md", 90, "week after payday **+12%** [10, 13];", "also README.md line 37"),
    ("last ten nights; 27% (95% CI 16% to 38%)", "Ramadan's last ten nights runs 27%", "work-logs/AUDIT-E.md", 91, "Ramadan last-10 nights **+27% per day** [16, 38];", ""),
    ("18% below (Eid al-Fitr); 25% below (Eid al-Adha)", "Ramadan's last ten nights runs 27%", "work-logs/AUDIT-E.md", 93, "Eid holidays **−18%** (Fitr) and **−25%** (Adha) per day.", "per event day vs an ordinary day of the same season and trend (line 88)"),
    # chart marker 2
    ("23%", "the National total row shows the 23%", "work-logs/AUDIT-E.md", 89, "salary week **+23%** [21, 25] (whole week);", "the app chart's National total row reads +23.1% [21.1, 25.1], n = 333 weeks (space/data/mart_pos_elasticity_sector_weekly.parquet)"),
    # forecasts
    ("six (kinds of Hijri day)", "flag six kinds of Hijri day", "README.md", 100, "Six mutually exclusive Hijri day categories", ""),
    ("68% (95% CI 53% to 76%)", "in Ramadan and Eid weeks by 68%", "work-logs/AUDIT-E.md", 82, "cut forecast error by **68%** (MAE, 95% CI 53–76%, p=0.009;", "also README.md line 33"),
    ("22 distinct weeks; three seasons; 2023 to 2025", "I scored 22 distinct", "work-logs/AUDIT-E.md", 82, "22 distinct weeks, 3/3 seasons; backtest 2023–25", ""),
    ("all three (seasons)", "The calendar model won in all three", "work-logs/AUDIT-E.md", 82, "3/3 seasons", ""),
    ("30% (95% CI 18% to 44%)", "Payday terms did the same job", "work-logs/AUDIT-E.md", 83, "payday terms cut forecast error by **30%** (MAE, CI 18–44%, p<0.001)", "normal weeks"),
    ("7 (weeks); 1.23; 0.68", "In its 7 Ramadan and Eid weeks", "work-logs/AUDIT-E.md", 82, "Ramadan/Eid-week MASE was 1.23 without calendar and 0.68 with it (7 weeks).", "MASE on the 2026 holdout"),
    ("1.0", "In its 7 Ramadan and Eid weeks", "reports/forecast-methods.md", 23, "(1 = as bad as repeating last year)", "definition of the MASE scale"),
    # monthly
    ("32% (95% CI 2% to 47%); 13 months; 0.051", "in Ramadan and Eid months by 32%", "README.md", 35, "cut Ramadan/Eid-month error by 32% (95% CI 2–47%, p = 0.051, 13 months)", ""),
    ("0.05", "and 0.05 is the usual bar", "work-logs/A8b-marts.md", 191, "keeps p < 0.05 in 17 of 18 fits", "the significance threshold the project uses"),
    ("12-month; 0.320; 0.365", "On the 12-month holdout", "README.md", 35, "On the 12-month 2026 holdout, the no-calendar SARIMA scored MASE 0.320 and the selected calendar model 0.365", ""),
    ("0.662", "Both beat repeating last year", "README.md", 35, "Both models beat seasonal naive (0.662).", ""),
    ("3 (Ramadan or Eid months)", "the holdout's 3 Ramadan or Eid months", "work-logs/AUDIT-E.md", 108, "3 months and 7 weeks of Ramadan/Eid in the holdout", ""),
    ("three times; one (monthly setting)", "I looked at it three times", "README.md", 103, "The holdout has been looked at three times, and one monthly specification change followed a look", "the change made the reported monthly holdout worse: work-logs/AUDIT-E.md line 45"),
    ("37", "reproduced all 37 output files", "README.md", 103, "An independent full re-run reproduced all 37 output files byte for byte.", "the leak test (earlier forecasts identical) is the same line: changed earlier forecasts by exactly 0"),
    # what customers say
    ("six (questions)", "answered six questions about each review", "README.md", 80, "asks six questions of each review", ""),
    ("1.23% (95% CI 1.15% to 1.32%)", "Outright quits make up 1.23%", "README.md", 39, "**1.23% of reviews read as an outright quit** (95% CI 1.15–1.32%;", "also work-logs/A8b-marts.md line 142"),
    ("771 of 62,559", "That is 771 of 62,559", "README.md", 39, "771 of 62,559 reviews", ""),
    ("about one in 80", "That is 771 of 62,559", "README.md", 39, "771 of 62,559 reviews", "derived: 62,559 / 771 = 81.1"),
    ("18 apps; 0.2% to 5.4%", "the rate runs from 0.2% to 5.4%", "README.md", 39, "Across the 18 apps the rate runs from 0.2% (n = 814) to 5.4% (n = 316).", ""),
    ("75%", "more than 75% sure", "README.md", 39, "P(active quit) above 0.75", ""),
    ("20% to 35%", "about 20% to 35%", "README.md", 39, "under-counts real exits by about 20–35%", ""),
    ("493", "The model flagged 493 candidate reviews", "README.md", 41, "checked 493 candidates", ""),
    ("431", "It confirmed 431", "README.md", 41, "confirmed 431 reviews with a named destination", ""),
    ("18 (another of the 18 apps)", "It confirmed 431", "README.md", 13, "Arabic reviews of 18 banking, wallet and buy-now-pay-later (BNPL) apps", "the 431 named flows point to one of the 18 apps; 'other' and 'unnamed' destinations are excluded (work-logs/A8b-marts.md line 117)"),
    ("431; 76", "Of those 431, 76", "README.md", 41, "76 of the 431 state a move", "also work-logs/A8b-marts.md line 163"),
    ("69", "69 confirmed reviews ask for a feature", "reports/exec-memo.md", 25, "69 of the confirmed reviews ask for parity with a named rival", "also work-logs/A8b-marts.md line 113"),
    ("172; 165; 137 of the 138", "Of the 172 written about bank apps", "README.md", 41, "165 of 172 flows from bank apps name another bank, and 137 of 138 flows from BNPL apps name the other BNPL app", "also work-logs/A8b-marts.md line 166"),
    ("89.7% (95% CI 86.7% to 92.0%)", "About nine in ten of the model's candidates", "README.md", 41, "verified precision 89.7%, 95% CI 86.7–92.0%", ""),
    ("nine in ten", "About nine in ten of the model's candidates", "work-logs/A8b-marts.md", 112, "442 confirmed, 43 rejected, 8 ambiguous. Strict precision **89.7% [86.7%, 92.0%]**", "derived: 442 of 493 = 89.7%, about 9 in 10"),
    ("18 (apps pooled)", "Pooled over the 18 apps", "reports/exec-memo.md", 17, "Across the 18 apps, transfer and payment-failure complaints have higher odds in the week after payday", ""),
    ("17% higher odds; 1.17 (95% CI 1.04 to 1.31); 1,562 app-weeks", "Pooled over the 18 apps", "README.md", 45, "over 1,562 app-weeks (62,242 reviews) gives an odds ratio of 1.17 (95% CI 1.04–1.31, p = 0.009)", "17% higher odds = odds ratio 1.17 restated (as in work-logs/A12-numbers.csv line 135)"),
    ("18 times; one app; 17 (of 18 fits)", "I refitted the model 18 times", "work-logs/A8b-marts.md", 191, "the week-after effect keeps p < 0.05 in 17 of 18 fits", "each refit leaves one app out: space/fp/tab_bridge.py line 186"),
    ("one (wallet app)", "With one wallet app left out", "README.md", 45, "one wallet carries the effect", ""),
    ("one (chart name)", "[CHART: Leave one app out", "space/fp/tab_bridge.py", 182, '"Leave one app out",', "app chart title"),
    ("0.66", "The p-value rose to 0.66", "README.md", 45, "p = 0.66", "p-value with that wallet left out"),
    ("two times in three", "The p-value rose to 0.66", "README.md", 45, "p = 0.66", "derived: p = 0.66, about 2 in 3"),
    ("0.99 (95% CI 0.86 to 1.14)", "I found no rise in Ramadan weeks", "work-logs/A8b-marts.md", 188, "Ramadan (spline model): OR 0.99 [0.86, 1.14], p = 0.90.", ""),
    ("second (app); one (wallet)", "Until a second app shows", "README.md", 45, "Until a second app shows it", "one wallet: same line"),
    # why they leave (I1: the C1 / C2 numbers, audited in work-logs/I1-audit.md section 3)
    ("two (standard kinds of churn)", "the two standard kinds of churn", "work-logs/C1-churn-drivers.md", 11, "which friction customers name (voluntary vs involuntary);", "the two kinds = voluntary and involuntary; the groups are defined at C1-churn-drivers.md lines 113-114"),
    ("29,998", "Of the 29,998 reviews that name a problem", "work-logs/I1-audit.md", 38, "29,998 of the 62,559 window reviews name a problem", ""),
    ("65.5% (95% CI 65.0% to 66.0%)", "Of the 29,998 reviews that name a problem", "work-logs/I1-audit.md", 39, "involuntary-type 65.5% [65.0%, 66.0%]", ""),
    ("16 of the 18 apps", "Of the 29,998 reviews that name a problem", "work-logs/I1-audit.md", 40, "involuntary-type is the largest group in 16 of 18 apps", ""),
    ("1.38 (95% CI 1.12 to 1.70)", "a voluntary complaint carries 1.38 times", "work-logs/I1-audit.md", 42, "1.38 [1.12, 1.70], p = 0.003 (CR1 by app-week, 1,543 clusters)", "odds ratio of a rage-quit with app fixed effects"),
    ("1.04 (95% CI 0.83 to 1.29)", "it falls to 1.04", "work-logs/I1-audit.md", 44, "credit counted as involuntary: 1.04 [0.83, 1.29]", ""),
    ("2.13 (95% CI 1.50 to 3.02)", "at 2.13 times the odds of an unspecified complaint", "work-logs/I1-audit.md", 46, "credit decision vs an unspecified complaint: 2.13 [1.50, 3.02]", "the largest class odds ratio in the primary model (mart_churn_driver_models, main_quit)"),
    ("3,489", "On the agentic system's own labels (3,489", "work-logs/I1-audit.md", 45, "3,489 problem reviews", "the silver-label refit sample"),
    ("0.76 (95% CI 0.37 to 1.56)", "On the agentic system's own labels (3,489", "work-logs/I1-audit.md", 46, "silver labels 0.76 [0.37, 1.56]", ""),
    ("87%; two (BNPL apps)", "On the agentic system's own labels (3,489", "work-logs/I1-audit.md", 47, "87% of the 404 credit-decision reviews come from tabby and Tamara, the two BNPL apps", ""),
    ("6 of the 10 apps; 20", "top the list in 6 of the 10 apps", "work-logs/I1-audit.md", 49, "10 apps have at least 20 rage-quit reviews; login / OTP first in 6", ""),
    ("24.7% (95% CI 21.2% to 28.4%)", "they sit behind 24.7% of quit reviews", "work-logs/I1-audit.md", 51, "login / OTP sits behind 24.7% [21.2%, 28.4%] of the 771 rage-quit reviews", "population attributable fraction"),
    ("12 (earlier weeks)", "the same app's 12 earlier weeks", "work-logs/I1-audit.md", 28, "The baseline of week t uses weeks t-13..t-2 only.", "t-13..t-2 = 12 weeks, skipping t-1"),
    ("684 app-weeks; three (measures); 2,052 (tests); 21", "I tested 684 app-weeks on three measures", "work-logs/I1-audit.md", 53, "2,052 app-week tests (684 app-weeks, each tested on 3 metrics); 95 raw alerts (4.6%); 21 pass FDR", ""),
    ("6 (apps)", "I tested 684 app-weeks on three measures", "work-logs/I1-audit.md", 54, "the 21 FDR alerts fall in 14 app-weeks at 6 apps", ""),
    ("200 (shuffles); about 6", "When I shuffled each app's weeks 200 times", "work-logs/I1-audit.md", 55, "200 within-app shuffles leave 6.25 FDR alerts per shuffle on average", ""),
    ("July 26, 2026; 56.7%; 286; 10.4%", "In the week starting July 26, 2026", "work-logs/I1-audit.md", 57, "tabby, involuntary failure, week of 2026-07-26: 56.7% vs a baseline of 10.4% (n = 286)", ""),
    ("two (app updates)", "two app updates came out", "work-logs/I1-audit.md", 57, "releases 4.85.1 and 4.85.2; payday week", ""),
    ("46%", "cover 46% of all weeks", "work-logs/I1-audit.md", 58, "payday and post-payday weeks are 42 of the 91 weeks (46%)", ""),
    # how the labels were made
    ("six (questions); nine (options)", "My rubric asks six questions", "README.md", 80, "asks six questions of each review: the main friction (9 classes)", ""),
    ("two (passes); 4,850", "An agentic system labeled 4,850", "README.md", 81, "Two independent Claude Opus passes labelled 4,850 reviews", "I1: reworded for the naming rule (no vendor or model names in the article)"),
    ("262; third (pass)", "The passes disagreed on 262", "README.md", 81, "They disagreed on 262 reviews, and a third", "I1: reworded for the naming rule"),
    ("302", "re-labeled 302 reviews blind", "README.md", 82, "re-labelled 302 reviews blind, stratified toward hard cases", ""),
    ("91.7%; 95.7% to 100%; 2 (labels)", "Its answers matched the final label on 91.7%", "README.md", 82, "It matched the final label on 91.7% of friction labels and on 95.7% to 100% of the other questions, and it fixed 2 labels.", ""),
    ("4,000", "on 4,000 of those labels", "README.md", 89, "trained on 4,000 labels", ""),
    ("600; 250", "I used 600 more", "README.md", 89, "temperature-scaled on 600 validation reviews and tested on 250 held-out reviews", ""),
    ("142,603", "The model then labeled 142,603", "README.md", 95, "The model labelled 142,603 reviews.", ""),
    ("One (agentic system)", "One agentic system ran every step", "README.md", 83, "The annotators, the adjudicator and every auditor are Claude models", "one model family behind every step; I1: reworded for the naming rule"),
    ("200", "I checked 200 reviews myself", "reports/human-verification.md", 5, "200 / 200 reviews", ""),
    ("198 (of them); 99%", "I kept the system's answers on 198", "reports/human-verification.md", 47, "| **All 6 answers kept** | 2 / 200 reviews changed | 99.0% |", "derived: 198 = 200 − 2"),
    ("2 of the 1,200 answers", "I kept the system's answers on 198", "reports/human-verification.md", 49, "2 of 1200 answers changed.", ""),
    ("one click", "I could accept them with one click", "reports/human-verification.md", 6, "clicked ✓ All correct or fixed a question", "one click on All correct accepts all six answers; I1: the earlier source (A12-numbers.csv line 152) never held the excerpt"),
    ("4 (reviews); 24 (answers); six (per review)", "I had labeled 4 of the same reviews blind", "reports/human-verification.md", 58, "(4 × 6 = 24 answers)", "same line: labeled 4 of these reviews blind (no AI answer shown)"),
    ("22", "I had labeled 4 of the same reviews blind", "reports/human-verification.md", 62, "| all three agree | 22 |", ""),
    ("2 (the other 2)", "On the other 2, the system had disagreed", "reports/human-verification.md", 64, "| AI differed from his blind answer, he took the AI answer | 2 |", ""),
    ("Four (reviews)", "Four reviews are too few", "reports/human-verification.md", 68, "The sample is tiny: descriptive only.", "the 4 reviews of line 58"),
    ("99% (upper bound)", "so I read my 99% as an upper bound", "reports/human-verification.md", 11, "Read the agreement in section 2 as an upper bound.", "99% from line 47"),
    ("0.753 (95% CI 0.695 to 0.805)", "the model scored 0.753 macro-F1", "reports/human-verification.md", 17, "| A6 headline macro-F1 (5 heads) | 0.753 [0.695, 0.805] |", "weighted to the 300 test_human reviews; also line 80"),
    ("0.78", "I had set 0.78 as my target", "README.md", 91, "The plan's target was 0.78", "0.78 lies inside [0.695, 0.805] (reports/human-verification.md line 17)"),
    ("0.903", "It did best on whether the writer is leaving", "reports/human-verification.md", 75, "| Leaving? | 0.903 [0.827, 0.957] |", ""),
    ("0.545 (95% CI 0.399 to 0.699)", "It did best on whether the writer is leaving", "reports/human-verification.md", 77, "| Unmet need | 0.545 [0.399, 0.699] |", ""),
    ("88.9%", "On unmet needs it gets 88.9%", "reports/human-verification.md", 77, "| 88.9% |", "weighted accuracy"),
    # what I'd do differently
    ("200 (by app and star rating)", "I drew the 200 reviews", "reports/human-verification.md", 120, "test_human was sampled by app and stars, not by signal, so it holds few rare positives.", "200 from line 5"),
    ("zero (complaints to SAMA)", "I drew the 200 reviews", "reports/human-verification.md", 103, "| SAMA / outside-authority complaint ⚠ thin | 0 (≈0 of 300)", ""),
    ("one (Sharia concern)", "I drew the 200 reviews", "reports/human-verification.md", 104, "| Sharia-compliance concern ⚠ thin | 1 (≈1 of 300)", ""),
    ("two (hidden-fee complaints)", "I drew the 200 reviews", "reports/human-verification.md", 105, "| Hidden / unclear fees ⚠ thin | 2 (≈2 of 300)", ""),
    ("87; 68.5%", "The app counts 87 reviews", "README.md", 135, "confirmed 87 of 127 escalation candidates (precision 68.5%, 95% CI 60.0–75.9%)", ""),
]

NUMWORD = r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|second|third|half)\b"
DIGIT = r"(?<![A-Za-z])\d+(?:,\d{3})*(?:\.\d+)?%?"
# number words used as pronouns or idioms, not quantities
IGNORE = ["A typical one", "read each one", "a second thought", "an involuntary one", "one-time"]  # I1: the last two


def units(text: str):
    """Split the article into sentences (per line), keeping the line number."""
    out = []
    body_start = text.index("\n---\n", 4) + 5  # after the front matter
    pre = text[:body_start].count("\n")
    for i, line in enumerate(text[body_start:].split("\n"), pre + 1):
        if not line.strip():
            continue
        if line.startswith("[PENDING"):
            continue
        parts = re.split(r'(?<=[.!?])["”]?\s+(?=[A-Z0-9"“(\[])', line) if not line.startswith("[CHART") else [line]
        # re-attach a closing quote dropped by the split
        for p in parts:
            out.append((i, p.strip()))
    return out


def main() -> int:
    text = ART.read_text(encoding="utf-8")
    us = units(text)
    rows, errors, covered = [], [], {}
    for number, anchor, src, ln, excerpt, note in M:
        hits = [(i, s) for i, s in us if anchor in s]
        if len(hits) != 1:
            errors.append(f"anchor {anchor!r}: {len(hits)} sentence hits")
            continue
        art_line, sent = hits[0]
        # every digit token of the number field must be in the sentence
        for tok in re.findall(DIGIT, number):
            if tok not in sent:
                errors.append(f"{number!r}: token {tok!r} not in sentence {sent[:70]!r}")
        for w in re.findall(NUMWORD, number, flags=re.I):
            if not re.search(rf"\b{w}\b", sent, flags=re.I):
                errors.append(f"{number!r}: word {w!r} not in sentence {sent[:70]!r}")
        lines = (ROOT / src).read_text(encoding="utf-8").split("\n")
        if not (1 <= ln <= len(lines)) or excerpt not in lines[ln - 1]:
            errors.append(f"{number!r}: excerpt not in {src}:{ln} -> {lines[ln - 1][:120] if 1 <= ln <= len(lines) else 'out of range'!r}")
        covered.setdefault(sent, []).append(number)
        rows.append({"number": number, "sentence": sent, "article_line": art_line, "source_file": src, "line": ln,
                     "source_excerpt": excerpt, "note": note})
    # completeness: every number token in every sentence is covered by a row of that sentence
    for i, s in us:
        clean = s
        for ig in IGNORE:
            clean = clean.replace(ig, "")
        toks = re.findall(DIGIT, clean) + [w.lower() for w in re.findall(NUMWORD, clean, flags=re.I)]
        if not toks:
            continue
        fields = " ".join(covered.get(s, [])).lower()
        for t in toks:
            if t.lower() not in fields:
                errors.append(f"UNTRACED line {i}: {t!r} in {s[:90]!r}")
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["number", "sentence", "article_line", "source_file", "line", "source_excerpt", "note"])
        w.writeheader()
        w.writerows(rows)
    print(f"rows written: {len(rows)} -> {OUT}")
    print(f"sentences with numbers: {sum(1 for _, s in us if re.search(DIGIT, s) or re.search(NUMWORD, s, re.I))}")
    for e in errors:
        print("ERROR", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
