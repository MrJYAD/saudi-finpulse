import sys
sys.stdout.reconfigure(encoding="utf-8")
import pandas as pd
P = r".\data\processed\forecast"
ab = pd.read_csv(P + r"\ablation.csv")
pd.set_option("display.width", 250)
for tid, design, learner, covid in (("national_monthly", "quarterly", "sarimax", "mask"), ("national_monthly", "quarterly", "sarimax", "dummy"),
                                    ("national_weekly", "dense_4w", "ridge", "exclude"), ("national_weekly", "quarterly", "ridge", "exclude")):
    g = ab[(ab.target_id == tid) & (ab.fold_design == design) & (ab.learner == learner) & (ab.covid == covid)]
    print("\n==", tid, design, learner, covid)
    print(g.pivot_table(index="subset", columns="ablation", values="mase").round(3).to_string())
    print(g.pivot_table(index="subset", columns="ablation", values="n").to_string())
    x = g[["ablation", "subset", "n_targets", "mae_reduction_vs_A0_pct", "mae_reduction_vs_A0_ci_lo", "mae_reduction_vs_A0_ci_hi", "dm_p_vs_A0",
           "seasons_improved_vs_A0", "n_seasons", "mae_reduction_vs_prev_pct", "mae_reduction_vs_prev_ci_lo", "mae_reduction_vs_prev_ci_hi", "dm_p_vs_prev"]]
    print(x.round(3).to_string(index=False))
