# Nevis Case Study: SEC-registered RIA market analysis

Parses five years of SEC Form ADV data for Registered Investment Advisers (Dec 2021 to Dec 2026) into a clean firm-level table, then answers Nevis's business questions: market segments by AUM, fastest-growing firms, capacity-strained firms and under-staffed firms.

**Start with [`notebook.ipynb`](notebook.ipynb).** It follows the case's structure (Step 1: parse, Step 2: segments and business questions), with the code and a short summary for each answer, and runs from the committed data in seconds. [`PROCESS_LOG.md`](PROCESS_LOG.md) records every step and decision in the order they were made.

## What's in the repo

```
notebook.ipynb                 Step 1 (parse) and Step 2 (segments, business questions), code + summaries
data/clean/ria_firm_year.*     the clean table (Parquet and CSV): one row per firm per year
pipeline/download.py           downloads the 59 monthly SEC files
pipeline/profile_raw.py        reports each raw file's format, columns and row count
pipeline/parse.py              builds the clean table from the raw files
PROCESS_LOG.md                 step-by-step record of the work and every judgment call
```

## How to run

**Just reading?** Open [`notebook.ipynb`](notebook.ipynb) on GitHub. It shows every table and summary already run, with nothing to install.

**Running it yourself** (about 5 minutes, needs Python 3.10 or newer; check with `python3 --version`):

1. **Get the files.** Either click **Code → Download ZIP** on the GitHub page and unzip it, or clone it:
   ```bash
   git clone https://github.com/griffinpharrington/Nevis-Case.git
   ```
2. **Open a terminal in the project folder** (the unzipped folder is named `Nevis-Case-main`):
   ```bash
   cd Nevis-Case          # or: cd Nevis-Case-main
   ```
3. **Create an environment and install what the notebook needs** (one time):
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Open and run the notebook:**
   ```bash
   jupyter notebook notebook.ipynb
   ```
   Your browser opens. Choose **Run → Run All Cells**. It finishes in a few seconds.

   *In VS Code instead:* open the project folder, open `notebook.ipynb`, click **Select Kernel** (top right), pick the `.venv` from step 3, then **Run All**.

**Rebuilding from the raw SEC data (optional).** By default the notebook loads the clean table committed in `data/clean/`. To rebuild it from the SEC's files instead, set `REBUILD_FROM_RAW = True` in the notebook's first code cell. Before starting Jupyter, set the ID the SEC asks automated downloads to send:
```bash
export SEC_USER_AGENT="Your Name your.email@example.com"
```
This downloads 59 files (about 740 MB) into `data/raw/` and takes a few minutes.

## Data

Source: SEC, [Information About Registered Investment Advisers and Exempt Reporting Advisers](https://www.sec.gov/data-research/sec-markets-data/information-about-registered-investment-advisers-exempt-reporting-advisers). One "Registered Investment Advisers" file per month, Dec 2021 to Dec 2026 (59 files: the SEC published no data for Oct and Nov 2025). Exempt reporting advisers are excluded because they aren't RIAs.

The clean table keeps the December snapshot of each year: 95,618 rows covering 21,412 firms. It has the 12 fields the case asks for plus the fields used to build them:

| Case field | Column | Source |
|---|---|---|
| SEC# | `sec_number` | `SEC#` |
| Firm name | `firm_name` | Primary Business Name |
| Website | `website_best` | Best non-social website across all 59 months |
| City, State | `city`, `state` | Main office |
| AUM (USD) | `aum_advisory` | See "AUM definition" below. The SEC figure is `aum_total_reported`. |
| Number of clients | `clients_advisory` | Item 5.D client counts for the same client types as the AUM |
| Average AUM per client | `aum_advisory_per_client` | `aum_advisory / clients_advisory` |
| Number of employees | `employees` | Item 5.A |
| Number of advisors | `advisors` | Item 5.B(1) |
| AUM per advisor | `aum_advisory_per_advisor` | `aum_advisory / advisors` |
| Filing date / year | `latest_adv_filing_date`, `year` | `year` is the December snapshot used for trends |

Additional fields, and why they're included: `offers_financial_planning` (Item 5.G(1), used in the AUM definition), the AUM breakdown (`aum_funds_managed`, `aum_institutional`, `aum_other_types_excluded`, `aum_wrap_removed`, `aum_pension`), individual and HNW detail, `analysis_flag` (labels that keep rankings honest), and `crd`, the SEC's permanent firm ID used to match firms across years.

## AUM definition

The case asks for AUM without saying which figure. The SEC's reported AUM counts everything a firm manages, so fund companies dominate it (Vanguard Group reports $11.1T, almost all its own funds). Since Nevis is built for advisors, **AUM here means advisory AUM**, built from Form ADV's breakdown of AUM by client type:

| | Counted |
|---|---|
| Every firm | Never: funds the firm runs (mutual funds, ETFs, BDCs, private funds) or institutional clients (banks, governments, insurers, sovereign wealth funds) |
| Offers financial planning (5.G(1) = Yes) | Individuals, HNW, pension plans, charities, corporations, other advisers, other |
| Doesn't (5.G(1) = No) | Individuals and HNW only, minus money managed inside another firm's wrap program (5.I(2)(b)) |

Example: PIMCO reports $3.7T and has $24.6B of advisory AUM. Creative Planning reports $296B and has $291B. For every row, the parts add back to the SEC figure: `aum_total_reported = aum_advisory + aum_funds_managed + aum_institutional + aum_other_types_excluded + aum_wrap_removed`. `PROCESS_LOG.md` Steps 4 and 5 explain the trade-offs and the options that were tested and rejected.

## Analysis rules

| Rule | Value | Why |
|---|---|---|
| Segment basis | Advisory AUM, latest year (Dec 2026) | As the case asks |
| Ranking depth | Top 5 per segment | Keeps each answer readable |
| Growth measure | Annualized (CAGR) over 1, 3 and 5 years, Dec to Dec | Makes the three windows comparable |
| Minimum start AUM for growth | $100M | A $5M firm growing to $50M shouldn't top the list |
| Growth basis | Start-year AUM recalculated under the firm's current planning answer | A firm switching its 5.G(1) answer would otherwise show a fake jump |
| Minimum advisors (capacity, staffing) | 10 for firms of $1B+; none under $1B (capacity) or 5 (staffing) | Tested from 5 to 100. Removes one- and two-person firms with a few huge clients. |
| Suspect jump | Total AUM >10x in one year **and** AUM per client >10x | Points to a filing error or a reporting change. Held out of that window and listed for review. |
| Not ranked | Managed Account Advisors (duplicates Merrill Lynch), Vista Financial Advisors 2023 ($11.5T filing error) | |
| Labels in the table | `analysis_flag`: retirement-plan focus (pension >50% of AUM), stale filing (last filed over a year ago) | Context for reading the rankings; they don't change any number |

## Limitations

- SEC-registered advisers only (generally $100M+). About 15,000 smaller state-registered RIAs aren't in these files.
- Advisory AUM is an approximation: Form ADV doesn't say who services an account. Some platform and wrap money is likely counted at more than one firm.
- Growth includes market returns and acquisitions, which Form ADV can't separate exactly. Large one-year jumps are flagged.
- Each SEC registration is treated as a firm. Affiliates aren't rolled up, since Form ADV has no parent-company field.
- The case's business questions are numbered 1, 2 and 5. We asked about questions 3 and 4 and received no reply before submitting.

## How AI was used

Built with Claude (Anthropic) working directly in this repo: downloading and profiling the SEC files, writing the parser and analysis code, testing each proposed rule against real firms, and drafting the commentary. Each rule was kept only after it was checked against specific filings, and several were rejected along the way. `PROCESS_LOG.md` shows every step, including the dead ends.
