# Nevis Case Study: SEC-registered RIA market analysis

Parses five years of SEC Form ADV data into a firm-level RIA table and answers Nevis's questions by AUM segment.

**Start with [`notebook.ipynb`](notebook.ipynb).** [`PROCESS_LOG.md`](PROCESS_LOG.md) records each judgment call and the evidence behind it.

## Repo

```
notebook.ipynb               Step 1 (parse) and Step 2 (segments, business questions)
data/clean/ria_firm_year.*   clean table, CSV and Parquet: one row per firm per year
pipeline/download.py         downloads the 59 monthly SEC files
pipeline/profile_raw.py      profiles the raw files
pipeline/parse.py            builds and validates the clean table
PROCESS_LOG.md               decision log and methodology reference
```

## How to run

Needs Python 3.10 or newer. Run these in one terminal window:

```bash
git clone https://github.com/griffinpharrington/Nevis-Case.git
cd Nevis-Case
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
jupyter notebook notebook.ipynb
```

In Jupyter, choose Run → Run All Cells. It loads the committed clean table in seconds.

- Downloaded the ZIP? Unzip it and use `cd Nevis-Case-main`.
- On Windows, the activate line is `.venv\Scripts\activate`.

**Optional: rebuild from the raw SEC files.** Not needed to review the analysis; the committed table is its output. It downloads about 740 MB and then parses for several minutes.

1. Run the setup block above, but stop before the last line (`jupyter notebook`). If Jupyter is open, close it with Ctrl+C.
2. In that same terminal, give the SEC the name and email it requires (Windows PowerShell: `$env:SEC_USER_AGENT="..."`):
   ```bash
   export SEC_USER_AGENT="Your Name your.email@example.com"
   ```
3. Start Jupyter:
   ```bash
   jupyter notebook notebook.ipynb
   ```
4. In the first code cell, change `REBUILD_FROM_RAW = False` to `True`, then choose Run → Run All Cells.

Files already in `data/raw/` aren't downloaded again, and the rebuild overwrites `data/clean/` with the same table.

## Data

**Source:** the SEC's [monthly "Registered Investment Advisers" files](https://www.sec.gov/data-research/sec-markets-data/information-about-registered-investment-advisers-exempt-reporting-advisers), Dec 2021 to Dec 2026. That's 59 files; the SEC published none for Oct or Nov 2025. Exempt reporting advisers are excluded.

**Table:** the December snapshot of each year, 95,618 rows covering 21,412 firms ([why December](PROCESS_LOG.md#d1-scope-and-source-data)).

| Case field | Column | Source |
|---|---|---|
| SEC# | `sec_number` | `SEC#` |
| Firm name | `firm_name` | Primary Business Name |
| Website | `website_best` | Firm's own domain across all 59 months; blank unless it matches the firm's name ([D1](PROCESS_LOG.md#d1-scope-and-source-data)) |
| City, State | `city`, `state` | Main office |
| AUM (USD) | `aum_advisory` | Advisory AUM, below; the SEC figure is `aum_total_reported` |
| Clients | `clients_advisory` | Item 5.D counts for the same client types as the AUM |
| AUM per client | `aum_advisory_per_client` | |
| Employees | `employees` | Item 5.A |
| Advisors | `advisors` | Item 5.B(1) |
| AUM per advisor | `aum_advisory_per_advisor` | |
| Filing date / year | `latest_adv_filing_date`, `year` | `year` = December snapshot |

**Additional columns:** `crd` (the SEC's permanent firm ID), `offers_financial_planning` (Item 5.G(1)), the platform-rule inputs, the AUM breakdown below, individual and high net worth detail, and `analysis_flag`.

## AUM definition

**Advisory AUM** is the AUM likely to sit with advisors, built from Item 5.D (AUM by client type). Rationale: [D2](PROCESS_LOG.md#d2-what-aum-should-mean), [D3](PROCESS_LOG.md#d3-financial-planning-and-wrap-programs) and [D4](PROCESS_LOG.md#d4-digital-and-platform-firms).

| Applies to | Counted |
|---|---|
| Every firm | Never funds the firm runs (5.D d, e, f) or institutional clients (5.D c, i, k, l) |
| Offers financial planning (5.G(1) = Yes) | All other client types, wrap money included |
| Doesn't (5.G(1) = No) | Individuals and high net worth only, minus money managed in other firms' wrap programs (5.I(2)(b)) |
| Digital and platform firms | $0 when individual and high net worth clients per advisor exceed 2,000, or 500 without planning |

The parts add back to the SEC total: `aum_total_reported = aum_advisory + aum_funds_managed + aum_institutional + aum_other_types_excluded + aum_wrap_removed + aum_sma_platform_removed`.

Exceptions: 22 firm-years from 6 old registrations with no client-type breakdown, left as filed ([D5](PROCESS_LOG.md#d5-data-errors-and-edge-cases)).

## Analysis rules and thresholds

| Rule | Value | Rationale |
|---|---|---|
| Segments | Advisory AUM, Dec 2026: under $1B, $1B-$10B, $10B-$50B, over $50B | As the case asks; SEC AUM shown for reference ([D7](PROCESS_LOG.md#d7-presentation)) |
| Growth | Annualized, Dec to Dec, over 1, 3 and 5 years | [D6](PROCESS_LOG.md#d6-analytical-cutoffs) |
| Growth eligibility | At least $100M advisory AUM at the start | [D6](PROCESS_LOG.md#d6-analytical-cutoffs) |
| Growth basis | Start-year AUM under the firm's current planning answer; $0 if the platform rule applied that year | [D5](PROCESS_LOG.md#d5-data-errors-and-edge-cases) |
| Capacity | At least 10 advisors for $1B+ firms, none under $1B | [D6](PROCESS_LOG.md#d6-analytical-cutoffs) |
| Under-staffed | AUM growth minus advisor growth. Firms need $100M and 5 advisors (10 for $1B+) at both the start and the end | [D6](PROCESS_LOG.md#d6-analytical-cutoffs) |
| Suspect jump | Total AUM and AUM per client both up over 10x in one year, from $100M+. That firm-year is held out of segments and rankings | [D5](PROCESS_LOG.md#d5-data-errors-and-edge-cases) |
| Implausible filing | More than $100B AUM per employee, or a firm the SEC charged with false filings (Vista); advisory AUM is blanked | [D5](PROCESS_LOG.md#d5-data-errors-and-edge-cases) |
| Labels | `analysis_flag`: retirement-plan focus (pension over 50% of advisory AUM), stale filing. Labels change no number | [D5](PROCESS_LOG.md#d5-data-errors-and-edge-cases), [D6](PROCESS_LOG.md#d6-analytical-cutoffs) |
| Ranking depth | Top 5 per segment | |

**Validation.** `parse.validate()` runs on every rebuild and notebook load. It stops on missing columns or December snapshots, duplicate firm-years, or AUM parts that don't add up (22 known rows excepted).

## Limitations

- **Advisory AUM is an estimate:** Form ADV doesn't say who services an account. The platform rule excludes 18 small practices with real advisors ($13.6B), and a few managers (Aperio, AQR) still pass. Some wrap and platform money may be double counted.
- **Growth:** includes market returns and acquisitions.
- **Firms:** affiliated registrations aren't rolled up.

## How AI was used

Claude (Anthropic) handled implementation, research, testing and auditing under my direction; a second AI model reviewed the work. [Roles](PROCESS_LOG.md#roles) separates my decisions from AI-assisted work.
