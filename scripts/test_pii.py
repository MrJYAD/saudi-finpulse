"""PII regression test for reviews.parquet (Gate-1 R1; extended by AUDIT-A 2026-12-23).
Usage: python -I test_pii.py [reviews.parquet]

Part 1 unit-tests the REAL clean_reviews.mask() on synthetic adversarial forms (all values fake) and on
negative controls that must stay unchanged. Part 2 scans the data. Any failure -> AssertionError."""
import sys, re, pathlib, unicodedata, importlib.util
import pandas as pd

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("clean_reviews", HERE / "clean_reviews.py")
cr = importlib.util.module_from_spec(spec); spec.loader.exec_module(cr)   # import-safe: pipeline runs only under __main__

# ---- Part 1: unit tests on synthetic values ------------------------------------------------------------
KC = "\ufe0f\u20e3"
MUST_MASK = [  # (input, secret that must not survive)
    ("0551234567", "0551234567"), ("055 123 4567", "0551234567"), ("0 5 5 1 2 3 4 5 6 7", "0551234567"),
    ("055.123.4567", "0551234567"), ("055/123/4567", "0551234567"), ("055_123_4567", "0551234567"),
    ("055\u060c123\u060c4567", "0551234567"), ("(055) 123 4567", "0551234567"), ("055  123  4567", "0551234567"),
    ("٠٥٥١٢٣٤٥٦٧", "0551234567"), ("05٥1٢3٤5٦7", "0551234567"), ("₀₅₅₁₂₃₄₅₆₇", "0551234567"), ("０５５１２３４５６７", "0551234567"),
    ("055\u200e1234567", "0551234567"), ("055\u200b1234567", "0551234567"), ("055\u2066123\u20694567", "0551234567"),
    ("".join(d + KC for d in "0551234567"), "0551234567"),
    ("+966551234567", "551234567"), ("+966 55 123 4567", "551234567"), ("00966551234567", "551234567"),
    ("+966 (0) 55 123 4567", "551234567"), ("wa.me/966551234567", "551234567"), ("551234567", "551234567"), ("55 123 4567", "551234567"),
    ("1023456789", "1023456789"), ("2123456789", "2123456789"), ("١٠٢٣٤٥٦٧٨٩", "1023456789"), ("1 0 2 3 4 5 6 7 8 9", "1023456789"),
    ("1023-456-789", "1023456789"), ("1023 456 789", "1023456789"), ("10 2345 6789", "1023456789"), ("2.123.456.789", "2123456789"),
    ("4111 1111 1111 1111", "4111111111111111"), ("4111.1111.1111.1111", "4111111111111111"), ("4111  1111  1111  1111", "4111111111111111"),
    ("SA03 8000 0000 6080 1016 7519", "0380000000608010167519"), ("SA0380000000608010167519", "0380000000608010167519"),
    ("ahmed.salem@example.com", "ahmed.salem"), ("محمد.سالم@example.com", "محمد.سالم"), ("ahmed @ example . com", "ahmed"),
    ("test_user at gmail dot com", "test_user"), ("ahmed(at)example.com", "ahmed"), ("ahmed[at]example[dot]com", "ahmed"),
    ("ahmed＠example.com", "ahmed"), ("test_user@gmail", "test_user"), ("test_user%40gmail.com", "test_user"), ("ahmed@ example.com", "ahmed"),
    ("https://www.instagram.com/ahmed.salem99/", "ahmed.salem99"), ("https://t.me/ahmed_salem", "ahmed_salem"),
    ("@ahmed_salem", "ahmed_salem"), ("سنابي ahmed_s99", "ahmed_s99"), ("للتواصل سناب abc.de", "abc.de"), ("insta: ahmed_x", "ahmed_x"),
]
MUST_KEEP = ["اتصلت على 8001241000 ولا احد يرد", "التحديث 1.0.0.2141 سيء", "حولت 2024/05/12 الساعة 10:30", "بتاريخ 12-05-2024",
             "2024-05-12 10:30", "شفت الاعلان في سناب tabby", "سناب chat", "installment plan", "OTP 123456 never arrived",
             "رصيدي 15000 ريال", "ممتاز 👍👍", "5/12/2024", "تحويل 1,500,000 ريال", "version 6.24.0"]

def digits(s):
    s = unicodedata.normalize("NFKC", s)
    return "".join(str(unicodedata.digit(c)) for c in s if unicodedata.digit(c, None) is not None)
unit_fail = []
for s, secret in MUST_MASK:
    out = cr.mask(s)
    leak = (any(secret[i:i + 7] in digits(out) for i in range(len(secret) - 6)) if secret.isdigit()
            else secret.lower() in unicodedata.normalize("NFKC", out).lower())
    if leak: unit_fail.append(("not masked", s, out))
for s in MUST_KEEP:
    if cr.mask(s) != s: unit_fail.append(("over-masked", s, cr.mask(s)))
print(f"{'unit: adversarial + controls':28s} cases={len(MUST_MASK) + len(MUST_KEEP)} failures={len(unit_fail)}")
for f in unit_fail: print("   ", f)

# ---- Part 2: data scan ----------------------------------------------------------------------------------
p = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "data/processed/reviews/reviews.parquet"
df = pd.read_parquet(p, columns=["review_uid", "text"])

def norm(t):
    t = unicodedata.normalize("NFKC", t if isinstance(t, str) else "")
    return "".join(str(d) if (d := unicodedata.digit(c, None)) is not None else c for c in t)

T = df.text.map(norm)
T = T.str.replace(r"\[[A-Z]+\]", " ", regex=True)  # drop already-masked tokens
S = r"[\s.\-_/\u060c()\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufe0e\ufe0f\u20e3]{0,3}"
checks = {
    "email": r"[\w.+-]+@[\w-]+\.[\w.-]+",
    "email obfuscated": r"[\w.+-]+\s*(?:\(at\)|\[at\]|\{at\})\s*[\w-]+|\b[\w.+-]+\s+at\s+(?:gmail|hotmail|yahoo|outlook|icloud)\s+dot\s+com\b|%40",
    "iban": r"\bSA\s?\d{2}",
    "phone +966/00966/9665": r"(?<!\d)(?:\+\s?966|00966|9665)",
    "phone 05x (spaced)": r"(?<!\d)0\s?5(?:[\s.\-]?\d){8}",
    "phone 05x (any separator)": rf"(?<!\d)0{S}5(?:{S}\d){{8}}(?!\d)",
    "phone 5xxxxxxxx": r"(?<!\d)5\d{8}(?!\d)",
    "national id spaced/grouped": r"(?<!\d)[12](?:(?:[ .\-]\d){9}|\d{3}[ .\-]\d{3}[ .\-]\d{3}|\d[ .\-]\d{4}[ .\-]\d{4})(?!\d)",
    "@handle": r"(?<![\w@])@[^\w\s]{0,3}[A-Za-z][A-Za-z0-9_.]{2,}",
    "social url": r"(?i)\b(?:instagram\.com|t\.me|twitter\.com|snapchat\.com/add|tiktok\.com)/@?\w",
}
fail = len(unit_fail)
for name, rx in checks.items():
    n = int(T.str.contains(rx, regex=True, flags=re.I).sum())
    print(f"{name:28s} hits={n}"); fail += n
# social-media cue followed by a non-whitelisted Latin token (personal handle)
cue = T.str.extractall(cr._CUE)[1].str.lower().str.rstrip(".") if len(T) else pd.Series(dtype=str)
n = int((~cue.isin(cr._HANDLE_OK)).sum()) if len(cue) else 0
print(f"{'social cue + handle':28s} hits={n}"); fail += n
# long digit runs, excluding the 800 hotline allow-list
runs = T.str.findall(r"\d{9,}").explode().dropna()
runs = runs[~runs.str.fullmatch(r"800\d{7}")]
print(f"{'digit runs >=9 (non-800)':28s} hits={len(runs)}"); fail += len(runs)
assert fail == 0, f"PII test FAILED: {fail} hits"
print("PASS")
