"""Build notebook.ipynb from the cells below, so the notebook's source lives in git as code.

Usage: python analysis/build_notebook.py   (then run it: jupyter nbconvert --execute --inplace notebook.ipynb)
"""
from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = []

cells += [md("""# Nevis: SEC-registered RIA market analysis

**Question:** which Registered Investment Advisers (RIAs) make up Nevis's market, how fast are they growing, and which are stretched for advisor capacity?

**Data:** every monthly SEC "Registered Investment Advisers" file from Dec 2021 to Dec 2026 (59 files; Oct and Nov 2025 were not published), parsed into one row per firm per year. How the table was built, and every decision behind it, is in `README.md` and `PROCESS_LOG.md`.

### Key findings
1. **The market is a long tail with a heavy top.** 10,637 SEC-registered firms manage advisory money. 8,770 of them (82%) are under $1B and hold 8% of advisory AUM; the 72 rankable firms over $50B hold 65% of it, and 60% of all advisors.
2. **AUM is outrunning advisors across the whole market.** From 2021 to 2026 advisory AUM grew 12.6% a year ($16.6T to $30.1T); advisor headcount grew 4.2% a year (336,549 to 414,261). In every segment and every window, 78% to 91% of firms grew AUM faster than advisors.
3. **At the top, growth is mostly bought.** About half of the 1- and 3-year leaders carry an acquisition or restructuring flag, and the 5-year leaders over $50B are consolidators (Focus Partners Wealth, Osaic, Cetera, Rockefeller, Cerity).
4. **Capacity strain is a business-model question as much as a staffing one.** The highest AUM per advisor belongs to retirement-plan consultants, investment offices and digital models. Among firms that serve households, the most stretched in the $1B-$10B segment run about $800M per advisor, more than 5x the segment median of $147M.
5. **For Nevis:** the $1B-$10B segment (1,610 firms, a median of 13 advisors, 7.6M clients) looks like the best fit: large enough to feel the operations load that AUM growth creates, and mostly too small to build their own automation. See section 7.
"""),
md("""## 1. Setup

The clean table is committed to the repo, so this notebook runs without downloading anything. To rebuild it from the SEC: `python pipeline/download.py` then `python pipeline/parse.py` (see README).

The selection rules (thresholds, flags, growth math) live in `analysis/helpers.py`, so the cells below stay short. Each rule is restated where it is used."""),
code("""import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path.cwd() / "analysis"))
import helpers as h

pd.set_option("display.max_colwidth", 70)
pd.set_option("display.width", 200)

df = h.load()       # one row per firm per year, 2021-2026
lat = h.latest(df)  # latest year, firms with advisory AUM that can be ranked
g = h.growth_table(df)
print(f"{len(df):,} firm-year rows | {df['crd'].nunique():,} firms | years {df['year'].min()}-{df['year'].max()}")"""),
]

cells += [md("""## 2. Key assumptions

**AUM means advisory AUM: the money advisors work with.** The case asks for AUM but doesn't say which figure. The SEC's reported AUM (Form ADV 5.F(2)(c)) counts everything a firm manages, so fund companies dominate it: Vanguard Group reports $11.1T, almost all of it Vanguard running its own funds. Since Nevis is built for advisors, this analysis counts only advisor-managed money, using Form ADV's breakdown of AUM by client type (Item 5.D):

| | Counted as advisory AUM |
|---|---|
| Every firm | **Never:** funds the firm runs itself (mutual funds, ETFs, BDCs, private funds) or institutional clients (banks, governments, insurers, sovereign wealth funds) |
| Firm offers financial planning (Item 5.G(1) = Yes) | Individuals, high net worth, pension and retirement plans, charities, corporations, other advisers, other |
| Firm doesn't (5.G(1) = No) | Individuals and high net worth only, minus money it manages inside another firm's wrap program (Item 5.I(2)(b)), where the advisor sits at the other firm |

Example: PIMCO reports $3.7T; its advisory AUM is $24.6B. Creative Planning reports $296B; its advisory AUM is $291B. The SEC figure stays in the table as `aum_total_reported`, and the parts always add back up to it.

**Other assumptions**
- **Each year = the December snapshot.** Each monthly file holds every firm's latest Form ADV, so Dec-to-Dec gives clean 1-year (2025-26), 3-year (2023-26) and 5-year (2021-26) windows. Most firms file their annual update by March, so the Dec 2026 figures mostly reflect fiscal year-end 2025.
- **Each SEC registration is a firm.** Affiliates are not rolled up to a parent: Form ADV has no parent field.
- **Segments use the latest year**, as the case asks, and each firm keeps its 2026 segment when its growth is measured.
- **Growth is annualized (CAGR)**, so 1-, 3- and 5-year figures compare like with like. A firm needs at least $100M of advisory AUM at the start of a window to be ranked, and growth is measured under the firm's current financial-planning answer at both ends.
- **Advisors = Form ADV 5.B(1)**, employees who perform investment advisory functions (research included).
- **Not ranked:** Managed Account Advisors (Merrill Lynch's account platform, whose AUM duplicates Merrill's) and the Vista Financial Advisors 2023 filing ($11.5T reported by a two-person firm). Firms with a suspect one-year jump are held out of that window's rankings and listed in section 6.
"""),
code("""# The 12 fields the case asks for, for the five largest firms by advisory AUM (Dec 2026).
required = {
    "sec_number": "SEC#", "firm_name": "Firm name", "website_best": "Website", "city": "City", "state": "State",
    "aum_advisory": "AUM (advisory, USD)", "clients_advisory": "Clients", "aum_advisory_per_client": "Avg AUM per client",
    "employees": "Employees", "advisors": "Advisors", "aum_advisory_per_advisor": "AUM per advisor",
    "latest_adv_filing_date": "Filing date",
}
top5 = lat.nlargest(5, "aum_advisory")[list(required)].rename(columns=required)
for c in ["AUM (advisory, USD)", "Avg AUM per client", "AUM per advisor"]:
    top5[c] = top5[c].map(h.fmt_money)
top5["Filing date"] = pd.to_datetime(top5["Filing date"]).dt.date
top5.reset_index(drop=True)"""),
]

cells += [md("""## 3. Market segments (latest year: Dec 2026)

How many RIAs fall into each AUM segment. Advisory AUM is the analysis basis; the SEC's reported AUM is shown alongside so the effect of the definition is visible."""),
code("""seg = pd.DataFrame({
    "Firms (advisory AUM)": h.segment_counts(df, "aum_advisory"),
    "Firms (SEC reported AUM)": h.segment_counts(df, "aum_total_reported"),
})
agg = lat.groupby("segment", observed=True).agg(aum=("aum_advisory", "sum"), advisors=("advisors", "sum"),
                                                 clients=("clients_advisory", "sum"),
                                                 med_advisors=("advisors", "median"),
                                                 med_aum_per_adv=("aum_advisory_per_advisor", "median"))
seg["Advisory AUM"] = agg["aum"].map(h.fmt_money)
seg["Share of advisory AUM"] = (agg["aum"] / agg["aum"].sum()).map(h.fmt_pct)
seg["Advisors"] = agg["advisors"].map("{:,.0f}".format)
seg["Median advisors per firm"] = agg["med_advisors"].map("{:,.0f}".format)
seg["Median AUM per advisor"] = agg["med_aum_per_adv"].map(h.fmt_money)
seg.loc["Total"] = [seg.iloc[:, 0].sum(), seg.iloc[:, 1].sum(), h.fmt_money(agg["aum"].sum()), "100.0%",
                    f"{agg['advisors'].sum():,.0f}", "", ""]
seg"""),
code("""# Where the firms are vs. where the money is.
share = pd.DataFrame({"Share of firms": [float((lat["segment"] == s).mean()) for s in agg.index],
                      "Share of advisory AUM": (agg["aum"] / agg["aum"].sum()).values}, index=agg.index.astype(str))
BLUE, ORANGE, INK, INK2 = "#257de0", "#f47230", "#191919", "#666666"
fig, ax = plt.subplots(figsize=(8, 3.6))
x = np.arange(len(share))
for i, (col, color) in enumerate([("Share of firms", BLUE), ("Share of advisory AUM", ORANGE)]):
    bars = ax.bar(x + (i - 0.5) * 0.38, share[col] * 100, width=0.36, color=color, label=col)
    for b, v in zip(bars, share[col] * 100):
        ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.0f}%", ha="center", fontsize=9, color=INK)
ax.set_xticks(x, [lbl.replace("$", r"\\$") for lbl in share.index], color=INK)  # "$" would start matplotlib math mode
ax.set_ylabel("% of total", color=INK2)
ax.set_ylim(0, 100)
ax.spines[["top", "right"]].set_visible(False)
ax.spines[["left", "bottom"]].set_color("#cccccc")
ax.tick_params(colors=INK2)
ax.legend(frameon=False, loc="upper center")
ax.set_title(r"82% of firms are under \\$1B; 65% of the money is in firms over \\$50B (Dec 2026)", fontsize=11, color=INK, loc="left")
plt.tight_layout()
plt.show()"""),
md("""**Reading it.** The market Nevis can sell to is overwhelmingly small firms by count, but the money and most of the advisors sit in a few dozen very large firms. On the SEC's reported AUM the picture is distorted: 434 firms look like they're over $50B, but only 73 are once fund and institutional money is removed. Most of the difference is asset managers, which Nevis doesn't sell to. (The 73 includes Merrill's account platform, which isn't ranked below, hence 72 in the tables.)"""),
]

cells += [md("""## 4. Who are the fastest-growing firms?

Annualized growth in advisory AUM over 1, 3 and 5 years, top 5 per segment. Rules: at least $100M of advisory AUM at the start of the window; start AUM measured under the firm's current financial-planning answer; firms with a suspect one-year jump (section 6) left out.

**Notes column:** "AUM jumped >5x in one year" means a step change that's most likely an acquisition or a restructuring of registrations, not organic growth. "Client mix reclassified" means advisory AUM grew far faster than the firm's total (it moved clients between Form ADV client types). Full ranked lists for every firm are in `outputs/`."""),
code("""h.show_growth(h.fastest_growing(g, "1y"), "1y")"""),
code("""h.show_growth(h.fastest_growing(g, "3y"), "3y")"""),
code("""h.show_growth(h.fastest_growing(g, "5y"), "5y")"""),
code("""# Typical growth, for context: median annualized advisory AUM growth by segment.
med = {}
for w in h.WINDOWS:
    ok = (g[f"aum_start_{w}"] >= h.MIN_START_AUM) & ~g[f"suspect_{w}"]
    med[w] = g[ok].groupby("segment", observed=True)[f"aum_cagr_{w}"].median().map(h.fmt_pct)
pd.DataFrame(med).rename(columns={"1y": "1 year", "3y": "3 years", "5y": "5 years"})"""),
md("""**Reading it.**
- **Growth is broad.** The median firm grew advisory AUM 15% to 20% in the last year and 9% to 17% a year over five years, larger segments faster. Part of that is the market: every firm's portfolio rose with it, so these lists show who grew fastest *relative to peers*, not pure new-client wins.
- **The extreme numbers are mostly step changes.** About half of the 1- and 3-year leaders carry a jump note: a firm going from $0.4B to $10B in a year (OpenArc) or $2B to $40B (Canterbury Consulting) is consolidating registrations or acquiring, not winning clients that fast.
- **The 5-year view is the most reliable.** Over $50B, the leaders are national consolidators: Focus Partners Wealth (69% a year), Osaic (63%), Cetera (55%), Rockefeller (46%), Cerity (42%). Under $1B, the leaders are small planning practices that grew from about $100M to about $1B. Those are organic growers that will soon cross into the next segment.
"""),
]

cells += [md("""## 5. Which firms are capacity-strained?

Highest advisory AUM per advisor (Dec 2026), top 10 per segment. Rules: firms of $1B and up need at least 10 advisors, so one- and two-person firms with a few very large clients don't fill the list (tested from 5 to 100 advisors; at 10 the skew settles in the $1B-$50B segments without dropping most firms). No minimum under $1B, where a one-advisor firm running $900M is genuinely stretched.

**Notes column** marks business models where high AUM per advisor is normal rather than strain: retirement-plan firms (advisors serve employers, not each employee) and digital, robo or workplace models (more than 2,000 clients per advisor)."""),
code("""h.show_capacity(h.capacity_strained(lat, df))"""),
md("""**Reading it.**
- **Medians first:** a typical advisor manages $70M in a firm under $1B, $147M at $1B-$10B, $191M at $10B-$50B and $150M over $50B.
- **Over $50B, the top of the list isn't household advisory.** Quantinno (direct indexing), Wealthfront and Betterment (robo), Natixis (managed accounts) and Captrust (retirement plans) run $1.3B to $6.3B per advisor because software, or the employer relationship, does most of the work. These are not strained in the way Nevis means.
- **$10B-$50B** is led by retirement-plan and institutional consultants (Advanced Capital Group, Canterbury, Highland Consulting): few, very large relationships per advisor.
- **$1B-$10B is where household-facing firms show real strain.** Aureus Asset Management and Welch & Forbes run about $825M-$840M per advisor across hundreds of clients, more than 5x the segment median. Firms like these are the clearest capacity-strained prospects for Nevis.
- **Under $1B,** the top firms are one-advisor practices at $800M-$980M each, with anywhere from a handful of clients to 450. For the ones with hundreds of clients (Altiora, Rudney, CFM Wealth Partners), that's one person carrying a full firm's workload.
"""),
]

cells += [md("""## 6. Which RIAs appear under-staffed?

Firms whose advisory AUM grew fastest *relative to* advisor headcount: the gap between annualized AUM growth and annualized advisor growth, in percentage points a year. Rules: at least $100M of advisory AUM and at least 5 advisors (10 for firms of $1B and up) at both the start and end of the window, so a move from 2 to 3 advisors doesn't read as +50%; firms with a suspect jump left out."""),
code("""h.show_understaffed(h.under_staffed(g, "1y"), "1y")"""),
code("""h.show_understaffed(h.under_staffed(g, "3y"), "3y")"""),
code("""h.show_understaffed(h.under_staffed(g, "5y"), "5y")"""),
code("""# How common is it? Share of firms whose AUM grew faster than their advisor count.
share_rows = {}
for w in h.WINDOWS:
    big = g["segment"] != h.SEGMENT_LABELS[0]
    mn = np.where(big, h.MIN_ADVISORS_1B_PLUS, h.MIN_START_ADVISORS)
    ok = ((g[f"aum_start_{w}"] >= h.MIN_START_AUM) & (g[f"advisors_start_{w}"] >= mn) & (g["advisors"] >= mn)
          & g[f"gap_{w}"].notna() & ~g[f"suspect_{w}"])
    share_rows[w] = g[ok].groupby("segment", observed=True)[f"gap_{w}"].apply(lambda s: (s > 0).mean()).map(h.fmt_pct)
pd.DataFrame(share_rows).rename(columns={"1y": "1 year", "3y": "3 years", "5y": "5 years"})"""),
code("""# The whole market: advisory AUM vs. advisor headcount, indexed to 2021 = 100.
ranked = df[(df["aum_advisory"] > 0) & ~df["analysis_flag"].isin(h.EXCLUDE_FROM_RANKINGS)]
m = ranked.groupby("year").agg(aum=("aum_advisory", "sum"), advisors=("advisors", "sum"))
idx = m / m.iloc[0] * 100
fig, ax = plt.subplots(figsize=(8, 3.6))
for col, color, label in [("aum", ORANGE, "Advisory AUM"), ("advisors", BLUE, "Advisors")]:
    ax.plot(idx.index, idx[col], color=color, lw=2, marker="o", ms=5)
    ax.text(idx.index[-1] + 0.1, idx[col].iloc[-1], f"{label} {idx[col].iloc[-1]:.0f}", va="center", fontsize=9, color=INK)
ax.set_xticks(idx.index)
ax.set_xlim(idx.index[0] - 0.2, idx.index[-1] + 1.3)
ax.set_ylabel("Index, 2021 = 100", color=INK2)
ax.spines[["top", "right"]].set_visible(False)
ax.spines[["left", "bottom"]].set_color("#cccccc")
ax.tick_params(colors=INK2)
ax.set_title("Advisory AUM up 81% since 2021; advisors up 23%", fontsize=11, color=INK, loc="left")
plt.tight_layout()
plt.show()
cagr_aum = (m["aum"].iloc[-1] / m["aum"].iloc[0]) ** (1 / 5) - 1
cagr_adv = (m["advisors"].iloc[-1] / m["advisors"].iloc[0]) ** (1 / 5) - 1
print(f"Advisory AUM {h.fmt_money(m['aum'].iloc[0])} -> {h.fmt_money(m['aum'].iloc[-1])} ({cagr_aum:.1%}/yr); "
      f"advisors {m['advisors'].iloc[0]:,.0f} -> {m['advisors'].iloc[-1]:,.0f} ({cagr_adv:.1%}/yr)")"""),
md("""**Reading it.**
- **Under-staffing is the norm, not the exception.** In every segment and window, 78% to 91% of firms grew AUM faster than advisors. Market-wide, AUM rose 81% over five years while advisor headcount rose 23%. Each advisor now carries more money and, usually, more clients.
- **Over $50B, the consolidators appear again** (Cetera, Osaic, Focus Partners Wealth): acquisitions add AUM faster than the firms add advisors to their own registration.
- **$1B-$10B leaders** pair fast AUM growth with flat or slow advisor growth: Vise AI Advisors (157% a year AUM vs. 6% advisors over 3 years), Neuberger Berman Canada (5-year AUM growth of 103% a year with fewer advisors).
- **Caution:** some of the largest gaps come from step changes (see notes), and AUM growth includes market returns that need no extra advisors. The gap is best read as "who is carrying more per advisor than they used to", not as a precise staffing shortfall.

### Held out for review: suspect one-year jumps
These firms' total AUM rose more than 10x in a single year *and* AUM per client rose more than 10x. A real acquisition brings clients with the assets, so this pattern points to a filing error or a change in what the firm reports. They are left out of the rankings for any window that includes the jump."""),
code("""rv = h.review_list(df)
pd.DataFrame({"Firm": h._title(rv["firm_name"]), "Year of jump": rv["year"],
              "Total AUM before": rv["prev_total"].map(h.fmt_money), "Total AUM after": rv["aum_total_reported"].map(h.fmt_money),
              "AUM per client, x": rv["per_client_x"].map("{:,.0f}x".format),
              "Segment today": rv["segment"].astype(str)}).reset_index(drop=True)"""),
]

cells += [md("""## 7. What this means for Nevis

**Market structure**
- **$1B-$10B: 1,610 firms, the best fit.** They hold $4.3T of advisory AUM, have 54,074 advisors and 7.6M clients, and a median of 13 advisors each. That's big enough to have real operations load (onboarding, meeting prep, account opening across several custodians) and mostly too small to build their own automation. 82% of them grew AUM faster than advisors last year.
- **Over $50B: 72 firms, few large deals.** They hold 65% of advisory AUM and 60% of advisors. Many are consolidators integrating acquired firms (Focus Partners Wealth, Osaic, Cetera, Cerity, Rockefeller), which is exactly where standardizing onboarding and operations across offices pays off. This is the enterprise motion, as with AlTi.
- **$10B-$50B: 185 firms**, a median of 91 advisors and the highest median AUM per advisor ($191M). Strong mid-market targets, though the top of the capacity list here is retirement-plan and institutional consultants, a different workflow.
- **Under $1B: 8,770 firms**, a median of 3 advisors. A long tail that fits a lighter, self-serve product rather than a sales-led one.

**Opportunity signals in this data**
- **Capacity:** AUM growing about 3x faster than advisor headcount market-wide (12.6% vs. 4.2% a year) is the core case for advisor-productivity software: firms are already absorbing more per advisor.
- **A ready-made prospect list:** household-facing firms in the $1B-$50B segments with high AUM per advisor and a positive AUM-vs-advisor gap. The full ranked lists in `outputs/` can be filtered to firms that offer financial planning and have no model note.
- **Retirement-plan firms (156 in 2026) and digital models (55)** look extreme on these metrics but have different workflows. Worth treating as separate segments rather than as the top of the strain list.
"""),
md("""## 8. Limitations
- **Coverage:** SEC-registered advisers only (generally $100M+ of AUM). About 15,000 smaller state-registered RIAs aren't in these files.
- **Advisory AUM is an approximation.** Form ADV doesn't say who services an account. Pension money still counts for planning firms (it overstates retirement-plan specialists), and some wrap and platform money is likely counted at more than one firm, so AUM shouldn't be summed across firms as a precise market total.
- **Growth includes market returns and acquisitions.** Neither can be separated exactly from Form ADV; acquisitions are flagged where a one-year jump points to one.
- **Advisor counts** (5.B(1)) include research staff, and firm-level figures can lag reality by up to a year.
- **The case's business questions are numbered 1, 2 and 5;** questions 3 and 4 weren't in the prompt. We asked the case team and received no reply before submitting.

## 9. How AI was used
The pipeline, notebook and checks were built with Claude (Anthropic) working in this repo. AI wrote the parsers and analysis code and proposed rules. Every rule was tested against real firms before being kept (PIMCO, Creative Planning, Captrust, Merrill Lynch, Vanguard), and several first drafts were thrown out because the data contradicted them: the client count in Item 5.C(1), a 50% wealth-share cutoff, a flat advisor minimum, and a wrap rule that cut real advisory networks. The data errors found along the way (a duplicate Sep 2025 file, an $11.5T filing, Vanderbilt's 140x jump, stale registrations including Bernard L. Madoff Investment Securities) were caught by checks the AI wrote and a person reviewed. `PROCESS_LOG.md` records each step and decision in order.
"""),
code("""# Full ranked lists for every firm, for filtering outside the notebook.
out = Path("outputs"); out.mkdir(exist_ok=True)
for w in h.WINDOWS:
    h.show_growth(h.fastest_growing(g, w, n=10_000), w).to_csv(out / f"fastest_growing_{w}.csv", index=False)
    h.show_understaffed(h.under_staffed(g, w, n=10_000), w).to_csv(out / f"under_staffed_{w}.csv", index=False)
h.show_capacity(h.capacity_strained(lat, df, n=10_000)).to_csv(out / "capacity_strained.csv", index=False)
sorted(p.name for p in out.iterdir())"""),
]

nb = nbf.v4.new_notebook()
nb["cells"] = cells
nb["metadata"] = {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                  "language_info": {"name": "python"}}
nbf.write(nb, ROOT / "notebook.ipynb")
print("wrote notebook.ipynb with", len(cells), "cells")
