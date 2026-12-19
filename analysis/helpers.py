"""Shared logic for the Nevis RIA notebook.

Every number in the notebook comes from data/clean/ria_firm_year.parquet (built by
pipeline/parse.py). The rules and thresholds below are explained in README.md and
PROCESS_LOG.md; they are kept here so the notebook stays short and readable.
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIRM_YEAR = ROOT / "data" / "clean" / "ria_firm_year.parquet"

LATEST_YEAR = 2026
WINDOWS = {"1y": 1, "3y": 3, "5y": 5}

# The four segments the case asks for, on advisory AUM.
SEGMENT_EDGES = [0, 1e9, 10e9, 50e9, np.inf]
SEGMENT_LABELS = ["< $1B", "$1B-$10B", "$10B-$50B", "> $50B"]

# Rows never ranked: a duplicate of another firm's AUM, or a filing error.
EXCLUDE_FROM_RANKINGS = {"duplicate_platform", "implausible_aum"}

# Growth: a firm needs at least this much advisory AUM at the start of a window,
# so a $5M firm that grows to $50M does not top the list.
MIN_START_AUM = 100e6

# Capacity and staffing: firms of $1B+ need at least this many advisors, so one- and
# two-person firms with a few large clients don't dominate. Under $1B, no minimum.
MIN_ADVISORS_1B_PLUS = 10
# Under-staffed: advisor growth from a tiny base swings wildly (2 to 3 advisors is +50%),
# so every firm needs at least this many advisors at the start of the window.
MIN_START_ADVISORS = 5

# A one-year jump is "suspect" when total reported AUM rises more than 10x AND AUM per client
# rises more than 10x. A real acquisition brings clients with the assets; a jump in AUM per
# client of that size points to a filing error or a change in what the firm reports
# (Vanderbilt Advisory Services: $2.1B to $291B in Dec 2026, same 146 advisors). Firms with a
# suspect jump inside a window are left out of that window's rankings and listed for review.
SUSPECT_JUMP_X = 10
# A one-year jump of more than 5x without that per-client signal is kept, with a note
# (most likely an acquisition or a restructuring of registrations).
BIG_JUMP_X = 5

# More than this many advisory clients per advisor points to a digital, robo or workplace
# model (Wealthfront ~22,000, Betterment ~30,000) rather than advisors serving households.
HIGH_CLIENT_LOAD = 2000


def load() -> pd.DataFrame:
    df = pd.read_parquet(FIRM_YEAR)
    df["segment"] = pd.cut(df["aum_advisory"], SEGMENT_EDGES, labels=SEGMENT_LABELS, right=False)
    df.loc[~(df["aum_advisory"] > 0), "segment"] = np.nan
    return df


def latest(df: pd.DataFrame) -> pd.DataFrame:
    """Firms in the latest year that have advisory AUM and can be ranked, with a plain-English
    note on business models that make AUM per advisor read high."""
    x = df[(df["year"] == LATEST_YEAR) & (df["aum_advisory"] > 0)]
    x = x[~x["analysis_flag"].isin(EXCLUDE_FROM_RANKINGS)].copy()
    cpa = x["clients_advisory"] / x["advisors"].where(x["advisors"] > 0)
    note = pd.Series("", index=x.index)
    note[x["analysis_flag"] == "retirement_plan_focus"] = "retirement plans: advisors serve employers"
    note[cpa > HIGH_CLIENT_LOAD] = "digital, robo or workplace model (>2,000 clients per advisor)"
    note[x["analysis_flag"] == "stale_filing"] = "latest filing over a year old"
    x["model_note"] = note
    return x


def segment_counts(df: pd.DataFrame, aum_col: str, year: int = LATEST_YEAR) -> pd.Series:
    x = df[(df["year"] == year) & (df[aum_col] > 0) & ~df["analysis_flag"].isin({"implausible_aum"})]
    seg = pd.cut(x[aum_col], SEGMENT_EDGES, labels=SEGMENT_LABELS, right=False)
    return seg.value_counts().reindex(SEGMENT_LABELS)


def cagr(end: pd.Series, start: pd.Series, years: int) -> pd.Series:
    """Compound annual growth rate. Blank when the start is 0 or missing."""
    ok = (start > 0) & (end >= 0)
    out = pd.Series(np.nan, index=end.index)
    out[ok] = (end[ok] / start[ok]) ** (1 / years) - 1
    return out


def jump_years(df: pd.DataFrame) -> pd.DataFrame:
    """For each firm and year, whether total reported AUM jumped versus the year before."""
    x = df.sort_values(["crd", "year"])[["crd", "year", "firm_name", "aum_total_reported", "clients_total"]].copy()
    grp = x.groupby("crd")
    prev_t = grp["aum_total_reported"].shift()
    prev_c = grp["clients_total"].shift()
    prev_y = grp["year"].shift()
    t_x = x["aum_total_reported"] / prev_t
    per_client_x = (x["aum_total_reported"] / x["clients_total"]) / (prev_t / prev_c)
    valid = (prev_y == x["year"] - 1) & (prev_t >= MIN_START_AUM)
    x["suspect_jump"] = valid & (t_x > SUSPECT_JUMP_X) & (prev_c > 0) & (x["clients_total"] > 0) & (per_client_x > SUSPECT_JUMP_X)
    x["big_jump"] = valid & (t_x > BIG_JUMP_X) & ~x["suspect_jump"]
    x["prev_total"], x["total_x"], x["per_client_x"] = prev_t, t_x, per_client_x
    return x


def start_aum_on_end_basis(start: pd.DataFrame, end_planning: pd.Series) -> pd.Series:
    """Start-year advisory AUM recalculated under the firm's CURRENT financial-planning answer.

    Without this, a firm that switches its 5G(1) answer shows a jump that is only the rule
    changing (Sterling Capital: No to Yes in 2026, adding $36B of pension money it already had).
    """
    wealth = start["aum_individual"].fillna(0) + start["aum_hnw"].fillna(0)
    if_planning = (start["aum_total_reported"] - start["aum_funds_managed"] - start["aum_institutional"]).clip(lower=0)
    if_not = wealth - np.minimum(start["aum_wrap_pm_other"].fillna(0), wealth)
    out = pd.Series(np.where(end_planning, if_planning, if_not), index=start.index)
    return out.where(start["aum_advisory"].notna())


def growth_table(df: pd.DataFrame) -> pd.DataFrame:
    """One row per firm in the latest year, with AUM and advisor growth over 1, 3 and 5 years.

    Firms are matched across years by CRD (the SEC's permanent firm ID). Each firm keeps
    the segment it is in today, as the case asks ("using latest available year"). Start-year
    AUM is measured under the firm's current financial-planning answer, so growth compares
    like with like.
    """
    base = latest(df)[["crd", "firm_name", "city", "state", "segment", "aum_advisory", "advisors",
                       "offers_financial_planning", "analysis_flag", "model_note", "website_best"]]
    jumps = jump_years(df)
    for label, n in WINDOWS.items():
        start = df[df["year"] == LATEST_YEAR - n].set_index("crd")
        end_planning = base.set_index("crd")["offers_financial_planning"]
        start_basis = start_aum_on_end_basis(start.reindex(end_planning.index), end_planning)
        s_aum = base["crd"].map(start_basis)
        in_window = jumps[(jumps["year"] > LATEST_YEAR - n) & (jumps["year"] <= LATEST_YEAR)]
        suspect = set(in_window.loc[in_window["suspect_jump"], "crd"])
        big = set(in_window.loc[in_window["big_jump"], "crd"])
        changed = base["crd"].map(start["offers_financial_planning"]) != base["offers_financial_planning"]
        # Advisory AUM up more than 5x while total reported AUM less than doubled: the firm
        # moved clients between Form ADV client types rather than growing (Skyview, 2026).
        total_x = base["crd"].map(df[df["year"] == LATEST_YEAR].set_index("crd")["aum_total_reported"]) \
            / base["crd"].map(start["aum_total_reported"])
        remixed = (base["aum_advisory"] / s_aum > 5) & (total_x < 2)
        notes = []
        for crd, ch, rm in zip(base["crd"], changed.fillna(False), remixed.fillna(False)):
            n_ = []
            if crd in big:
                n_.append("AUM jumped >5x in one year (likely acquisition or restructuring)")
            if ch:
                n_.append("planning answer changed; start AUM recalculated")
            if rm:
                n_.append("client mix reclassified (total AUM grew <2x)")
            notes.append("; ".join(n_))
        base[f"note_{label}"] = notes
        base[f"suspect_{label}"] = base["crd"].isin(suspect)
        s_adv = base["crd"].map(start["advisors"])
        base[f"aum_start_{label}"] = s_aum
        base[f"advisors_start_{label}"] = s_adv
        base[f"aum_cagr_{label}"] = cagr(base["aum_advisory"], s_aum, n)
        base[f"advisor_cagr_{label}"] = cagr(base["advisors"], s_adv, n)
        # Positive gap = AUM grew faster than advisor headcount.
        base[f"gap_{label}"] = base[f"aum_cagr_{label}"] - base[f"advisor_cagr_{label}"]
    return base


def fastest_growing(g: pd.DataFrame, window: str, n: int = 5) -> pd.DataFrame:
    x = g[(g[f"aum_start_{window}"] >= MIN_START_AUM) & g[f"aum_cagr_{window}"].notna() & ~g[f"suspect_{window}"]]
    return (x.sort_values(f"aum_cagr_{window}", ascending=False)
             .groupby("segment", observed=True).head(n)
             .sort_values(["segment", f"aum_cagr_{window}"], ascending=[True, False]))


def capacity_strained(lat: pd.DataFrame, df: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    j = jump_years(df)
    suspect_now = set(j.loc[j["suspect_jump"] & (j["year"] == LATEST_YEAR), "crd"])
    big = lat["segment"] != SEGMENT_LABELS[0]
    ok = (lat["advisors"] >= 1) & (~big | (lat["advisors"] >= MIN_ADVISORS_1B_PLUS)) & ~lat["crd"].isin(suspect_now)
    x = lat[ok & lat["aum_advisory_per_advisor"].notna()]
    return (x.sort_values("aum_advisory_per_advisor", ascending=False)
             .groupby("segment", observed=True).head(n)
             .sort_values(["segment", "aum_advisory_per_advisor"], ascending=[True, False]))


def under_staffed(g: pd.DataFrame, window: str, n: int = 5) -> pd.DataFrame:
    big = g["segment"] != SEGMENT_LABELS[0]
    min_adv = np.where(big, MIN_ADVISORS_1B_PLUS, MIN_START_ADVISORS)
    x = g[(g[f"aum_start_{window}"] >= MIN_START_AUM) & (g[f"advisors_start_{window}"] >= min_adv)
          & (g["advisors"] >= min_adv) & g[f"gap_{window}"].notna() & ~g[f"suspect_{window}"]]
    return (x.sort_values(f"gap_{window}", ascending=False)
             .groupby("segment", observed=True).head(n)
             .sort_values(["segment", f"gap_{window}"], ascending=[True, False]))


def review_list(df: pd.DataFrame) -> pd.DataFrame:
    """Suspect one-year jumps among firms that have advisory AUM today."""
    j = jump_years(df)
    lat = latest(df)[["crd", "segment", "aum_advisory"]]
    x = j[j["suspect_jump"]].merge(lat, on="crd")
    return x.sort_values("aum_total_reported", ascending=False)


def fmt_money(v) -> str:
    if pd.isna(v):
        return ""
    for div, unit in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(v) >= div:
            return f"${v / div:,.1f}{unit}"
    return f"${v:,.0f}"


def fmt_pct(v) -> str:
    return "" if pd.isna(v) else f"{v * 100:,.1f}%"


# ---------------------------------------------------------------------------
# Display: turn result frames into readable tables for the notebook.
# ---------------------------------------------------------------------------
def _title(s):
    return s.str.title().str.replace(" Llc", " LLC").str.replace(" Lp", " LP").str.replace(" Inc", " Inc")


def show_growth(t: pd.DataFrame, w: str) -> pd.DataFrame:
    return pd.DataFrame({
        "Segment": t["segment"].astype(str), "Firm": _title(t["firm_name"]), "State": t["state"].fillna(""),
        f"AUM {LATEST_YEAR - WINDOWS[w]}": t[f"aum_start_{w}"].map(fmt_money),
        f"AUM {LATEST_YEAR}": t["aum_advisory"].map(fmt_money),
        "AUM growth / yr": t[f"aum_cagr_{w}"].map(fmt_pct),
        "Note": (t[f"note_{w}"] + np.where((t[f"note_{w}"] != "") & (t["model_note"] != ""), "; ", "") + t["model_note"]),
    }).reset_index(drop=True)


def show_capacity(c: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Segment": c["segment"].astype(str), "Firm": _title(c["firm_name"]), "State": c["state"].fillna(""),
        "Advisory AUM": c["aum_advisory"].map(fmt_money), "Advisors": c["advisors"].map("{:,.0f}".format),
        "Clients": c["clients_advisory"].map(lambda v: "" if pd.isna(v) else f"{v:,.0f}"),
        "AUM per advisor": c["aum_advisory_per_advisor"].map(fmt_money), "Note": c["model_note"],
    }).reset_index(drop=True)


def show_understaffed(u: pd.DataFrame, w: str) -> pd.DataFrame:
    start = LATEST_YEAR - WINDOWS[w]
    return pd.DataFrame({
        "Segment": u["segment"].astype(str), "Firm": _title(u["firm_name"]),
        f"Advisors {start} → {LATEST_YEAR}": u[f"advisors_start_{w}"].map("{:,.0f}".format) + " → " + u["advisors"].map("{:,.0f}".format),
        "AUM growth / yr": u[f"aum_cagr_{w}"].map(fmt_pct),
        "Advisor growth / yr": u[f"advisor_cagr_{w}"].map(fmt_pct),
        "Gap (pts / yr)": (u[f"gap_{w}"] * 100).map("{:,.1f}".format),
        "Note": (u[f"note_{w}"] + np.where((u[f"note_{w}"] != "") & (u["model_note"] != ""), "; ", "") + u["model_note"]),
    }).reset_index(drop=True)
