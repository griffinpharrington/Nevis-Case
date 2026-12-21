"""Parse the raw SEC Registered Investment Adviser files into clean tables.

Reads every monthly file in data/raw/ (CSV in ZIP, XLSX in ZIP, or plain XLSX),
keeps the Form ADV fields the analysis needs, cleans types, and writes:

  data/clean/ria_monthly.parquet    one row per firm per monthly snapshot
  data/clean/ria_firm_year.parquet  one row per firm per year (December snapshot)
  data/clean/ria_firm_year.csv      same table as CSV

Usage: python pipeline/parse.py
"""
import io
import re
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
OUT_DIR = ROOT / "data" / "clean"
CACHE_DIR = ROOT / "data" / "interim"  # one parsed file per month, so reruns skip finished months
PARSE_VERSION = 4  # bump when parse_month() changes, to rebuild the monthly cache

# Some months use slightly different header names for the same field.
HEADER_ALIASES = {
    "Current Status": "SEC Current Status",
    "Status Effective Date": "SEC Status Effective Date",
}

# Item 5.D: number of clients by client type. Letters a-n are the 14 client types
# (individuals, high net worth individuals, banks, investment companies, BDCs,
# pooled vehicles, pension plans, charities, government entities, other advisers,
# insurance companies, sovereign wealth funds, corporations, other).
CLIENT_TYPES = list("abcdefghijklmn")
CLIENT_COUNT_COLS = [f"5D({t})(1)" for t in CLIENT_TYPES]
# Column (2) is a "Fewer than 5 clients" checkbox some firms tick instead of a count.
FEWER_THAN_5_COLS = [f"5D({t})(2)" for t in CLIENT_TYPES]
# Column (3) is the AUM attributable to that client type.
CLIENT_AUM_COLS = {t: f"5D({t})(3)" for t in CLIENT_TYPES}

# Advisory AUM: the money advisors work with (see PROCESS_LOG.md, Steps 4 and 5).
# Step 4 removes two groups of client types from total reported AUM for every firm:
#   - funds the firm manages itself (the fund is the client): mutual funds/ETFs (d), BDCs (e),
#     pooled vehicles such as hedge and PE funds (f). An advisor allocating a client's money
#     into someone else's ETF is NOT removed: that money is reported under the client's type.
#   - institutional clients advisors rarely serve: banks (c), government entities (i),
#     insurance companies (k), sovereign wealth funds (l).
# Step 5 then splits firms by Item 5.G(1), "offers financial planning services":
#   - planning firms (5G(1) = Y) count individuals (a), HNW (b), and also pension plans (g),
#     charities (h), other advisers (j), corporations (m) and other (n). At these firms the
#     second group is mostly 401(k) plans, foundations and small businesses that advisors serve.
#   - firms without planning (5G(1) = N) count only individuals and HNW, minus any money they
#     manage as portfolio manager inside another firm's wrap program (Item 5.I(2)(b)). At these
#     firms (PIMCO, Parametric, Envestnet PMC) the advisor relationship sits at the other firm.
FUND_TYPES = list("def")
INSTITUTIONAL_TYPES = list("cikl")
WEALTH_TYPES = list("ab")
OTHER_ADVISORY_TYPES = list("ghjmn")

# Digital and platform firms: more individual + HNW clients per advisor than a person can serve.
# Robo-advisers (Betterment, Wealthfront), direct-indexing and SMA managers (Quantinno, Parametric)
# and account platforms (Envestnet PMC, Managed Account Advisors) land here. Their advisory AUM
# is set to 0 and kept in aum_sma_platform_removed. Applies to every firm, every year:
#   - more than 2,000 clients per advisor, or
#   - more than 500 clients per advisor at a firm that does not offer financial planning.
# Known cost: 18 small independent practices with real advisors (500-1,060 clients per advisor,
# $13.6B in Dec 2026) are also caught. No ADV column separates them from SMA managers.
PLATFORM_CLIENTS_PER_ADVISOR = 2000
PLATFORM_CLIENTS_PER_ADVISOR_NO_PLANNING = 500
# A planning firm whose counted AUM is more than half pension plans is labeled a retirement
# plan specialist: advisors there serve employers, so AUM per advisor reads high.
RETIREMENT_FOCUS_SHARE = 0.5

KEEP = {
    "Organization CRD#": "crd",
    "SEC#": "sec_number",
    "Primary Business Name": "firm_name",
    "Legal Name": "legal_name",
    "Website Address": "website_raw",
    "Main Office City": "city",
    "Main Office State": "state",
    "Main Office Country": "country",
    "SEC Current Status": "sec_status",
    "Latest ADV Filing Date": "latest_adv_filing_date",
    "5A": "employees",
    "5B(1)": "advisors",
    "5F(2)(a)": "aum_discretionary",
    "5F(2)(b)": "aum_non_discretionary",
    "5F(2)(c)": "aum_total_reported",
    "5F(2)(f)": "accounts",
    # Item 5.D(a)/(b): individual and high net worth clients, count and AUM.
    # Used to tell wealth managers (Nevis's target) apart from fund and institutional managers.
    "5D(a)(1)": "clients_individual",
    "5D(b)(1)": "clients_hnw",
    "5D(a)(3)": "aum_individual",
    "5D(b)(3)": "aum_hnw",
    "5G(1)": "planning_raw",
    "5I(2)(b)": "aum_wrap_pm_other",
}
NUMERIC = ["employees", "advisors", "aum_discretionary", "aum_non_discretionary", "aum_total_reported", "accounts",
           "clients_individual", "clients_hnw", "aum_individual", "aum_hnw", "aum_wrap_pm_other"]

SOCIAL_DOMAINS = ("facebook.com", "linkedin.com", "twitter.com", "x.com", "instagram.com", "youtube.com",
                  "pinterest.com", "tiktok.com", "vimeo.com", "threads.net", "medium.com", "yelp.com",
                  "google.com", "bit.ly", "linktr.ee", "douyin.com", "weibo.com", "wechat.com", "force.com",
                  "salesforce.com", "sharepoint.com", "office.com", "microsoft.com", "apple.com", "spotify.com",
                  "podbean.com", "libsyn.com", "substack.com", "glassdoor.com", "indeed.com", "smartasset.com",
                  "brokercheck.finra.org", "finra.org", "sec.gov", "adviserinfo.sec.gov", "wealthbox.com",
                  "calendly.com", "zoom.us", "orionadvisor.com", "schwab.com", "fidelity.com", "pershing.com")
SECOND_LEVEL_SUFFIXES = ("co.uk", "com.au", "co.jp", "com.hk", "com.sg", "co.nz", "com.br", "co.za")


def read_raw(path: Path) -> pd.DataFrame:
    """Read one monthly file as all-text columns, whatever its format."""
    if path.suffix.lower() == ".zip":
        zf = zipfile.ZipFile(path)
        inner = zf.namelist()[0]
        data = zf.read(inner)
        kind = Path(inner).suffix.lower()
    else:
        data = path.read_bytes()
        kind = path.suffix.lower()
    if kind == ".csv":
        df = pd.read_csv(io.BytesIO(data), dtype=str, encoding="latin-1", keep_default_na=False, na_values=[""])
    else:
        df = pd.read_excel(io.BytesIO(data), dtype=str, engine="calamine")
    df.columns = [HEADER_ALIASES.get(str(c).strip(), str(c).strip()) for c in df.columns]
    return df


def to_number(s: pd.Series) -> pd.Series:
    """'1,366,197,795.00' or '616901590' -> float. Blank -> NaN."""
    cleaned = s.astype("string").str.replace(",", "", regex=False).str.strip()
    return pd.to_numeric(cleaned, errors="coerce").astype("float64")


def clean_website(url) -> str | None:
    if not isinstance(url, str) or not url.strip():
        return None
    u = url.strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = u.split("/")[0].split("?")[0]
    if not u.startswith("www.") and u.count(".") == 1:
        u = "www." + u
    return u or None


def registrable_domain(host: str) -> str:
    """connect.creativeplanning.com -> creativeplanning.com"""
    parts = host.split(".")
    n = 3 if any(host.endswith("." + sfx) for sfx in SECOND_LEVEL_SUFFIXES) else 2
    return ".".join(parts[-n:])


NOT_FIRM_SITES = ("reddit.com", "giphy.com", "wix.com", "squarespace.com", "godaddy.com", "wordpress.com",
                  "ziprecruiter.com", "workday.com", "myworkdayjobs.com", "greenhouse.io", "lever.co", "icims.com")
JOB_WORDS = r"jobs|careers|career|recruit|talent|hiring"
GENERIC_WORDS = {"capital", "management", "advisors", "advisers", "advisory", "group", "wealth", "partners", "investment",
                 "investments", "financial", "company", "services", "asset", "assets", "global", "the", "and", "inc",
                 "llc", "corp", "corporation", "limited", "planning", "planners", "trust", "securities", "fund", "funds",
                 "invest", "advisor", "adviser", "co", "pc", "pa"}
VALID_DOMAIN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*\.[a-z]{2,}$")


def name_words(name) -> tuple[list[str], list[str]]:
    """All words of a firm name, and the distinctive ones (3+ letters, not generic)."""
    words = re.findall(r"[a-z0-9]+", str(name).lower())
    return words, [w for w in words if len(w) >= 3 and w not in GENERIC_WORDS]


def match_strength(domain: str, names) -> int:
    """2 = the domain is the firm's name (edwardjones, focuspartners, gsam), 1 = it contains a
    distinctive name word plus other text (edwardjonesbenefits, an advisor's own page), 0 = no match."""
    stem = domain.split(".")[0]
    best = 0
    for name in names:
        words, distinct = name_words(name)
        for k in range(len(words), 1, -1):              # initials of the first k words: gsam, pimco, zcg
            initials = "".join(w[0] for w in words[:k])
            if len(initials) >= 3 and stem.startswith(initials):
                rest = stem[len(initials):]
                for g in sorted(GENERIC_WORDS, key=len, reverse=True):
                    rest = rest.replace(g, "")
                if len(rest) <= 2:
                    return 2
        if not distinct:
            continue
        for k in range(len(words), 0, -1):          # longest run of name words at the start of the stem
            for start in range(len(words) - k + 1):
                run = "".join(words[start:start + k])
                if stem.startswith(run) and any(w in run for w in distinct):
                    rest = stem[len(run):]
                    for g in sorted(GENERIC_WORDS, key=len, reverse=True):
                        rest = rest.replace(g, "")
                    best = max(best, 2 if not rest else 1)
        if best == 0 and any(w in stem for w in distinct):
            best = 1
    return best


def pick_websites(monthly: pd.DataFrame) -> pd.Series:
    """Choose one website per firm (CRD) across all monthly snapshots.

    The SEC export shows only one of a firm's listed websites each month, often a social
    media page. A domain is kept only if it is well formed, isn't a social, platform or
    job site, and matches the firm's name or legal name; otherwise the firm gets no website.
    Domains that are the firm's name beat those that only contain a name word (personal
    advisor pages, benefits or careers sites); then more months in the latest year, then
    more months overall, then .com.
    """
    w = monthly.loc[monthly["website"].notna(), ["crd", "firm_name", "legal_name", "website", "snapshot_month"]].copy()
    w = w[w["website"].str.match(VALID_DOMAIN)]
    w["domain"] = w["website"].map(registrable_domain)
    excluded = w["domain"].isin(SOCIAL_DOMAINS + NOT_FIRM_SITES) | w["website"].isin(SOCIAL_DOMAINS)
    w = w[~excluded & ~w["website"].str.contains(JOB_WORDS)]
    w["recent"] = w["snapshot_month"] >= w.groupby("crd")["snapshot_month"].transform("max") - pd.DateOffset(months=11)
    g = w.groupby(["crd", "domain"]).agg(months=("snapshot_month", "size"), recent=("recent", "sum"),
                                         firm_name=("firm_name", "last"), legal_name=("legal_name", "last")).reset_index()
    # The business name ranks above the legal name (Vanderbilt Advisory Services, legal name PFG Investments).
    g["strength"] = [max(match_strength(d, (f,)), match_strength(d, (l,)) - 0.5)
                     for d, f, l in zip(g["domain"], g["firm_name"], g["legal_name"])]
    g = g[g["strength"] > 0]
    g["is_com"] = g["domain"].str.endswith(".com")
    best = g.sort_values(["crd", "strength", "recent", "months", "is_com"],
                         ascending=[True, False, False, False, False]).drop_duplicates("crd")
    return best.set_index("crd")["domain"].map(lambda d: "www." + d)


def parse_month(path: Path) -> pd.DataFrame:
    raw = read_raw(path)
    out = pd.DataFrame({new: raw[old] if old in raw.columns else pd.NA for old, new in KEEP.items()})

    for c in NUMERIC:
        out[c] = to_number(out[c])

    # Total clients = sum of Item 5.D client counts across all client types.
    counts = pd.DataFrame({c: to_number(raw[c]) if c in raw.columns else np.nan for c in CLIENT_COUNT_COLS})
    fewer = pd.DataFrame({c: raw[c].notna() if c in raw.columns else False for c in FEWER_THAN_5_COLS})
    # A ticked "fewer than 5" box with no count is counted as 1 client (the minimum),
    # so the total is a lower bound. The flag records that an estimate was used.
    fewer_only = pd.DataFrame(fewer.values & counts.isna().values, columns=CLIENT_TYPES)
    counts.columns = CLIENT_TYPES
    per_type = counts.fillna(0) + fewer_only.astype(float)   # clients by type, estimates included
    no_client_data = counts.isna().all(axis=1) & ~fewer_only.any(axis=1)
    planning = out["planning_raw"].astype("string").str.strip().str.upper().str.startswith("Y").fillna(False)
    out["offers_financial_planning"] = planning.astype(bool)
    out["clients_total"] = per_type.sum(axis=1).where(~no_client_data)
    out["clients_advisory"] = np.where(planning,
                                       per_type[WEALTH_TYPES + OTHER_ADVISORY_TYPES].sum(axis=1),
                                       per_type[WEALTH_TYPES].sum(axis=1))
    out["clients_advisory"] = out["clients_advisory"].where(~no_client_data)
    out["clients_includes_estimate"] = fewer_only.any(axis=1)

    # AUM by client type -> advisory AUM. The 5.D(3) amounts add up to total AUM for every firm
    # (checked: 100% of firms within 1%), so total = advisory + funds managed + institutional.
    aum_by_type = pd.DataFrame({t: to_number(raw[c]) if c in raw.columns else np.nan
                                for t, c in CLIENT_AUM_COLS.items()}).fillna(0)
    out["aum_funds_managed"] = aum_by_type[FUND_TYPES].sum(axis=1)
    out["aum_institutional"] = aum_by_type[INSTITUTIONAL_TYPES].sum(axis=1)
    out["aum_pension"] = aum_by_type["g"]
    wealth = aum_by_type[WEALTH_TYPES].sum(axis=1)
    other = aum_by_type[OTHER_ADVISORY_TYPES].sum(axis=1)
    wrap = out["aum_wrap_pm_other"].fillna(0)
    # Firms without planning: other client types are excluded, and wrap money managed for other
    # firms' programs comes off their individual/HNW money (never below zero).
    out["aum_other_types_excluded"] = np.where(planning, 0.0, other)
    out["aum_wrap_removed"] = np.where(planning, 0.0, np.minimum(wrap, wealth))
    after_step4 = (out["aum_total_reported"] - out["aum_funds_managed"] - out["aum_institutional"]).clip(lower=0)
    out["aum_advisory"] = np.where(planning, after_step4, wealth - out["aum_wrap_removed"])

    out["crd"] = to_number(out["crd"]).astype("Int64")
    out["sec_number"] = out["sec_number"].astype("string").str.strip()
    for c in ["firm_name", "legal_name", "city", "state", "country", "sec_status"]:
        out[c] = out[c].astype("string").str.strip()
    out["website"] = out["website_raw"].map(clean_website)
    out["website_is_social"] = out["website"].fillna("").str.contains("|".join(SOCIAL_DOMAINS))
    out["latest_adv_filing_date"] = pd.to_datetime(out["latest_adv_filing_date"], format="mixed", errors="coerce")

    out["snapshot_month"] = pd.Period(path.name[:7], freq="M").to_timestamp()
    out["source_file"] = path.name
    return out.drop(columns=["website_raw", "planning_raw"])


# A filing is flagged as implausible when it reports more than $100B of AUM per employee.
# Only one filing in five years trips this: Vista Financial Advisors (2 employees) reporting
# $11.5 trillion from May 2023 to Mar 2024. The next-highest is Jobs Peak Advisors at $74B per employee in one
# monthly file (May 2026); in the December snapshots, Virtus Investment Advisers at $52B (2026, 1 employee).
IMPLAUSIBLE_AUM_PER_EMPLOYEE = 100e9

# Firms whose Form ADV figures the SEC found to be false. Every filing they made is treated
# as implausible. Vista Financial Advisors (CRD 316306): the SEC charged the firm and its CEO
# with material misrepresentations in its Form ADV filings (Litigation Release 25848, Sept 2023)
# and cancelled its registration. Its 2022 filing ($10B from one client) is caught only by this list.
KNOWN_FALSE_FILINGS = {316306}


def flag_implausible(df: pd.DataFrame) -> pd.DataFrame:
    """Flag filings whose AUM cannot be right, and blank their advisory AUM so they
    can't distort segments, rankings or growth. The reported total is left as filed."""
    bad = (df["employees"] > 0) & (df["aum_total_reported"] / df["employees"] > IMPLAUSIBLE_AUM_PER_EMPLOYEE)
    bad |= df["crd"].isin(KNOWN_FALSE_FILINGS)
    df["data_quality_flag"] = np.where(bad, "implausible_aum", None)
    df.loc[bad, ["aum_advisory", "aum_funds_managed", "aum_institutional", "aum_pension",
                 "aum_other_types_excluded", "aum_wrap_removed"]] = np.nan
    return df


def apply_platform_rule(df: pd.DataFrame) -> pd.DataFrame:
    """Zero out advisory AUM at digital and platform firms (see PLATFORM_* above)."""
    clients = df["clients_individual"].fillna(0) + df["clients_hnw"].fillna(0)
    per_advisor = np.where(df["advisors"] > 0, clients / df["advisors"], np.nan)
    df["individual_hnw_clients_per_advisor"] = per_advisor
    caught = (per_advisor > PLATFORM_CLIENTS_PER_ADVISOR) | (
        ~df["offers_financial_planning"] & (per_advisor > PLATFORM_CLIENTS_PER_ADVISOR_NO_PLANNING))
    caught = pd.Series(caught, index=df.index) & df["aum_advisory"].notna()
    df["digital_or_platform"] = caught
    df["aum_sma_platform_removed"] = np.where(caught, df["aum_advisory"], 0.0)
    df["aum_sma_platform_removed"] = df["aum_sma_platform_removed"].where(df["aum_advisory"].notna())
    df.loc[caught, "aum_advisory"] = 0.0
    return df


def add_analysis_flags(df: pd.DataFrame) -> pd.DataFrame:
    """Labels used to keep rankings honest. They never change a number."""
    pension_share = np.where(df["aum_advisory"] > 0, df["aum_pension"] / df["aum_advisory"], np.nan)
    df["pct_advisory_pension"] = pension_share
    flag = pd.Series(None, index=df.index, dtype="object")
    # Latest Form ADV filed before January 1 of the prior year: the figures are out of date
    # (for example Bernard L. Madoff Investment Securities, last filed Jan 2008, still listed).
    prior_year_start = pd.to_datetime((df["snapshot_month"].dt.year - 1).astype(str) + "-01-01")
    flag[df["latest_adv_filing_date"] < prior_year_start] = "stale_filing"
    flag[df["offers_financial_planning"] & (pension_share > RETIREMENT_FOCUS_SHARE)] = "retirement_plan_focus"
    flag[df["digital_or_platform"]] = "digital_or_platform"
    flag[df["data_quality_flag"].notna()] = "implausible_aum"
    df["analysis_flag"] = flag
    return df


def add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    """Ratios are blank when the denominator is 0 or missing (no divide-by-zero)."""
    def ratio(num, den):
        return np.where(df[den] > 0, df[num] / df[den], np.nan)
    df["advisory_share"] = ratio("aum_advisory", "aum_total_reported")
    df["aum_advisory_per_client"] = ratio("aum_advisory", "clients_advisory")
    df["aum_advisory_per_advisor"] = ratio("aum_advisory", "advisors")
    df["aum_total_per_client"] = ratio("aum_total_reported", "clients_total")
    df["aum_total_per_advisor"] = ratio("aum_total_reported", "advisors")
    return df


# Firm-years whose AUM parts don't add up to the SEC total: old registrations that never filed
# the Item 5.D breakdown by client type (last filings 2008-2019; all labeled stale_filing).
# 22 firm-years from these 6 firms. Their data is left as filed.
KNOWN_UNRECONCILED_CRDS = {
    2625: "Bernard L. Madoff Investment Securities",
    105730: "Potomac Asset Management",
    139405: "Platinum Management (NY)",
    140176: "Asset Management Advisory Group",
    156807: "Forstrong Global Asset Management",
    287738: "YCAP Asset Management",
}
EXPECTED_YEARS = list(range(2021, 2027))
REQUIRED_COLUMNS = ["sec_number", "firm_name", "website_best", "city", "state", "aum_advisory", "clients_advisory",
                    "aum_advisory_per_client", "employees", "advisors", "aum_advisory_per_advisor",
                    "latest_adv_filing_date", "year", "crd"]
AUM_PARTS = ["aum_advisory", "aum_funds_managed", "aum_institutional", "aum_other_types_excluded",
             "aum_wrap_removed", "aum_sma_platform_removed"]


def validate(firm_year: pd.DataFrame) -> None:
    """Stop the build with a clear message if the clean table breaks a basic check."""
    problems = []
    missing = [c for c in REQUIRED_COLUMNS if c not in firm_year.columns]
    if missing:
        problems.append(f"missing columns: {missing}")
    years = sorted(firm_year["year"].unique())
    if years != EXPECTED_YEARS:
        problems.append(f"December snapshots found for {years}, expected {EXPECTED_YEARS}")
    dupes = firm_year.duplicated(["crd", "year"]).sum()
    if dupes or firm_year["crd"].isna().any():
        problems.append(f"{dupes} duplicate firm-years or missing CRDs")
    # AUM parts must add back to the SEC total (within 1%), except the known old registrations.
    rows = firm_year[firm_year["aum_advisory"].notna()]
    gap = (rows[AUM_PARTS].sum(axis=1) - rows["aum_total_reported"]).abs()
    off = rows[(gap > 0.01 * rows["aum_total_reported"].clip(lower=1)) & ~rows["crd"].isin(KNOWN_UNRECONCILED_CRDS)]
    if len(off):
        problems.append(f"{len(off)} firm-years where AUM parts don't add up, e.g. {off['firm_name'].head(3).tolist()}")
    if problems:
        raise ValueError("Clean table failed validation:\n- " + "\n- ".join(problems))
    print("validation passed: columns, years, one row per firm-year, AUM reconciliation "
          f"({rows['crd'].isin(KNOWN_UNRECONCILED_CRDS).sum()} known exceptions)")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    frames = []
    for path in sorted(RAW_DIR.iterdir()):
        if path.suffix.lower() not in (".zip", ".xlsx"):
            continue
        cached = CACHE_DIR / f"{path.name[:7]}_v{PARSE_VERSION}.parquet"
        if cached.exists() and cached.stat().st_mtime > path.stat().st_mtime:
            df = pd.read_parquet(cached)
        else:
            df = parse_month(path)
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            df.to_parquet(cached, index=False)
        print(f"{path.name[:7]}  rows={len(df):>6}  aum_total=${df['aum_total_reported'].sum()/1e12:,.1f}T  aum_advisory=${df['aum_advisory'].sum()/1e12:,.1f}T", flush=True)
        frames.append(df)

    monthly = pd.concat(frames, ignore_index=True)
    monthly = add_analysis_flags(add_ratios(apply_platform_rule(flag_implausible(monthly))))
    monthly["website_best"] = monthly["crd"].map(pick_websites(monthly))
    monthly["pct_aum_individual_hnw"] = np.where(
        monthly["aum_total_reported"] > 0,
        (monthly["aum_individual"].fillna(0) + monthly["aum_hnw"].fillna(0)) / monthly["aum_total_reported"], np.nan)
    monthly["pct_clients_individual_hnw"] = np.where(
        monthly["clients_total"] > 0,
        (monthly["clients_individual"].fillna(0) + monthly["clients_hnw"].fillna(0)) / monthly["clients_total"], np.nan)
    monthly.to_parquet(OUT_DIR / "ria_monthly.parquet", index=False)

    # Firm-year table: the December snapshot of each year. Each snapshot holds every
    # registered firm's most recent Form ADV, so Dec-to-Dec compares like with like
    # for 1-, 3- and 5-year growth.
    dec = monthly[monthly["snapshot_month"].dt.month == 12].copy()
    dec["year"] = dec["snapshot_month"].dt.year
    dec["filing_year"] = dec["latest_adv_filing_date"].dt.year
    cols = [
        # identity
        "year", "crd", "sec_number", "firm_name", "website_best", "city", "state", "country",
        # advisory view (used in the analysis)
        "aum_advisory", "clients_advisory", "aum_advisory_per_client", "employees", "advisors",
        "aum_advisory_per_advisor", "offers_financial_planning", "analysis_flag",
        # how advisory AUM was derived:
        # total = advisory + funds managed + institutional + other types excluded + wrap removed
        #         + digital/platform removed
        "aum_total_reported", "aum_funds_managed", "aum_institutional", "aum_other_types_excluded",
        "aum_wrap_removed", "aum_sma_platform_removed", "digital_or_platform",
        "individual_hnw_clients_per_advisor", "aum_wrap_pm_other", "aum_pension",
        # total view, as reported to the SEC (reference)
        "clients_total",
        # individual / HNW detail
        "clients_individual", "clients_hnw", "aum_individual", "aum_hnw",
        # filing
        "latest_adv_filing_date",
    ]
    firm_year = dec[cols].sort_values(["year", "aum_advisory"], ascending=[True, False])
    validate(firm_year)
    firm_year.to_parquet(OUT_DIR / "ria_firm_year.parquet", index=False)
    # Same table as CSV, so it can be opened in Excel, Numbers or Google Sheets.
    firm_year.to_csv(OUT_DIR / "ria_firm_year.csv", index=False)
    print(f"\nmonthly rows: {len(monthly):,}   firm-year rows: {len(firm_year):,}")


if __name__ == "__main__":
    main()
