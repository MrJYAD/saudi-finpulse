"""Tests for data/processed/aliases/aliases.csv and ar_text.load_alias_patterns (FIX-C; AUDIT-C D-A1..D-A4).
Synthetic strings only. Run: .venv\\Scripts\\python.exe -I scripts\\test_aliases.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ar_text as AT  # noqa: E402

ALIAS = Path(__file__).resolve().parents[1] / "data" / "processed" / "aliases" / "aliases.csv"
al = pd.read_csv(ALIAS, dtype=str).fillna("")
assert list(al.columns) == ["app_key", "alias", "lang", "kind", "ambiguous", "safer_pattern", "match_policy"]
assert set(al.match_policy) == {"safe", "needs_context", "never_auto"}
assert ((al.ambiguous == "true") == (al.match_policy != "safe")).all()
assert al.app_key.nunique() == 18 and not al.duplicated(["app_key", "alias"]).any()
pol = {(r.app_key, r.alias): r.match_policy for r in al.itertuples()}

# D-A3: wrong aliases removed, SAB's current English name added
for a in ["BSF Albilad", "بنك ساب فرانسي", "ساب استثمار", "بنك الرؤية"]:
    assert a not in set(al.alias), a
assert pol[("sab", "Saudi Awwal Bank")] == "safe"
# D-A1: generic SAB phrases never auto-matched; bare «الأول» only with context
for a in ["البنك الأول", "البنك الاول", "بنك الأول", "بنك الاول", "الأول بنك", "الاول بنك", "تطبيق الأول", "تطبيق الاول"]:
    assert pol[("sab", a)] == "never_auto", a
assert pol[("sab", "الأول")] == "needs_context" and pol[("tabby", "تبي")] == "never_auto"
# D-A4: dialect / generic words flagged
for k, a in [("saib", "سايب"), ("barq", "بارق"), ("barq", "برق."), ("barq", "برق ي"), ("barq", "تحويل برق"),
             ("stc_bank", "تطبيق stc"), ("stc_bank", "تطبيق اس تي سي"), ("stc_bank", "ستي سي"), ("anb", "تطبيق العربي"),
             ("anb", "al arabi"), ("vision_bank", "vision app"), ("alinma", "الانمى"), ("alinma", "انمى")]:
    assert pol[(k, a)] != "safe", (k, a)

rx, terms = AT.load_alias_patterns(ALIAS)
N = AT.normalize


def hits(text):
    return {k for k, r in rx.items() if r.search(N(text))}


# never_auto / needs_context terms are not in the automatic term sets
assert N("البنك الاول") not in terms["sab"] and N("تبي") not in terms.get("tabby", set())
assert not ({N("سايب"), N("الاول")} & set().union(*terms.values()))
# D-A2: right word boundary
assert "alinma" not in hits("فيلم الانميشن جميل") and "barq" not in hits("ادخلت بارقام خاطئه")
assert "tabby" not in hits("الرد كان كتابيه فقط")
assert "sab" not in hits("افضل البنك الاول في المملكه") and "sab" not in hits("رجعنا لتطبيق الاول")
assert "tabby" not in hits("تبي تفتح حساب")
# true mentions still match (proclitics, stretched last letter, context phrases)
assert "alinma" in hits("حولت لبنك الانماء") and "tamara" in hits("شكرا تماراا") and "tabby" in hits("وتابي ممتاز")
assert "sab" in hits("انتقلت الى ساب الاول") and "sab" in hits("saudi awwal bank app")
assert "saib" in hits("تطبيق سايب ممتاز") and "saib" not in hits("الحساب سايب ومهمل")
assert "stc_bank" in hits("stc pay افضل") and "stc_bank" not in hits("تطبيق stc للاتصالات")
assert AT.competitor_hits(N("الراجحي افضل"), "al_rajhi", rx) == []
assert AT.competitor_hits(N("الراجحي افضل"), "snb", rx) == ["al_rajhi"]
print("ALL ALIAS TESTS PASSED")
