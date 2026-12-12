# Funding tracker — robertmcatee.net/funding

One clean page: is the government funded, when does funding run out, and
where do the 12 regular appropriations bills stand. No ads, no commentary.
Built to stay accurate unattended across future stopgaps, shutdowns, fiscal
years, and Congresses.

**How it stays accurate**
- `update.py` derives the fiscal year and the Congress(es) overlapping it
  from the Eastern date. Nothing about the current CR, bill numbers, fiscal
  year, or Congress is hard-coded as the mechanism.
- Discovery scans the Government Publishing Office's bulk Bill Status
  archives (govinfo, no API key) for the 12 regular appropriations bills and
  for continuing / consolidated / omnibus vehicles by their *current* title —
  so Senate-originated stopgaps and stopgaps riding unrelated vehicles are
  found. Every ~5 hours, and every run within 14 days of a deadline or past it.
- Dates are read from the measures' own text: the section 106(3) date,
  amendments striking and replacing it, laddered 106(4) exceptions mapped
  bill by bill through the base CR's section 101 list, and full-year
  divisions from division headings.
- Only enacted law changes funding: a public law in Bill Status, or a White
  House signing notice (Bill Status can lag a signing by a day — it did on
  2026-12-12). Passed, presented, and vetoed measures are shown as what
  they are and fund nothing.
- States: funded, full-year, lapse with day count, partial lapse bill by
  bill, Eastern midnight boundaries. If a date cannot be parsed, sources
  conflict, discovery fails near a deadline, or a measure sits presented but
  unsigned after expiry, the page says **status unconfirmed** and shows
  last-known data with its timestamp. A deadline is never silently rolled
  forward, and stale data is flagged after three hours.
- `test_update.py` (run as a gate in Actions) covers the 2013 lapse, the
  2018–19 partial lapse, the real FY2024 laddered CR, a last-minute
  presented-then-signed CR, vetoes, full-year divisions, FY/Congress
  boundaries, and simulated future discovery.

**Honest limits**
A stopgap whose current title never says continuing/consolidated/omnibus, a
CR drafted unlike any known section 106 form, a titles-only minibus without
division headings, a renamed or thirteenth category, or a changed fiscal
calendar can defeat automation. The degradation is deliberate: unconfirmed
with the problem named, last-known-good carried, no guessed date. Both
primary sources lag reality by hours, so near midnight the honest output
may briefly be "unconfirmed."

**Files**
- `index.html` — the whole app. Solarized light/dark, live countdown,
  Judiciary callout, recent actions, stale/unconfirmed banner.
- `data.json` — generated, never hand-edited. Persists last-known-good
  measures, parsed texts, and signing notices.
- `.github/workflows/update.yml` — hourly tests + updater, commits data.json.

Verified 2026-12-12: discovery alone found the 12 FY2027 bills and
H.R. 1520 / 6500 / 9770; H.R. 1520 signed that day, stopgap through
2027-03-19, Legislative Branch and Military Construction/VA full-year.
