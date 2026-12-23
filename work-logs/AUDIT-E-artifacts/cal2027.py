import sys
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, r".\scripts\forecast")
import pandas as pd
import common as C
f = C.cal_monthly_features()
cols = ["ram_main_share", "last10_share", "eid_fitr_share", "post_eid_share", "pre_adha_share", "eid_adha_share", "n_paydays", "school_break_share", "summer_break_share"]
print((f.loc["2026-01-01":"2027-06-01", cols] * 1).round(3).to_string())
d = C.cal_daily()
x = d[(d.date >= "2027-01-25") & (d.date <= "2027-05-25")]
for c in ["c_ram_main", "c_last10", "c_eid_fitr", "c_post_eid", "c_pre_adha", "c_eid_adha"]:
    s = x[x[c] == 1].date
    print(c, s.min().date() if len(s) else None, s.max().date() if len(s) else None, len(s))
