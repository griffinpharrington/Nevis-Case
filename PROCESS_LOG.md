# Process Log

My decision log for the Nevis case and the methodology reference for the README: each section covers the problem, options, decision, evidence and accepted trade-off.

## Roles

I led the project and made the judgment calls recorded here. I defined what AUM should mean for Nevis, set rules that apply across the whole project, spot-checked the data and tested the full project myself. I also brought in a second AI model (Codex) to review the work and decided which of its findings to act on. Claude (Anthropic) did the build under my direction: it downloaded and profiled the SEC files, wrote the parser and notebook, researched firms and ran audits.

---

## D1. Scope and source data

**Scope and source.** SEC-registered advisers only (exempt reporting advisers aren't RIAs), from the SEC's 59 monthly files for Dec 2021 to Dec 2026. The analysis uses each December file, which holds every firm's latest filing.

**Integrity issues found in profiling:**
- Three file formats, and columns that grew from 262 to 448 in mid-2023, mapped to one layout. A duplicated and a misnamed monthly file don't affect the December data.
- Item 5.C(1) counts only clients who don't receive a Form CRS, so it leaves out retail clients and reads 0 for 75% of firms in Dec 2026. Clients are summed from Item 5.D's counts by client type instead. A ticked "fewer than 5" box counts as 1, so client totals are a minimum.

**Websites.** The SEC field often shows a social or unrelated page. Codex's review found wrong picks among large firms (Strategic Advisers → reddit.com, Edward Jones → edwardjonesbenefits.com), so I approved a stricter rule: reject malformed, social and job sites; require a match to the firm's name or initials (gsam), else leave it blank; prefer the firm's own name over pages that merely contain it, then recent use. Coverage falls from 14,024 to 12,271 firms in 2026. The five sample firms were checked by hand.

**Reproducibility.** `pipeline/download.py` reproduces the download, which the SEC blocks from cloud servers; I tested it from a home connection.

**Raw-to-clean check.** A separate script, written without `parse.py`, re-read the December raw files. Firm counts and SEC-reported AUM match the clean table exactly for all six years. For 10 firms picked at random from Dec 2026, the firm details, AUM, client, staffing and filing fields all match the raw filing.

---

## D2. What "AUM" should mean

**Problem I identified.** The SEC's reported AUM (Item 5.F(2)(c)) counts every dollar a firm manages, so fund companies dominated the data. Vanguard Group reports $11.1T, nearly all its own funds. The case doesn't specify regulatory AUM, and Nevis sells to advisors, so I defined **advisory AUM** and kept the SEC figure for reference.

**Method.** Item 5.D splits AUM across 14 client types, and the parts add up to the total. It records the client, not the investment, so fund categories cover only funds the firm itself manages.

**Options tested at my request:**
- **Individuals and high net worth only.** This was my first proposal. It cuts 10% to 45% from real advisory firms, such as Creative Planning's retirement plans and Edelman's workplace accounts.
- **Remove funds only.** This leaves PIMCO with $1.0T of institutional money.
- **Remove funds and institutional clients (chosen).** True advisory firms keep about 97.5% of their AUM.

**My principle:** overcount rather than undercount advisory money, but never count large fund books. At firms whose money comes mostly from individuals, the removed client types are about 2.5% of AUM; at PIMCO they're 90%.

---

## D3. Financial planning and wrap programs

**Problem I identified.** PIMCO still showed $359B of advisory AUM, which didn't match a firm built on mutual funds and institutional mandates. Its filing answers No to planning, yet reports $54B from individuals. I read that as portfolio-manager-run separate accounts, and the wrap data confirmed most of it.

**Decisions:**
- **Firms that offer planning (Item 5.G(1) = Yes):** count every client type except funds and institutional.
- **Firms that don't:** count individuals and high net worth only, minus money managed as portfolio manager in other firms' wrap programs (Item 5.I(2)(b)).
- **Planning is not an all-or-nothing gate.** In 2026, 9,280 firms answer No; 2,987 of them have individual or high net worth money, and 1,914 get most of their AUM from it. Merrill Lynch is one: it answers No but holds $1.5T of individual money. Zeroing out firms without planning would remove all of them. Merrill still loses $235B of pension, corporate and other client money ($59B of it pension); I accepted that.
- **The wrap subtraction applies only to firms without planning.** At advisor networks, wrap money is their own advisors' books; subtracting it would cut Cetera from $257B to about $78B. The cost: asset managers that tick the planning box keep wrap money belonging to other firms' advisors (GW&K, Zacks). Across 377 planning firms, that's $0.52T, or 1.8% of advisory AUM.

**Result.** PIMCO falls from $3.7T to $24.6B. Creative Planning keeps $291B of $296B.

---

## D4. Digital and platform firms

**Problem I identified.** Quantinno, a $125.8B direct-indexing manager, ranked near the top for capacity. I recognized the firm for having a big tax-loss harvesting SMA business, a business that I understand to be outside Nevis's use case. The data alone missed it: all high net worth money, no planning, no wrap money. I asked how many such firms were in the top-5 tables: 18 of 140 rows.

**Decision.** I wanted one rule for every firm rather than exceptions. Advisory AUM is $0 when individual and high net worth clients per advisor exceed **2,000**, or **500** at a firm without planning. The rule catches 151 firms with $2.0T, including Betterment, Wealthfront, Parametric and Merrill's Managed Account Advisors, which removed the need for my only firm-specific exception.

**Evidence.** At my request, Claude researched the roughly 45 unclear firms the rule catches. It found 18 small practices with real advisors, $13.6B in total, between 513 and 1,061 clients per advisor. They're listed here so they can be revisited if the rule is refined: Tectonic Advisors, JDL Advisers, TSA Management (Halliday), McGowan Group, Atlas Capital, Portfolio Strategies NY, Gearhart & Associates, Zanetti Financial, Financial Directions, Main Street Retirement Planning, Copley IM, Kennon Financial, WealthMD, Preston Investments, Patrick Financial, Clarion Advisors, Spirit West and Retire Ready.

**Rejected:**
- **A cutoff of about 1,100:** brings back Quantinno, Parametric and Vise.
- **Only the 2,000 test:** same problem.
- **An AUM-per-client test:** real practices overlap separate-account managers.
- **Exempting the 18 by name:** that would mean firm-specific exceptions, which I'd ruled out.

**Accepted trade-off.** The 18 are excluded, and some managers with fewer clients per advisor (Aperio) still pass. The cutoffs are judgment calls, checked against the firms they catch, not derived statistically.

---

## D5. Data errors and edge cases

- **Implausible filings.** Vista Financial Advisors, a firm with 2 employees, reported $11.5T in 2023. A cutoff of $100B of AUM per employee catches only that filing. The next-highest is $74B (Jobs Peak Advisors, one monthly file); in December data, Virtus at $52B. The SEC charged Vista and its CEO with false Form ADV filings in Sept 2023 and cancelled its registration, so I had its 2022 filing ($10B from one client) blanked too. Vista isn't in any 2024-2026 file, so no result changed.
- **Suspect jumps.** Vanderbilt Advisory Services went from $2.1B to $291B while its advisors went from 144 to 146. Other sources still show it near $2B, so this is almost certainly a typo. A firm-year is a suspect jump when, in consecutive years and from a starting AUM of at least $100M, both total AUM and AUM per client rise more than 10x. It was first held out of growth, capacity and under-staffing but still counted in the segment table. I had it held out of the segments too, so a suspect year is excluded everywhere. The over-$50B segment drops from 65 to 64 firms and from 65% to 64% of advisory AUM; no ranking changed.
- **Same-basis growth.** Sterling Capital switched its planning answer, and pension money it already managed suddenly counted, showing 13,000% growth. Start-year AUM uses the firm's current planning answer. A firm caught by the platform rule in the start year stays at $0, matching the clean table; Codex flagged this case (Ellevest), and it affected none of the top-5 rankings.
- **Stale filings.** 46 firms in 2026 last filed before 2025, including Madoff's registration (2008).
- **AUM that doesn't add up.** 22 firm-years from 6 old registrations have no client-type breakdown. They're left as filed.
- **Validation.** At Codex's suggestion, I approved checks for unique firm-years, the six December files, the required columns, and AUM that adds up (those 22 rows excepted). They run on every rebuild and whenever the notebook loads the table.

---

## D6. Analytical cutoffs

- **$100M minimum at the start of a growth window.** Close to the SEC's registration threshold. Without it, tiny bases top every list: $5M to $50M is +900%.
- **Capacity: 10+ advisors for firms of $1B and up.** I had Claude compare minimums from 5 to 100. At 10, firms of one or two people with a few huge clients stop filling the lists. There's no minimum under $1B, because a solo advisor with $900M is genuinely stretched.
- **Under-staffed: $100M of AUM and 5+ advisors at both the start and end (10 for $1B and up).** Small bases distort percentages: 2 to 3 advisors reads as +50%.
- **Retirement-plan label.** Applied when pension money is over 50% of a planning firm's advisory AUM (156 firms in 2026). It changes no number. The 50% line is a judgment call.

---

## D7. Presentation

- **Notebook.** It follows the case's headings; methodology lives in the README and this log.
- **SEC reference columns.** SEC-reported AUM is shown beside the segments (17,264 firms, with $0 firms under $1B; the 13 firms with a 2026 suspect jump are left out) and beside each growth ranking.
- **Clean table.** 32 columns. I kept `aum_pension` after challenging a suggestion to drop it; it's the evidence for the retirement-plan label.

## Results (Dec 2026)

- **Segments:** 8,700 under $1B, 1,571 at $1B-$10B, 174 at $10B-$50B, 64 over $50B.
- **Advisory AUM:** $29.0T, against $178T reported to the SEC.
- **AUM outgrew advisors** at 80%, 90% and 86% of eligible firms over 1, 3 and 5 years.
