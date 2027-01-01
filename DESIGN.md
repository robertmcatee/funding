# Is the Government Funded? — Design Specification

Live: https://robertmcatee.net/funding/ · Source: `index.html` (single file, read 2027-01-01; live HTML byte-identical to repo `main`).

## Register

Civic / USWDS. A single-purpose federal appropriations tracker: status line, countdown, three summary cards, a judiciary callout, the 12-bill table, recent changes, and a methods footer. Content is data-driven (`data.json`, refreshed hourly by `update.py`); this file governs only the presentation.

## What the code actually implements — USWDS tokens, not the USWDS library

- **No USWDS framework is loaded.** There is no `uswds` stylesheet or script, and no `usa-*` component classes anywhere in the file. What the page carries is a hand-written token layer whose comment reads: `/* U.S. Web Design System (USWDS) tokens: primary #005ea2, ink #1b1b1b, base greys */`, plus the USWDS text face. Calling this page "USWDS" means token-compatible, hand-rolled CSS — record it that way.
- **Type.** Public Sans (Google Fonts, 400/700/800 + italic 400) with `-apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif` fallback; body `16px/1.55`. No other face on the page (the ribbon excepted — see Kit status).
- **Tokens (`:root`, verbatim values).** `--bg:#f0f0f0; --card:#ffffff; --head:#1b1b1b; --ink:#1b1b1b; --muted:#71767a; --line:#dfe1e2; --ok:#008817; --warn:#e5a000; --bad:#b50909; --accent:#005ea2; --passed:#005ea2; --jud-bg:#e7f6f8; --jud-line:#00bde3; --banner:#162e51`. These are USWDS colour-system values (base lightest/light, ink, base, primary, success, warning, error vivid family, primary-darker banner). Links and "Passed" stage take `--accent`/`--passed` `#005ea2`; Enacted takes `--ok`.
- **No Solarized remnants.** Searched in this pass: no `solar` string, no Solarized hexes (`#002b36`, `#073642`, `#586e75`, etc.) anywhere in the file. The earlier Solarized register survives on this page only in Pacemaker's comment claiming to match it (see Pacemaker's DESIGN.md) — not in Funding's code.

## Load-bearing layout rules (from the code)

- Measure: `main` and `.head-in` both `max-width:880px`, centred; main padding `32px 20px 56px`.
- Banner header: full-width band in `--banner` `#162e51`, white `h1` at `clamp(28px,5vw,44px)`, sub in `#aeb0b5`.
- Countdown: `clamp(26px,8.2vw,84px)`, weight 800, tabular numerals, `white-space:nowrap`; status line `clamp(20px,3.4vw,28px)` weight 700, coloured by state (`.funded` `--ok`, `.gap` `--bad`, `.near` `--warn`).
- Summary grid: 3 columns, 12px gap; cards white, `1px solid --line`, radius 4px, big number 34px/800.
- Judiciary callout: `--jud-bg` ground, `border-left:8px solid --jud-line`.
- Bill table: white, bordered, radius 4px; header cells 12px uppercase, letter-spacing .06em, `--muted`.
- Breakpoint 640px: grid becomes 2 columns with the first card spanning; the table restyles into stacked cards (`thead` hidden, each `tr` a bordered card).

## Estate kit status

- Compliant as coded. The page links `https://robertmcatee.net/assets/estate/estate.css` and `estate.js` (defer) — confirmed in repo code and in the live HTML — and carries `<div data-estate-ribbon data-font="georgia"></div>` as the first element in `<body>`: the USWDS pages take the kit ribbon in Georgia, per STANDARDS-QC, because this page never loads Tobacco Serif.
- No local copy of any shared block: no local `@font-face` at all, no local ribbon markup/CSS, no local `.mc`, no footer-map block. There is no `data-estate-footer` placeholder — the grouped footer does not stand on this page, per STANDARDS-QC; the page's own `<footer>` is its methods/source note, not the estate footer.

## Dark mode

None. No `prefers-color-scheme` query and no dark token set in the code; the single light token layer above renders at all hours. (The `transition:background .2s,color .2s` on `body` animates nothing theme-related in the current code.)

Design changes are made in this file first, then in code.
