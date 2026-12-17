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

## Step 2. Profile the raw files

_In progress._
