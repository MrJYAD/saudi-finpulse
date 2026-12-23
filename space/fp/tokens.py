"""Design tokens. Series palettes were checked with the dataviz validator (light mode, surface #F7F8F5).

- APP_TYPE (all pairs): no hard fail; CVD 6.1 bank/BNPL and orange < 3:1, so every node and point
  that uses them also carries a text label (Sankey node names, row labels).
- CALENDAR (adjacent): passes; amber and lavender < 3:1, so the weave has a legend, row labels and a table.
- DIVERGING poles (all pairs): pass. SEQUENTIAL teal ramp: one hue, monotone lightness; the light end
  recedes to the surface by design and every heatmap cell carries a printed value.
- FRICTION_GROUP (I1, 'Why they leave'): involuntary indigo / voluntary amber pass (CVD dE 34.8, normal 39.2, on
  #FFFFFF and #F7F8F5); amber is below 3:1 on both surfaces, so the mix bars print their shares, the forests name
  every row and each card has a table. Unspecified problems use the CONTEXT grey (a context mark, not a series hue).
  They are the next free slots of the theme order on this tab (slots 1-4 are the app types). The masthead weave
  uses the same two hues for Ramadan and payday weeks in its own header chart and legend; every chart in the
  section names the groups in its own legend and table.
"""

PAPER = "#F7F8F5"
INK = "#16201C"
INK_2 = "#5C6762"
GRID = "#E3E7E1"
AXIS = "#C3C9C2"
PRIMARY = "#0A5F4E"

TEAL = "#008463"          # default single series
CONTEXT = "#A3ABA6"       # not significant / context marks
MARKET = "#16201C"        # market reference line (ink)

APP_TYPE_COLORS = {"bank": "#008463", "digital_bank": "#3A6FD8", "wallet": "#E46F2E", "bnpl": "#C2448F"}
APP_TYPE_LABELS = {"bank": "Bank", "digital_bank": "Digital bank", "wallet": "Wallet", "bnpl": "BNPL", "all": "All apps"}

CAL_COLORS = {
    "salary_week": "#D08B00",
    "post_salary_week": "#8A5B00",
    "ramadan": "#4A3FB0",
    "eid": "#9B91E6",
    "pos_peak": "#008463",
    "normal": "#E6E9E4",
}

DIV_POS = "#2F6FD6"       # better than market / uplift
DIV_NEG = "#D0533A"       # worse than market / drop
TINT_POS = "#D6E3F8"
TINT_NEG = "#F5D6CD"
TINT_MID = "#ECEEEA"

SEQ = ["#EEF6F2", "#D3EBE1", "#B0DACA", "#86C4AE", "#5BAA90", "#368F74", "#1B755C", "#0D5E49", "#074837", "#043428"]

STATUS_RED = "#DC3C3D"
STATUS_AMBER = "#FBB315"

# I1: friction groups of the 'Why they leave' section (validated above)
FRICTION_GROUP_COLORS = {"involuntary": "#4A3FB0", "voluntary": "#D08B00", "other_problem": CONTEXT}
FRICTION_GROUP_LABELS = {"involuntary": "Involuntary-type", "voluntary": "Voluntary-type", "other_problem": "Unspecified problem"}
