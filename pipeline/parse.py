"""Parse the raw SEC Registered Investment Adviser files into clean tables.

Reads every monthly file in data/raw/ (CSV in ZIP, XLSX in ZIP, or plain XLSX),
keeps the Form ADV fields the analysis needs, cleans types, and writes:

  data/clean/ria_monthly.parquet    one row per firm per monthly snapshot
  data/clean/ria_firm_year.parquet  one row per firm per year (December snapshot)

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
PARSE_VERSION = 2  # bump when parse_month() changes, to rebuild the monthly cache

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
    "5F(2)(c)": "aum",
    "5F(2)(f)": "accounts",
    # Item 5.D(a)/(b): individual and high net worth clients, count and AUM.
    # Used to tell wealth managers (Nevis's target) apart from fund and institutional managers.
    "5D(a)(1)": "clients_individual",
    "5D(b)(1)": "clients_hnw",
    "5D(a)(3)": "aum_individual",
    "5D(b)(3)": "aum_hnw",
}
NUMERIC = ["employees", "advisors", "aum_discretionary", "aum_non_discretionary", "aum", "accounts",
           "clients_individual", "clients_hnw", "aum_individual", "aum_hnw"]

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


def pick_websites(monthly: pd.DataFrame) -> pd.Series:
    """Choose one website per firm (CRD) across all monthly snapshots.

    The SEC export shows only one of a firm's listed websites each month, and it is
    often a social media page. Across all months we collect the non-social domains,
    reduce them to the main domain, and score each: +1 per month seen, +10 if the
    domain contains a word from the firm name. Highest score wins.
    """
    w = monthly.loc[monthly["website"].notna(), ["crd", "firm_name", "website"]].copy()
    w["domain"] = w["website"].map(registrable_domain)
    w = w[~w["domain"].isin(SOCIAL_DOMAINS) & ~w["website"].isin(SOCIAL_DOMAINS)]
    w["n"] = 1
    g = w.groupby(["crd", "domain"]).agg(n=("n", "sum"), firm_name=("firm_name", "last")).reset_index()

    def name_match(row):
        words = [t for t in re.findall(r"[a-z]+", str(row.firm_name).lower()) if len(t) >= 4
                 and t not in {"capital", "management", "advisors", "advisers", "group", "wealth", "partners",
                               "investment", "investments", "financial", "company", "services", "asset"}]
        return any(t in row.domain for t in words)

    g["score"] = g["n"] + 10 * g.apply(name_match, axis=1) - 5 * g["domain"].str.contains("jobs|careers|recruit")
    best = g.sort_values(["crd", "score"], ascending=[True, False]).drop_duplicates("crd")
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
    fewer_only = fewer.values & counts.isna().values
    out["clients"] = counts.sum(axis=1, min_count=1) + fewer_only.sum(axis=1)
    out.loc[counts.isna().all(axis=1) & (fewer_only.sum(axis=1) == 0), "clients"] = np.nan
    out["clients_includes_estimate"] = fewer_only.any(axis=1)

    out["crd"] = to_number(out["crd"]).astype("Int64")
    out["sec_number"] = out["sec_number"].astype("string").str.strip()
    for c in ["firm_name", "legal_name", "city", "state", "country", "sec_status"]:
        out[c] = out[c].astype("string").str.strip()
    out["website"] = out["website_raw"].map(clean_website)
    out["website_is_social"] = out["website"].fillna("").str.contains("|".join(SOCIAL_DOMAINS))
    out["latest_adv_filing_date"] = pd.to_datetime(out["latest_adv_filing_date"], format="mixed", errors="coerce")

    out["snapshot_month"] = pd.Period(path.name[:7], freq="M").to_timestamp()
    out["source_file"] = path.name
    return out.drop(columns=["website_raw"])


def add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    df["avg_aum_per_client"] = np.where(df["clients"] > 0, df["aum"] / df["clients"], np.nan)
    df["aum_per_advisor"] = np.where(df["advisors"] > 0, df["aum"] / df["advisors"], np.nan)
    return df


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
        print(f"{path.name[:7]}  rows={len(df):>6}  aum_total=${df['aum'].sum()/1e12:,.1f}T", flush=True)
        frames.append(df)

    monthly = add_ratios(pd.concat(frames, ignore_index=True))
    monthly["website_best"] = monthly["crd"].map(pick_websites(monthly))
    monthly["pct_aum_individual_hnw"] = np.where(
        monthly["aum"] > 0, (monthly["aum_individual"].fillna(0) + monthly["aum_hnw"].fillna(0)) / monthly["aum"], np.nan)
    monthly["pct_clients_individual_hnw"] = np.where(
        monthly["clients"] > 0,
        (monthly["clients_individual"].fillna(0) + monthly["clients_hnw"].fillna(0)) / monthly["clients"], np.nan)
    monthly.to_parquet(OUT_DIR / "ria_monthly.parquet", index=False)

    # Firm-year table: the December snapshot of each year. Each snapshot holds every
    # registered firm's most recent Form ADV, so Dec-to-Dec compares like with like
    # for 1-, 3- and 5-year growth.
    dec = monthly[monthly["snapshot_month"].dt.month == 12].copy()
    dec["year"] = dec["snapshot_month"].dt.year
    dec["filing_year"] = dec["latest_adv_filing_date"].dt.year
    cols = ["year", "crd", "sec_number", "firm_name", "legal_name", "website_best", "website",
            "city", "state", "country", "aum", "aum_discretionary", "aum_non_discretionary", "clients",
            "clients_includes_estimate", "avg_aum_per_client", "employees", "advisors", "aum_per_advisor",
            "accounts", "clients_individual", "clients_hnw", "aum_individual", "aum_hnw",
            "pct_aum_individual_hnw", "pct_clients_individual_hnw", "latest_adv_filing_date", "filing_year", "sec_status", "source_file"]
    firm_year = dec[cols].sort_values(["year", "aum"], ascending=[True, False])
    firm_year.to_parquet(OUT_DIR / "ria_firm_year.parquet", index=False)
    # Same table as CSV, so it can be opened in Excel, Numbers or Google Sheets.
    firm_year.to_csv(OUT_DIR / "ria_firm_year.csv", index=False)
    print(f"\nmonthly rows: {len(monthly):,}   firm-year rows: {len(firm_year):,}")


if __name__ == "__main__":
    main()
