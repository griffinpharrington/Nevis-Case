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
| Total AUM | $113T (Dec 2021) to $178T (Dec 2026), in line with SEC industry totals. (Corrected in Step 4: an earlier version of this log said $128T for 2021, which was the Apr 2022 figure.) |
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

---

## Step 4. Redefine AUM to remove fund and institutional money (Dec 17, 2026)

### The problem
The SEC's AUM figure (Form ADV 5.F(2)(c), "regulatory AUM") counts every dollar a firm manages, whoever the client is. Fund companies dominated the data as a result. Vanguard Group Inc reported $11.1 trillion, and almost all of it is Vanguard running its own mutual funds and ETFs. No advisor works on that money, and Nevis's product doesn't touch it. Left in, those dollars would fill the top AUM segments with fund managers and distort AUM per advisor.

The case says only "Assets Under Management (AUM), in USD." It doesn't say regulatory AUM. Since the case sizes RIAs as customers for an AI platform built for wealth management, **AUM in this project means the money advisors work with**, and the SEC total is kept for reference.

### How the data allows it
Form ADV item 5.D breaks each firm's AUM down by **who the client is**, across 14 client types. For every firm, these amounts add up to total AUM (checked: 100% of firms within 1%). That means fund and institutional money can be subtracted out exactly.

Item 5.D is about the client, not the investment. If an advisor puts a client's money into someone else's ETF or hedge fund, that money is still reported under the client (individual, HNW, pension plan and so on), so it stays in. The fund categories only count money where **the fund itself is the firm's client**, meaning the firm is the fund's manager.

### The new definition
**`aum_advisory` = total reported AUM − funds the firm manages − institutional clients**

| Removed | Form ADV 5.D | Why |
|---|---|---|
| Mutual funds and ETFs (investment companies) | (d) | Firm is the fund manager. A portfolio manager runs it, not an advisor. |
| Business development companies | (e) | Same |
| Pooled vehicles (hedge, PE, other private funds) | (f) | Same |
| Banks | (c) | Institutional client |
| Government entities | (i) | Institutional client |
| Insurance companies | (k) | Institutional client |
| Sovereign wealth funds | (l) | Institutional client |

**Kept:** individuals (a), high net worth individuals (b), pension and retirement plans (g), charities (h), other advisers (j), corporations (m), other (n).

### The trade-off
Form ADV doesn't record whether an advisor services an account, so every definition is an approximation. Three options were tested:

| Option | Result |
|---|---|
| A. Individual + HNW only | Removes all fund money, but cuts 10% to 45% out of real advisory firms. Creative Planning loses its retirement plan business (32.5% of AUM). Edelman loses its workplace managed-account business, reported as "other advisers" (44.7%). Beacon Pointe loses its foundations (6%). |
| B. Remove funds only (d, e, f) | Keeps advisory firms whole, but leaves big institutional books in. PIMCO still shows $1.0T, BlackRock Financial Management $1.0T, MetLife Investment Management $508B, mostly insurers, banks and sovereign funds. |
| **C. Remove funds and institutional (chosen)** | Advisory firms keep about 97.5% of their AUM. Institutional managers mostly drop out of the top segments. |

**Why C:** the guiding rule was to *overcount rather than undercount advisory money, but never count large ETF and mutual fund books as advisory money*. Across firms that get most of their AUM from individuals and HNW clients, the seven removed client types are only about 2.5% of AUM (mutual funds 1.0%, pooled funds 0.9%, government 0.4%, banks 0.1%, insurance 0.1%, sovereign 0.0%). For institutional managers they're most of the business (PIMCO 90%, MetLife about 90%). So the cost to advisory firms is small, and the rankings aren't distorted.

**What's still overcounted (known and accepted):** pension money stays in for everyone. Form ADV can't tell a small company's 401(k), which an advisor serves, from a $10B state pension managed institutionally. PIMCO's $193B of pension money is most likely the second kind, but it stays in.

### Worked example: PIMCO vs Creative Planning (Dec 2026)

| | PIMCO | Creative Planning |
|---|---|---|
| **Total reported AUM** | **$3,667B** | **$296B** |
| − Mutual funds / ETFs it manages | −$1,237B | $0 |
| − BDCs it manages | $0 | $0 |
| − Pooled funds it manages | −$1,421B | −$1B |
| *After removing funds* | *$1,010B* | *$295B* |
| − Banks | −$66B | $0 |
| − Government entities | −$95B | −$3B |
| − Insurance companies | −$336B | $0 |
| − Sovereign wealth funds | −$153B | $0 |
| **Advisory AUM** | **$359B** | **$291B** |
| **Share of total kept** | **10%** | **99%** |

What remains for PIMCO: pension plans $193B, corporations $55B, individuals $51B, other $30B, charities $28B, HNW $3B. For Creative Planning: HNW $164B, pension and retirement plans $96B, individuals $20B, corporations $7B, charities $4B.

PIMCO is still in the data with a real advisory figure. Its mutual funds, private funds and institutional mandates no longer count as advisory money. Creative Planning is almost unchanged. Vanguard Group Inc drops from $11.1T to $0. Vanguard Advisers, Vanguard's advice business, keeps $329B of its $345B.

### New and renamed fields
| Field | Meaning |
|---|---|
| `aum_advisory` | **AUM used in the analysis** (definition above) |
| `aum_funds_managed` | 5.D (d) + (e) + (f) |
| `aum_institutional` | 5.D (c) + (i) + (k) + (l) |
| `advisory_share` | `aum_advisory ÷ aum_total_reported` |
| `clients_advisory` | Clients in the kept client types, so per-client figures compare like with like |
| `aum_advisory_per_client` | `aum_advisory ÷ clients_advisory` |
| `aum_advisory_per_advisor` | `aum_advisory ÷ advisors` |
| `data_quality_flag` | `implausible_aum` for filings that can't be right (see below) |
| `aum` → **`aum_total_reported`** | Renamed only. Same SEC figure. |
| `clients` → **`clients_total`** | Renamed only |
| `avg_aum_per_client` → **`aum_total_per_client`** | Renamed only |
| `aum_per_advisor` → **`aum_total_per_advisor`** | Renamed only |

There's deliberately no column called just `aum`, so nobody picks up the wrong version. The math closes for every row: `aum_total_reported = aum_advisory + aum_funds_managed + aum_institutional` (checked: 95,617 of 95,617 rows, excluding the one flagged filing).

Every row is kept. Firms with $0 advisory AUM (4,292 in 2026, for example Vanguard's fund entities) stay in the table with their reported totals, and the analysis leaves them out of rankings.

### Data error found while building this: Vista Financial Advisors
Total advisory AUM fell from $42.0T (2023) to $34.7T (2024). The cause was one filing. **Vista Financial Advisors, LLC**, a firm with 2 employees and 1 advisor, reported **$11.5 trillion** of AUM from May 2023 to Mar 2024. That's more than Morgan Stanley, Merrill and Edward Jones combined. The year before, it reported $10B with 1 client, and it left the data in 2024.

**Rule added:** any filing with more than **$100B of AUM per employee** is flagged `implausible_aum`, and its advisory AUM is blanked (the reported total is left as filed). Only Vista's 2023 filing trips it. The next-highest firm in five years is $20B per employee. With the fix, advisory AUM moves smoothly: $29.3T, $34.1T, $30.5T, $34.7T, $39.2T, $46.2T (2021 to 2026). The 2023 dip matches the 2022 market decline, reported in 2023 filings.

**Noted for the notebook:** some legitimate firms have very high AUM per person:
- platforms that run accounts for other advisors (Managed Account Advisors, Franklin Templeton Private Portfolio Group)
- one- or two-person pension consultants

They'll top an "AUM per advisor" ranking unless a minimum firm size is applied. Some platform AUM is also counted again at the advisory firms that use those platforms, so AUM shouldn't be summed across firms as a market total without saying so.

### Market segments by advisory AUM (number of firms, December of each year)
| Year | Firms with advisory AUM | < $1B | $1B to $10B | $10B to $50B | > $50B |
|---|---|---|---|---|---|
| 2021 | 10,516 | 8,384 | 1,757 | 281 | 94 |
| 2026 | 12,307 | 9,614 | 2,201 | 362 | 130 |

Compared with Step 3's segments on total reported AUM (2026: 11,890 / 4,015 / 938 / 434), the two largest segments shrink by more than half once fund and institutional money is removed.

---

## Step 5. Final AUM rules: financial planning split and wrap programs (Dec 18 to 19, 2026)

### Why Step 4 wasn't enough
After Step 4, PIMCO still showed $359B of advisory AUM: pension plans ($193B), corporations ($55B), charities ($28B), other ($30B) and individuals/HNW ($54B). At PIMCO those are institutional mandates, not advisor relationships. Form ADV can't tell a small company's 401(k) from a large institutional pension by client type alone, so a second signal was needed.

### The signals used
- **Item 5.G(1), "financial planning services" (Y/N).** It splits the firms we tested cleanly. Creative Planning, Edelman, Beacon Pointe, Morgan Stanley and Captrust say Yes. PIMCO, PGIM, BlackRock Financial Management, Rhumbline, Sanders Capital and Aflac Asset Management say No. It covers all 5 years.
- **Item 5.I(2)(b), AUM managed "as portfolio manager for a wrap fee program"** sponsored by another firm. This is the "PM runs the SMA, the advisor sits at another firm" case (PIMCO $29B, Parametric $214B, Envestnet PMC $446B, Aperio $34B). Advisory firms report their wrap money as sponsor instead (Items 5.I(2)(a) and (c)), so Merrill, Morgan Stanley and Edward Jones report $0 here.

Why 5.G(1) alone isn't used as an all-or-nothing gate: Merrill Lynch answers No to financial planning but holds $1.5T of individual client money. Zeroing out every non-planning firm would wrongly remove it, along with about 1,900 other firms that get most of their AUM from individuals.

Why the wrap rule applies only to non-planning firms: applied to everyone, it cut real advisory networks (Cetera lost 69%, Osaic 25%), which act as portfolio manager for their own affiliated broker-dealers' programs.

### Final rules
| | Counted as advisory AUM |
|---|---|
| Every firm | Never: funds the firm runs (5.D d, e, f) or institutional clients (5.D c, i, k, l). Unchanged from Step 4. |
| 5G(1) = Yes (offers financial planning) | Individuals, HNW, pension plans, charities, other advisers, corporations, other. Same as Step 4. |
| 5G(1) = No | Individuals and HNW only, minus 5.I(2)(b) wrap money managed for other firms' programs (never below zero). |

Clients are counted the same way (planning firms: all kept types; others: individual and HNW clients), so AUM per client compares like with like. For non-planning firms with wrap money removed, the client count isn't reduced, since Form ADV doesn't give wrap clients separately. Their AUM per client is slightly low as a result.

**The math still closes:** `aum_total_reported = aum_advisory + aum_funds_managed + aum_institutional + aum_other_types_excluded + aum_wrap_removed` for every row except 22. All 22 are old registrations that never filed a client-type breakdown (see "Stale filings" below). Their advisory AUM is $0.

### Results for the firms we tested (Dec 2026, $B)
| Firm | Plans? | Total reported | Step 4 | Final |
|---|---|---|---|---|
| PIMCO | No | 3,667 | 359 | **24.6** |
| BlackRock Financial Mgmt | No | 1,595 | 308 | 5.4 |
| Parametric | No | 685 | 631 | 169.9 |
| Merrill Lynch | No | 1,782 | 1,776 | 1,541.0 |
| Morgan Stanley | Yes | 1,962 | 1,941 | 1,941.2 |
| Captrust | Yes | 1,237 | 1,199 | 1,198.6 |
| Creative Planning | Yes | 296 | 291 | 291.3 |
| Edelman | Yes | 326 | 326 | 326.3 |
| Cetera | Yes | 257 | 257 | 256.7 |
| Vanguard Group Inc | No | 11,093 | 0 | 0 |

Merrill loses its $234B of pension and corporate money because it answers No to planning. That's the one known cost of the rule, and it's much smaller than the alternatives.

PIMCO's walk from $3,666.9B to $24.6B is in the Sheet "PIMCO advisory AUM walk" (shared alongside this repo).

### Labels added (they never change a number)
`analysis_flag` marks rows that need care in rankings:
- **`duplicate_platform`:** Managed Account Advisors, Merrill Lynch's own account platform ($899B). It reports wrap money as sponsor and portfolio manager, so the wrap rule doesn't catch it, and its AUM largely duplicates Merrill's. Left out of rankings. **This is the only firm handled by hand.**
- **`retirement_plan_focus`:** planning firms where pension plans are more than half of counted AUM (157 firms in 2026, $2.0T). Advisors there serve employers rather than households, so AUM per advisor reads high. Captrust: $1.35B per advisor counting pension money, $143M without it.
- **`stale_filing`:** the latest Form ADV was filed before January 1 of the prior year. 46 firms in 2026, for example Bernard L. Madoff Investment Securities, last filed in Jan 2008 and still listed as registered with $17.1B. Only 28 of them have advisory AUM ($4.3B in total), too little to affect any result.
- **`implausible_aum`:** the Vista Financial Advisors 2023 filing (Step 4).

### Question sent to the case team, and the default taken
On Dec 18 an email went to the case team asking for a steer: be strict about which dollars count (and risk undercounting), or be general (and accept overcounting, which skews AUM per advisor)? It used Captrust as the example, plus two smaller checks:
- Were business questions 3 and 4, which are missing from the prompt's numbering, meant to be there?
- Is treating each SEC registration as its own firm, rather than rolling up to parent companies, acceptable?

No reply came before the work had to continue, so the rules above were kept as drafted, as the email said they would be. Each SEC registration is treated as its own firm.

### Segments by final advisory AUM (number of firms, December of each year)
| Year | Firms with advisory AUM | < $1B | $1B to $10B | $10B to $50B | > $50B | Total advisory AUM |
|---|---|---|---|---|---|---|
| 2021 | 8,910 | 7,589 | 1,149 | 132 | 40 | $17.1T |
| 2022 | 9,326 | 7,822 | 1,309 | 144 | 51 | $21.1T |
| 2023 | 9,396 | 8,038 | 1,189 | 122 | 47 | $19.3T |
| 2024 | 9,746 | 8,234 | 1,326 | 131 | 55 | $22.6T |
| 2025 | 10,101 | 8,446 | 1,435 | 157 | 63 | $26.3T |
| 2026 | 10,638 | 8,770 | 1,610 | 185 | 73 | $31.0T |

---

## Step 6. Analysis rules and the notebook (Dec 19, 2026)

**Files (replaced in Step 7):** `analysis/helpers.py`, `analysis/build_notebook.py`, `notebook.ipynb`, `outputs/`.

### Rules, and the problems that produced them
| Rule | Problem it solves |
|---|---|
| Growth is annualized (CAGR) over 1, 3 and 5 years, December to December | Makes the three windows comparable |
| Minimum $100M of advisory AUM at the start of a window | Small-base firms would top every list |
| **Start-year AUM recalculated under the firm's current 5.G(1) answer** | Sterling Capital switched from No to Yes in 2026, so $36B of pension money it already managed suddenly counted. Its total barely moved ($66B to $69B). Without this fix it showed 13,000% growth. |
| **Suspect jump:** total AUM up >10x in a year *and* AUM per client up >10x. Held out of that window's rankings and listed for review. | **Vanderbilt Advisory Services** went from $2.1B to $291B in Dec 2026 with the same 146 advisors, and AUM per client went from $325K to $36M. A real acquisition brings clients with the assets. 7 firms with advisory AUM are on the review list, including Gallagher Fiduciary Advisors ($10B to $181B in 2025), which may be a real restructuring, so it's labeled for review rather than called an error. |
| Jumps of more than 5x without the per-client signal stay in, with a note ("likely acquisition or restructuring") | OpenArc ($0.4B to $10B) and Canterbury Consulting ($2B to $40B) are step changes, not organic growth |
| "Client mix reclassified" note when advisory AUM grows >5x but total AUM <2x | Skyview moved clients between Form ADV client types (advisory $0.1B to $2.4B, total $6.9B to $8.3B) |
| Capacity: 10-advisor minimum for $1B+ firms, none under $1B | Tested from 5 to 100 advisors (Step 6 testing in chat): at 10 the skew settles for $1B-$50B without dropping most firms. A one-advisor firm with $900M is genuinely stretched. |
| Under-staffed: at least 5 advisors (10 for $1B+) at **both** the start and end of the window | A move from 2 to 3 advisors reads as +50%. Integrity Financial went from 18 advisors to 0, a fake -100%. |
| Model notes (labels, not exclusions): retirement-plan focus; digital, robo or workplace model (>2,000 clients per advisor); stale filing | Wealthfront (~22,000 clients per advisor), Betterment (~30,000) and Captrust (retirement plans) top the capacity list for business-model reasons, not strain |

### Stale filings
46 firms in Dec 2026 last filed before 2025, including **Bernard L. Madoff Investment Securities** (last filed Jan 2008, still listed as registered with $17.1B). Only 28 have advisory AUM ($4.3B in total). They're labeled `stale_filing` and left in.

### Headline results (Dec 2026)
| | |
|---|---|
| Firms with advisory AUM (rankable) | 10,637 |
| Segments (firms) | < $1B: 8,770 · $1B-$10B: 1,610 · $10B-$50B: 185 · > $50B: 73 (72 ranked; Managed Account Advisors excluded) |
| Concentration | 82% of firms are under $1B and hold 8% of advisory AUM; firms over $50B hold 65%, and 60% of advisors |
| Market growth 2021 to 2026 | Advisory AUM $16.6T to $30.1T (12.6% a year); advisors 336,549 to 414,261 (4.2% a year) |
| AUM outgrowing advisors | 78% to 91% of firms in every segment and window |
| Median AUM per advisor | $70M (< $1B), $147M ($1B-$10B), $191M ($10B-$50B), $150M (> $50B) |

### Checks
- Every number quoted in the notebook's commentary was checked against the executed outputs before commit.
- The notebook runs top to bottom from the committed clean table (`jupyter nbconvert --execute`).
- Charts use the validated default palette (blue `#257de0`, orange `#f47230`), one axis each, direct labels.

---

## Step 7. Notebook rebuilt to follow the case structure (Dec 19, 2026)

**Why:** Griffin's review: the first notebook buried long summaries in code and didn't answer the questions clearly. The case asks for "both code and brief written commentary," so the notebook was rebuilt from scratch around the case's own headings. The data pipeline and AUM rules (Steps 1 to 5) are unchanged.

**Structure (mirrors the case):**
- Intro: what the notebook does, how to run it (`REBUILD_FROM_RAW` switch: off loads the committed table, on downloads and parses the raw SEC files)
- **Step 1:** 1.1 Parse the last 5 years · 1.2 Clean data table (the 12 required fields, AUM definition, additional fields and why) · 1.3 Data handling
- **Step 2:** Market Segments · Q1 Fastest growing (1, 3, 5 years) · Q2 Capacity-strained · Q5 Under-staffed. Each is short code, a top-5-per-segment table, and a 2 to 3 sentence summary.
- Summary for Nevis · Assumptions and limitations · How AI was used

**Changes from Step 6:**
- The analysis logic now lives in the notebook as small, named functions (`cagr`, `start_aum_same_basis`, `compare`, `top`, `suspect_jumps`, `fastest_growing`, `under_staffed`), so the calculation sits next to its answer. `analysis/helpers.py`, `analysis/build_notebook.py` and `outputs/` were removed.
- Tables show top 5 per segment with only the columns that answer the question. The notes column was dropped; acquisitions and business-model effects are covered in one sentence of each summary.
- Charts were dropped. The case asks for code and commentary, and the tables answer each question directly.

**Judgment calls confirmed by Griffin before the rebuild:**
1. AUM = the drafted rules (Steps 4 and 5)
2. Growth = average yearly rate (CAGR), December to December
3. At least $100M of advisory AUM at the start to rank growth
4. Capacity: at least 10 advisors for $1B+ firms, no minimum under $1B
5. Under-staffed: at least 5 advisors at start and end (10 for $1B+), ranked by AUM growth minus advisor growth
6. Not ranked: Managed Account Advisors, the Vista filing error, and suspect one-year jumps (listed in 1.3)
7. No notes column in the tables

**Note on a figure that changed:** median AUM per advisor for the $1B-$10B segment is $105M in the new notebook (Step 6 showed $147M). The new figure is the median among firms that meet the 10-advisor minimum used for that ranking, so it compares like with like. Aureus and Welch & Forbes are therefore about 8x the median, not 5x.
