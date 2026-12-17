# Nevis Case Study: Process Log

A running record of every step taken on this project, in order. Each entry says what was done, how, and why.

---

## Step 0. Project setup (Dec 17, 2026)

- Created the GitHub repo `griffinpharrington/Nevis-Case` (private) and connected it to the Claude session.
- Read the case prompt (`Nevis - Data Analysis Hometask`). Key points that shaped the plan:
  - Deliverable is a Jupyter notebook plus the repo, emailed within 3 days. Not a hosted app.
  - Scope is SEC-registered RIAs only, last 5 years.
  - Graded on AI use, data handling, analytical rigor, business insight and code quality/reproducibility.

### Decisions
| Decision | Reason |
|---|---|
| Registered advisers only; exempt reporting advisers excluded | Exempt reporting advisers are not RIAs, and the prompt only asks about RIAs. |
| No hosted database (Supabase dropped) | Reviewers need to rerun the notebook. A hosted database would need credentials and adds nothing for a notebook deliverable. |
| Store data as Parquet, query with DuckDB/pandas | Parquet is compact and fast to read. DuckDB lets the analysis be written in plain SQL. No setup for reviewers. |
| Raw SEC files are not committed to git | 739 MB total, and GitHub rejects files over 100 MB. They can be re-downloaded from the SEC. The final clean table will be committed so the notebook runs immediately. |

---

## Step 1. Download the raw SEC data (Dec 17, 2026)

**Source:** SEC, "Information About Registered Investment Advisers and Exempt Reporting Advisers"
https://www.sec.gov/data-research/sec-markets-data/information-about-registered-investment-advisers-exempt-reporting-advisers

**What the SEC publishes:** one "Registered Investment Advisers" file per month. Each is a full snapshot of every SEC-registered adviser's current Form ADV data that month. The format varies (ZIP in some months, XLSX in others) and file naming is inconsistent.

**Range downloaded:** Dec 2021 to Dec 2026, Registered files only.
- 61 months in range.
- Oct 2025 and Nov 2025 have no data (the SEC posted a small "no data" PDF for each). Skipped.
- **59 files downloaded, 739 MB total.**

**How it was downloaded:**
1. A direct download from Claude's cloud workspace was refused by the SEC ("Request Rate Threshold Exceeded"). The SEC blocks automated requests from shared cloud servers.
2. A direct download from the sandboxed shell on Griffin's Mac was also refused (same network restriction).
3. The files were downloaded through Griffin's Chrome using the Claude in Chrome extension:
   - Opened the SEC page in a new Chrome tab.
   - Ran a short JavaScript snippet inside that page that read every link labeled "Registered Investment Advisers, <Month> <Year>", kept Dec 2021 to Dec 2026, and saved each file. Each file was renamed with a `YYYY-MM_` prefix so they sort by month. There was a 1.5 to 2 second pause between files.
   - Chrome's "allow this site to download multiple files" prompt had to be approved by Griffin. 8 files (Dec 2021 to Jul 2022) were blocked before approval and were re-run afterwards.
4. Files were moved into `~/Downloads/Nevis-Case/raw/` and checked: 59 files present, none empty or truncated.

**Reproducing this step:** `pipeline/download.py` reads the same SEC page, finds every "Registered Investment Advisers, <Month> <Year>" link from Dec 2021 to Dec 2026 and saves each file to `data/raw/` with the same `YYYY-MM_` naming. The SEC requires automated tools to identify themselves, so the script needs `SEC_USER_AGENT` set to a name and email before it runs. It pauses 1 second between files.

---

## Step 2. Profile the raw files (Dec 17, 2026)

**Script:** `pipeline/profile_raw.py`. For each file it records the format, row count, column count and full header list. Output: `data/profile/profile.jsonl`.

**Where it ran:** on Griffin's Mac (sandboxed shell with access to the Downloads folder only), so the 739 MB of raw files never had to be uploaded. It ran in batches of about 140 seconds because each shell call is time-limited.

### What's inside the files
| Months | Format inside | Columns | Rows per month |
|---|---|---|---|
| Dec 2021 to Oct 2022 | CSV inside ZIP | 262 | 14,811 to 15,419 |
| Nov 2022 to Apr 2023 | XLSX inside ZIP | 262 | 15,300 to 15,444 |
| May 2023 | XLSX inside ZIP | 465 | 15,345 |
| Jun 2023 to Sep 2025 | XLSX (not zipped) | 448 (447 in Aug 2025) | 15,392 to 16,359 |
| Dec 2025 to Dec 2026 | CSV inside ZIP | 448 | 16,475 to 17,277 |

Each row is one SEC-registered adviser. The count grows from about 14,800 firms (Dec 2021) to about 17,300 (Dec 2026).

### Findings
1. **Three formats** (CSV in ZIP, XLSX in ZIP, plain XLSX). The parser has to handle all three.
2. **The columns expanded in mid-2023, from 262 to 448.** The SEC added fields (additional CRD numbers, CIK, acquired firms, Item 5.K separately managed account detail and others). Every column in the older 262-column layout still exists in the newer one with the same name, so the older files are a clean subset.
3. **Small header differences to map:**
   - May 2023 uses `Current Status` / `Status Effective Date` where other months use `SEC Current Status` / `SEC Status Effective Date`. It also has 19 extra Chief Compliance Officer and Item 2 columns that no other month has.
   - Aug 2025 has no `SEC Current Status` column at all.
4. **Every field the case requires is present in all 59 months:**

| Case field | Source column (Form ADV item) |
|---|---|
| SEC# | `SEC#` |
| Firm name | `Primary Business Name` (with `Legal Name` as backup) |
| Website | `Website Address` |
| City / State | `Main Office City` / `Main Office State` |
| AUM (USD) | `5F(2)(c)`: total regulatory assets under management |
| Number of clients | `5C(1)` and `5C(1)-If more than 100, how many` |
| Number of employees | `5A`: total employees |
| Number of advisors | `5B(1)`: employees who perform investment advisory functions |
| Filing date | `Latest ADV Filing Date` |
| Firm ID across months | `Organization CRD#` (a stable ID; SEC# is also stable) |

5. **Things to check in the parse step:**
   - The Oct 2026 ZIP contains a file named `ia09012026.csv` (a September name), but its row count (17,210) differs from September's (17,149), so it looks like October data with a wrong file name. To confirm by comparing contents.
   - Aug 2025 and Sep 2025 have the identical row count (16,359). Possibly the same file posted twice. To confirm.
   - How `5C(1)` stores client counts (exact number or a range bucket).

---

## Step 3. Parse into clean tables (Dec 17, 2026)

**Script:** `pipeline/parse.py`. Run with `python pipeline/parse.py`. First run takes about 3 minutes (Excel files are slow to read). Later runs take a few seconds because each parsed month is cached in `data/interim/`.

**Where it ran:** Claude's cloud workspace. The 59 raw files were copied there from `~/Downloads/Nevis-Case/raw/` so the parser could be tested and fixed quickly.

### Outputs
| File | Rows | What it is |
|---|---|---|
| `data/clean/ria_firm_year.parquet` | 95,618 | **The analysis table.** One row per firm per year, 2021 to 2026, taken from each December snapshot. 21,412 distinct firms. Committed to the repo. |
| `data/clean/ria_firm_year.csv` | 95,618 | Same table as CSV, for opening in Excel, Numbers or Google Sheets. Committed. |
| `data/clean/ria_monthly.parquet` | 935,273 | Every firm in every monthly snapshot. Used for checks. Not committed (rebuild with the script). |

### How each required field is built
| Field | Column in table | How |
|---|---|---|
| SEC# | `sec_number` | Straight from `SEC#`. All values are in `801-XXXXX` form. |
| Firm name | `firm_name` | `Primary Business Name`. |
| Website | `website_best` | See "Website" below. The raw monthly value is kept in `website`. |
| City, State | `city`, `state` | Main office. `country` kept too (about 900 firms a year are outside the US). |
| AUM (USD) | `aum` | Item 5.F(2)(c), total regulatory AUM. Commas and decimals stripped. |
| Number of clients | `clients` | Sum of Item 5.D client counts across all 14 client types. See below. |
| Avg AUM per client | `avg_aum_per_client` | `aum / clients`. Blank when clients is 0 or missing. |
| Number of employees | `employees` | Item 5.A. |
| Number of advisors | `advisors` | Item 5.B(1): employees who perform investment advisory functions. |
| AUM per advisor | `aum_per_advisor` | `aum / advisors`. Blank when advisors is 0. |
| Filing date / year | `latest_adv_filing_date`, `filing_year`, `year` | `year` is the snapshot year used for trends. The filing date is the firm's latest Form ADV as of that snapshot. |

### Decisions and why
1. **One snapshot per year: December.** Each monthly file holds every registered firm's latest Form ADV. Comparing December to December gives clean 1-, 3- and 5-year windows (2025 to 2026, 2023 to 2026, 2021 to 2026), and December exists for all six years. Most firms file their annual update in March, so the December snapshot carries that year's annual filing for nearly every firm.
2. **Clients come from Item 5.D, not Item 5.C(1).** Item 5.C(1) only counts clients who don't receive a Form CRS (it mostly leaves out retail clients) and reads 0 for about 75% of firms. Item 5.D gives the number of clients for each client type, so the total is the sum across types. Spot check: Beacon Pointe, Dec 2024: 8,596 individuals + 6,134 high net worth + smaller groups = 14,949 clients.
3. **"Fewer than 5 clients" boxes.** For a client type, a firm can tick "fewer than 5" instead of giving a number. These count as 1 (the minimum), so `clients` is a slight lower bound for those firms. `clients_includes_estimate` flags them (about 3,400 firms a year).
4. **Website.** The SEC export shows only one of a firm's listed websites each month, and it is often a social media page (Beacon Pointe shows Instagram, LinkedIn, Twitter or Pinterest depending on the month). The parser looks at every month for each firm, drops social media and platform domains, reduces each address to its main domain, and picks the one seen most often, with a large bonus for domains that contain a word from the firm name. This works well for wealth managers (for example `www.creativeplanning.com`, `www.edelmanfinancialengines.com`). **Known limitation:** for the largest fund companies (Vanguard, BlackRock), which list hundreds of URLs, the pick is unreliable. About 3,250 firms a year never list a usable website.
5. **Extra fields added**, because they help answer Nevis's questions:
   - `clients_individual`, `clients_hnw`, `aum_individual`, `aum_hnw` (Item 5.D(a) and (b)) and the shares `pct_aum_individual_hnw`, `pct_clients_individual_hnw`. These separate **wealth managers** (Nevis's customers) from mutual fund and institutional managers. Vanguard has $11T of AUM but 0% from individuals. In 2026, 56% of firms with AUM get most of it from individuals.
   - `aum_discretionary`, `aum_non_discretionary`, `accounts` (Item 5.F).
   - `crd` (Organization CRD#), the SEC's permanent firm ID, used to join firms across years.

### Data quality checks
| Check | Result |
|---|---|
| Duplicate firms within a month | None (by CRD or SEC#) |
| Missing AUM | None |
| Firms with $0 AUM | 650 to 740 a year. Kept, but they fall out of ratio and growth calculations. |
| Firms with 0 advisors | 125 to 177 a year. `aum_per_advisor` is blank for them. |
| Firms with no client data | About 500 a year (most also have $0 AUM). |
| Total AUM | $128T (2021) to $178T (2026), in line with SEC industry totals. |
| **Sep 2025 file** | **Exact copy of Aug 2025.** Every firm's AUM and filing date match, and the latest filing date in both is Jul 31, 2025. Doesn't affect the December-based analysis. Noted for the monthly table. |
| Oct 2026 file (named `ia09012026.csv` inside the ZIP) | **Real October data.** Its latest filing date is Oct 1, 2026, and 1,900 firms differ from September. Only the file name is wrong. |
| Apr 2023 AUM drop ($127.9T to $117.6T) | Real. Annual updates in April reported 2022 year-end values after the 2022 market decline (for example Vanguard $7.8T to $6.6T). |
| Spot checks | Beacon Pointe 2021 to 2026: AUM $12.4B to $54.9B, advisors 141 to 440. Creative Planning: $90B to $296B. |

### Market segments (December of each year, number of firms)
| Year | < $1B | $1B to $10B | $10B to $50B | > $50B |
|---|---|---|---|---|
| 2021 | 10,561 | 3,196 | 747 | 331 |
| 2026 | 11,890 | 4,015 | 938 | 434 |

(Includes $0 AUM firms in the < $1B group. The notebook will state how they're treated.)
