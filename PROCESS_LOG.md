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

**Reproducing this step:** `pipeline/download.py` (to be added) will download the same files on any normal internet connection. The SEC requires automated tools to send a User-Agent header naming who is downloading (a name and email), so the script asks for one.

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
