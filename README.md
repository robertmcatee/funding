# Funding tracker — robertmcatee.net/funding

One clean page: is the government funded, when does funding run out, and
where do the 12 regular appropriations bills stand. No ads, no commentary.

**Design**
- `index.html` — the whole app. Live countdown (computed on the visitor's
  device), status line, 3 counts, one table of the 12 bills. Re-reads
  `data.json` every 15 minutes.
- `data.json` — generated, never hand-edited.
- `update.py` — fetches the **primary source**: the U.S. Government
  Publishing Office (govinfo) Bill Status XML, the official record behind
  Congress.gov, for H.R. 6500 (the current CR, P.L. 119-103) and the 12
  FY2027 House appropriations bills. No API key, no news sites, no proxy.
- `.github/workflows/update.yml` — runs `update.py` hourly and commits
  `data.json` if anything changed. GitHub Pages then serves the new data.

**Deploy (GitHub Pages, clean URL)**
Put these files in the repo that serves robertmcatee.net, in a `funding/`
folder. The page is then live at `https://robertmcatee.net/funding/`.
Move `update.yml` to that repo's `.github/workflows/` if the tracker lives
in a subfolder (adjust the `cd`/paths accordingly, or keep this repo whole
and point a `/funding` redirect at it).

**When a new stopgap passes**
Add its bill number to `WATCH_CRS` in `update.py` (one entry, with its
funded-through date read from the law text) — the deadline, countdown, and
counts then follow automatically. If a regular bill is enacted inside an
omnibus/minibus instead of on its own, note it in that bill's entry; the
stage counts here track the 12 standalone House measures, as Congress.gov does.

Verified 2026-12-07: updater run live against govinfo produced
0 enacted / 3 House / 0 Senate, matching Congress.gov as read that day.
