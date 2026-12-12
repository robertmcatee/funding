#!/usr/bin/env python3
"""Funding tracker updater -- primary sources only, no API keys, no hand-kept
bill list.

Hourly in GitHub Actions it:

  1. DERIVES the fiscal year from the Eastern date and the Congress(es)
     overlapping that fiscal year (a fiscal year can span two Congresses:
     FY2027 runs Oct 2026-Sep 2027, across the 119th and 120th). Nothing
     about the year, the Congress, or the bill numbers is hard-coded as the
     mechanism; a clearly labelled seed exists only as a bootstrap fallback
     for its own fiscal year.
  2. DISCOVERS, from the Government Publishing Office's bulk Bill Status
     archives (House and Senate bills and joint resolutions, every
     overlapping Congress that has begun; zips cached conditionally in
     .cache/):
       * the 12 regular appropriations bills -- Appropriations Committee
         plus a category title ("<Category> Appropriations Act, <FY>" or
         "Making appropriations for ... fiscal year ending September 30,
         <FY>"); House preferred unless another bill is the enacted one;
       * continuing / consolidated / omnibus / minibus vehicles, read by
         their *current* display title, so a stopgap riding an unrelated
         vehicle, a Senate-originated CR, a short extension, and a
         full-year CR are all found with no bill number added by hand.
     Discovery runs every ~5 hours, and every run when a deadline is near
     or past.
  3. SIGNING: Bill Status can lag a signing by a day or more (it did on
     2026-12-12). The White House briefings RSS feed -- also a primary
     source -- is checked for "signed into law" notices. Signing evidence,
     once seen, is persisted in data.json. Only enacted measures (a public
     law in Bill Status, or a White House signing notice) change funding;
     passed, presented, and vetoed measures never do.
  4. TEXT: dates are parsed from each measure's own latest text on govinfo,
     bill by bill. A base CR's section 101 list maps paragraph numbers to
     the 12 categories and its section 106(3) gives the default date, with
     any 106(4) exception ("in the case of ... sections 101(1), 101(4) ...,
     <earlier date>") applied to just those bills. Later CRs that strike
     and replace the 106(3) and/or 106(4) dates are applied to the same
     map, exception keys carrying forward -- the FY2024 ladder
     (H.R. 6363, then H.R. 2872) is the worked example in the tests.
     Full-year divisions of a package are read from its division headings.
     Every date is sanity-bounded to the fiscal year it funds.
  5. STATE, FAIL-SAFE: funded / lapse / partial lapse / full-year /
     unknown, computed per bill at Eastern midnight, with a confidence and
     warnings. An unparsed enacted CR, a discovery failure near or past a
     deadline, conflicting sources, a missing regular bill, or a
     presented-but-unsigned measure after expiry makes the status
     *unconfirmed* rather than a confident wrong headline. Last-known-good
     evidence (measures, parsed texts, signing notices) is persisted in
     data.json and reused when a fetch fails; a deadline is never silently
     rolled forward -- it moves only on enacted text.

What automation cannot guarantee, stated plainly: a stopgap whose current
title never says continuing/consolidated appropriations (and names fewer
than two categories) would be missed until its title changes; a CR drafted
in a form unlike any parsed here (no section 106 date, a renamed section,
funding by reference to another statute's date) reads as unparsed and the
page says "unconfirmed" instead of guessing; a full-year package without
recognizable division headings, a renamed appropriations category, a
13th bill, or a changed fiscal-year calendar would need a code change;
and both primary sources can lag reality by hours, so near midnight the
honest answer may be "unconfirmed" until the record catches up. The
degradation in every case is the same: keep the last-known-good record,
name the problem in warnings, and drop confidence -- never invent a date.
"""
import argparse, html, io, json, re, sys, time, urllib.error, urllib.request, zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
UA = {"User-Agent": "robertmcatee.net/funding (primary-source tracker)"}
BILLSTATUS = "https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}{t}{n}.xml"
BULK_ZIP = "https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}-{t}.zip"
WH_RSS = "https://www.whitehouse.gov/briefings-statements/feed/"
DISCOVERY_EVERY_HOURS = 5
NEAR_DEADLINE_DAYS = 14
ET_ZONE = ZoneInfo("America/New_York")
BILL_TYPES = ("hr", "s", "hjres", "sjres")
APPROPRIATIONS_COMMITTEES = {"hsap00", "ssap00"}

# The 12 categories, in the standard section 101 order (used as a mapping
# only as a warned fallback -- the base CR's own list is parsed first).
# key, name, plain-English agencies, category patterns (matched uppercase)
CATEGORIES = [
    ("agriculture", "Agriculture, Rural Development, FDA",
     "USDA, SNAP & WIC, Food and Drug Administration",
     [r"AGRICULTURE, RURAL DEVELOPMENT"]),
    ("cjs", "Commerce, Justice, Science",
     "Commerce, Justice / FBI, NASA, National Science Foundation",
     [r"COMMERCE, JUSTICE, SCIENCE"]),
    ("defense", "Defense",
     "Department of Defense, including military pay",
     [r"DEPARTMENT OF DEFENSE APPROPRIATIONS", r"\bDEFENSE APPROPRIATIONS ACT",
      r"APPROPRIATIONS FOR THE DEPARTMENT OF DEFENSE\b"]),
    ("energy", "Energy and Water Development",
     "Department of Energy, Army Corps of Engineers",
     [r"ENERGY AND WATER DEVELOPMENT"]),
    ("fsgg", "Financial Services and General Government",
     "The Judiciary — the federal courts — plus Treasury / IRS, Executive Office of the President, SBA",
     [r"FINANCIAL SERVICES AND GENERAL GOVERNMENT"]),
    ("homeland", "Homeland Security",
     "DHS: TSA, CBP, ICE, FEMA, Coast Guard, CISA",
     [r"HOMELAND SECURITY"]),
    ("interior", "Interior, Environment",
     "Interior / National Park Service, EPA, Forest Service",
     [r"INTERIOR, ENVIRONMENT", r"DEPARTMENT OF THE INTERIOR.*ENVIRONMENT"]),
    ("labor", "Labor, Health and Human Services, Education",
     "Labor, HHS / NIH & CDC, Education, Social Security operations",
     [r"LABOR, HEALTH AND HUMAN SERVICES"]),
    ("legislative", "Legislative Branch",
     "Congress, Library of Congress, GAO",
     [r"LEGISLATIVE BRANCH"]),
    ("milcon", "Military Construction, Veterans Affairs",
     "Military construction, Department of Veterans Affairs",
     [r"MILITARY CONSTRUCTION.*VETERANS AFFAIRS"]),
    ("state", "National Security, Department of State",
     "State Department, passports & consular work, foreign assistance",
     [r"NATIONAL SECURITY, DEPARTMENT OF STATE", r"STATE, FOREIGN OPERATIONS",
      r"DEPARTMENT OF STATE, FOREIGN OPERATIONS", r"DEPARTMENT OF STATE AND RELATED"]),
    ("thud", "Transportation, Housing and Urban Development",
     "Transportation / FAA, Housing and Urban Development",
     [r"TRANSPORTATION.*HOUSING AND URBAN DEVELOPMENT"]),
]
KEYS = [c[0] for c in CATEGORIES]
STANDARD_101 = {i + 1: k for i, k in enumerate(KEYS)}

# SEED FALLBACK ONLY -- never the mechanism. Used solely when discovery has
# found nothing for a slot *and* the derived fiscal year is this seed's year
# (e.g. a first run with govinfo down). Discovery supersedes it whenever it
# finds a bill, and a different fiscal year ignores it entirely.
SEED = {"fiscal_year": 2027, "congress": 119,
        "measures": [{"congress": 119, "type": "hr", "number": 6500}],
        "bills": {"agriculture": 8646, "cjs": 8845, "defense": 9495, "energy": 9022,
                  "fsgg": 8495, "homeland": 9310, "interior": 9171, "labor": 9260,
                  "legislative": 9010, "milcon": 8469, "state": 8595, "thud": 9170}}
DISPLAY = {"hr": "H.R.", "s": "S.", "hjres": "H.J.Res.", "sjres": "S.J.Res."}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"])}
DATE_RE = (r"(January|February|March|April|May|June|July|August|September|October|"
           r"November|December)\s+(\d{1,2}),\s+(\d{4})")

# ---------------------------------------------------------------- calendar

def fiscal_year_on(d):
    """Federal fiscal year containing a date (Oct 1 - Sep 30)."""
    return d.year + 1 if d.month >= 10 else d.year

def fy_bounds(fy):
    return date(fy - 1, 10, 1), date(fy, 9, 30)

def congress_on(d):
    """Congress in office on a date; a Congress begins Jan 3 of an odd year."""
    year = d.year if d >= date(d.year, 1, 3) else d.year - 1
    start = year if year % 2 else year - 1
    return (start - 1789) // 2 + 1

def congresses_for_fy(fy):
    start, end = fy_bounds(fy)
    return list(range(congress_on(start), congress_on(end) + 1))

def ordinal(n):
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1:'st',2:'nd',3:'rd'}.get(n % 10, 'th')}"

def deadline_instant_for(d):
    """Eastern midnight at the end of a funded-through date, as UTC ISO."""
    n = d + timedelta(days=1)
    return (datetime(n.year, n.month, n.day, tzinfo=ET_ZONE)
            .astimezone(timezone.utc).isoformat().replace("+00:00", "Z"))

# ---------------------------------------------------------------- fetching

def fetch(url, timeout=60, tries=3, headers=None):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.headers
        except urllib.error.HTTPError as e:
            if e.code in (304, 404):
                raise
            last = e; time.sleep(2 * (i + 1))
        except Exception as e:
            last = e; time.sleep(2 * (i + 1))
    raise last

def fetch_zip_cached(congress, bill_type):
    """Bulk zip with a conditional on-disk cache (.cache/, restored by
    GitHub Actions). govinfo sends Last-Modified (and sometimes ETag);
    a 304 reuses the cached bytes. A failed refresh falls back to the
    cached zip if one exists, and says so by returning stale=True."""
    url = BULK_ZIP.format(c=congress, t=bill_type)
    CACHE.mkdir(exist_ok=True)
    blob = CACHE / f"BILLSTATUS-{congress}-{bill_type}.zip"
    meta_file = CACHE / f"BILLSTATUS-{congress}-{bill_type}.json"
    meta = {}
    if meta_file.exists():
        try: meta = json.loads(meta_file.read_text())
        except Exception: meta = {}
    headers = {}
    if blob.exists():
        if meta.get("etag"): headers["If-None-Match"] = meta["etag"]
        if meta.get("last_modified"): headers["If-Modified-Since"] = meta["last_modified"]
    try:
        raw, h = fetch(url, timeout=180, headers=headers)
    except urllib.error.HTTPError as e:
        if e.code == 304 and blob.exists():
            return blob.read_bytes(), False
        raise
    except Exception:
        if blob.exists():
            return blob.read_bytes(), True
        raise
    blob.write_bytes(raw)
    meta_file.write_text(json.dumps({"etag": h.get("ETag"),
                                     "last_modified": h.get("Last-Modified")}))
    return raw, False

# ---------------------------------------------------------------- bill XML

def parse_bill_xml(raw, congress, bill_type, number):
    b = ET.fromstring(raw).find("bill")
    def txt(p):
        e = b.find(p); return (e.text or "").strip() if e is not None and e.text else ""
    actions = [{"date": e.findtext("actionDate", ""), "text": (e.findtext("text", "") or "").strip()}
               for e in b.findall("./actions/item")]
    versions = []
    for e in b.findall("./textVersions/item"):
        urls = [f.findtext("url", "") for f in e.findall("./formats/item")]
        versions.append({"type": e.findtext("type", ""), "date": e.findtext("date", ""),
                         "url": next((u for u in urls if u), "")})
    chamber = {"hr": "house-bill", "s": "senate-bill",
               "hjres": "house-joint-resolution", "sjres": "senate-joint-resolution"}[bill_type]
    return {"congress": congress, "type": bill_type, "number": number,
            "bill": f"{DISPLAY[bill_type]} {number}",
            "title": txt("title"), "introduced_date": txt("introducedDate"),
            "update_date": txt("updateDate"),
            "committees": [e.findtext("systemCode", "") for e in b.findall("./committees/item")],
            "titles": [{"type": e.findtext("titleType", ""), "title": (e.findtext("title", "") or "").strip()}
                       for e in b.findall("./titles/item")],
            "latest_action": {"date": txt("latestAction/actionDate"), "text": txt("latestAction/text")},
            "laws": [{"type": e.findtext("type", ""), "number": e.findtext("number", "")}
                     for e in b.findall("./laws/item")],
            "actions": actions, "text_versions": versions,
            "congress_url": f"https://www.congress.gov/bill/{ordinal(congress)}-congress/{chamber}/{number}",
            "source_url": BILLSTATUS.format(c=congress, t=bill_type, n=number)}

def fetch_bill(congress, t, n):
    raw, _ = fetch(BILLSTATUS.format(c=congress, t=t, n=n), timeout=30)
    return parse_bill_xml(raw, congress, t, n)

def bill_id(ref):
    return f"{ref['congress']}{ref['type']}{ref['number']}"

# ------------------------------------------------------------ classification

def categories_in(text):
    t = re.sub(r"\s+", " ", text or "").upper()
    return [k for k, _n, _a, pats in CATEGORIES if any(re.search(p, t) for p in pats)]

def is_funding_measure(title, fy):
    """A CR / omnibus / minibus vehicle, by its current title, for this FY.
    Covers continuing (including further, full-year, and short extensions),
    consolidated, omnibus, and packages naming two or more categories."""
    t = re.sub(r"\s+", " ", title or "")
    low = t.lower()
    if str(fy) not in t or "appropriations" not in low:
        return False
    if any(p in low for p in ("continuing appropriations", "consolidated appropriations",
                              "omnibus appropriations")):
        return True
    return len(categories_in(t)) >= 2

def regular_category(bill, fy):
    """The single category this bill is the regular bill for, or None.
    Appropriations Committee, and a display or official-introduced title of
    the form '<Category> Appropriations Act, <FY>' or 'Making appropriations
    for ... fiscal year ending September 30, <FY>'. Portion short titles are
    never read (an omnibus carries all 12), and continuing / consolidated /
    supplemental measures are not regular bills."""
    if not APPROPRIATIONS_COMMITTEES & set(bill.get("committees", [])):
        return None
    if bill.get("type") not in ("hr", "s"):
        return None
    titles = [bill.get("title", "")]
    titles += [t["title"] for t in bill.get("titles", [])
               if t["type"] == "Official Title as Introduced"]
    for title in titles:
        t = re.sub(r"\s+", " ", title or "")
        low = t.lower()
        if any(p in low for p in ("continuing", "consolidated", "omnibus",
                                  "supplemental", "emergency", "rescission")):
            continue
        if not (re.search(rf"Appropriations Act, {fy}\b", t) or
                re.search(rf"fiscal year ending September 30, {fy}\b", t)):
            continue
        cats = categories_in(t)
        if len(cats) == 1:
            return cats[0]
    return None

def select_regular(candidates):
    """One bill per category: an enacted bill beats everything, then the
    House bill, then the one furthest along. candidates: {key: [bill, ...]}"""
    rank = {"Enacted": 0, "Presented to President": 1, "Passed both chambers": 2,
            "Passed Senate": 3, "Passed House": 3, "Reported": 4, "Introduced": 5, "Vetoed": 6}
    out = {}
    for key, bills in candidates.items():
        if bills:
            out[key] = sorted(bills, key=lambda b: (
                0 if b.get("laws") else 1,
                0 if b["type"] == "hr" else 1,
                rank.get(measure_stage(b, None), 9),
                b.get("introduced_date") or "9999"))[0]
    return out

def discover(fy, congresses, today, errors):
    """Scan the bulk archives. Congresses that have not begun yet (the back
    half of a two-Congress fiscal year, early on) are skipped, not errors.
    Returns (measures {id: ref}, regular candidates {key: [bill]}, failures)."""
    measures, regular, failures = {}, {}, []
    fy_b = str(fy).encode()
    for congress in congresses:
        if congress > congress_on(today):
            continue
        for t in BILL_TYPES:
            try:
                raw, stale = fetch_zip_cached(congress, t)
                z = zipfile.ZipFile(io.BytesIO(raw))
            except Exception as e:
                failures.append(f"{ordinal(congress)} {t} archive: {e}")
                errors.append(f"discovery {congress}{t}: {e}")
                continue
            if stale:
                failures.append(f"{ordinal(congress)} {t} archive refresh failed; cached copy used")
            for name in z.namelist():
                m = re.search(rf"{congress}{t}(\d+)\.xml$", name)
                if not m:
                    continue
                blob = z.read(name)
                low = blob.lower()
                if fy_b not in low or b"appropriations" not in low:
                    continue
                if not any(k in low for k in (b"continuing appropriations",
                                              b"consolidated appropriations",
                                              b"omnibus", b"hsap00", b"ssap00")):
                    continue
                try:
                    bill = parse_bill_xml(blob, congress, t, int(m.group(1)))
                except Exception:
                    continue
                if is_funding_measure(bill["title"], fy):
                    measures[bill_id(bill)] = {k: bill[k] for k in ("congress", "type", "number")}
                    continue
                key = regular_category(bill, fy)
                if key:
                    regular.setdefault(key, []).append(bill)
    return measures, regular, failures

# ------------------------------------------------------------------- stages

def measure_stage(bill, signed):
    texts = [a["text"] for a in bill.get("actions", [])]
    if bill.get("laws"):
        return "Enacted"
    vetoed = any("Vetoed by President" in t or t.startswith("Vetoed") for t in texts)
    if vetoed:
        return "Vetoed"          # a vetoed measure funds nothing, notice or not
    if signed:
        return "Enacted"
    if any("Presented to President" in t for t in texts):
        return "Presented to President"
    if any(re.search(r"(Senate|House) agreed to the (House|Senate) amendment", t)
           and "with an amendment" not in t for t in texts):
        return "Passed both chambers"
    house = any("Passed/agreed to in House" in t or t.startswith("Passed House") or
                "On passage Passed" in t for t in texts)
    senate = any("Passed/agreed to in Senate" in t or t.startswith("Passed Senate") for t in texts)
    if house and senate:
        return "Passed both chambers"
    if house:
        return "Passed House"
    if senate:
        return "Passed Senate"
    if any("Reported" in t or "Placed on the Union Calendar" in t
           or "Placed on Senate Legislative Calendar" in t for t in texts):
        return "Reported"
    return "Introduced"

def enacted_date(measure):
    for a in measure.get("actions", []):
        if "Became Public Law" in a["text"] or "Signed by President" in a["text"]:
            return a["date"]
    if measure.get("signed"):
        return measure["signed"].get("date") or ""
    return measure.get("latest_action", {}).get("date", "")

def white_house_signings(errors):
    """{bill display: {date, url, title}} from the White House RSS feed."""
    out = {}
    try:
        raw, _ = fetch(WH_RSS, timeout=30)
        root = ET.fromstring(raw)
    except Exception as e:
        errors.append(f"White House feed: {e}"); return out
    for item in root.iter("item"):
        title = item.findtext("title", "") or ""
        link = item.findtext("link", "") or ""
        body = " ".join(item.findtext(k, "") or "" for k in
                        ("description", "{http://purl.org/rss/1.0/modules/content/}encoded"))
        text = html.unescape(re.sub(r"<[^>]+>", " ", title + " " + body))
        if "signed into law" not in text.lower():
            continue
        d = parse_long_date(text)
        for m in re.finditer(r"\b(H\.R\.|S\.|H\.J\.Res\.|S\.J\.Res\.)\s*(\d+)\b", text):
            out[f"{m.group(1)} {m.group(2)}"] = {
                "date": d.isoformat() if d else "", "url": link, "title": title.strip()}
    return out

# -------------------------------------------------------------- text parsing

def parse_long_date(s):
    m = re.search(DATE_RE, s or "")
    if not m: return None
    try: return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
    except ValueError: return None

def sane_cr_date(d, fy):
    """A CR date must fall inside the fiscal year it funds (Sep 30 included:
    that is a full-year CR)."""
    lo, hi = fy_bounds(fy)
    return d if d and lo <= d <= hi else None

def _flat(text):
    t = re.sub(r"\s+", " ", text or "")
    for q in ("``", "''", "“", "”", "`", "‘", "’"):
        t = t.replace(q, " ")
    return re.sub(r"\s+", " ", t)

def parse_section_101(text):
    """{paragraph number: category key} from a base CR's own section 101
    list, or {} if the text has no such list. Paragraphs are not assumed to
    be all 12 or in standard order -- a CR covering only the unfunded bills
    renumbers them, which is exactly why this is parsed, not assumed."""
    t = _flat(text)
    m = re.search(r"Sec\. 101\. Such amounts as may be necessary", t, re.I)
    if not m:
        return {}
    rest = t[m.start():]
    end = re.search(r"Sec\. 102\.", rest)
    body = rest[:end.start()] if end else rest[:20000]
    out = {}
    for p in re.finditer(r"\((\d{1,2})\) The (.{0,240}?Appropriations Act)\b", body):
        n, cats = int(p.group(1)), categories_in(p.group(2))
        if n not in out and len(cats) == 1:
            out[n] = cats[0]
    return out

def parse_cr(text, fy):
    """Everything funding-relevant in one measure's text, JSON-serializable.

    Forms read: a base CR (section 101 list; section 106(3) default date;
    optional 106(4) exception naming 101 paragraphs); an amendment striking
    the 106(3) date and/or the 106(4) date, or inserting a new 106(4)
    exception; an amendment striking paragraph (4) outright. Dates outside
    the fiscal year are rejected, never clamped."""
    t = _flat(text)
    cr = {"section_101": {str(k): v for k, v in parse_section_101(t).items()},
          "default_date": None, "exception_date": None, "exception_paragraphs": [],
          "amendment": False, "strikes_exception": False}
    def keep(m):
        d = sane_cr_date(parse_long_date(m.group(1)), fy) if m else None
        return d.isoformat() if d else None
    # Amendment forms first: they mention section 106 without restating it.
    m = (re.search(r"striking the date specified in section 106\(3\) and inserting (" + DATE_RE + r")", t)
         or re.search(r"section 106\(3\)[^.]{0,200}?inserting (" + DATE_RE + r")", t))
    if m and keep(m):
        cr["default_date"], cr["amendment"] = keep(m), True
    m = re.search(r"striking the date specified in section 106\(4\) and inserting (" + DATE_RE + r")", t)
    if m and keep(m):
        cr["exception_date"], cr["amendment"] = keep(m), True
    if re.search(r"striking paragraph \(4\) of section 106|section 106[^.]{0,120}?striking paragraph \(4\)", t):
        cr["strikes_exception"], cr["amendment"] = True, True
    # A 106(4) exception, stated in a base CR or inserted by an amendment.
    m = re.search(r"\(4\) In the case of appropriations and funds made available[^.]*?("
                  + DATE_RE + r")\s*\.", t)
    if m and keep(m):
        paras = sorted({int(n) for n in re.findall(r"101\((\d{1,2})\)", m.group(0))})
        if paras:
            cr["exception_date"], cr["exception_paragraphs"] = keep(m), paras
            if "inserting after paragraph (3) of section 106" in t[:m.start() + 10][-400:]:
                cr["amendment"] = True
    if not cr["default_date"]:
        m = re.search(r"shall be available until whichever of the following first occurs:"
                      r".{0,700}?\(3\)\s*(" + DATE_RE + r")", t)
        cr["default_date"] = keep(m)
    return cr

def parse_funded_through(text, fy):
    """The default (section 106(3)) date only; parse_cr is the full read."""
    d = parse_cr(text, fy)["default_date"]
    return date.fromisoformat(d) if d else None

def parse_full_year_divisions(text):
    """Which of the 12 bills a package enacts for the full year, from its
    division headings. The continuing-appropriations division never counts."""
    t = _flat(text).upper().replace("—", "--").replace("–", "--")
    found = []
    for m in re.finditer(r"DIVISION [A-Z]+\s*--", t):
        head = t[m.end():m.end() + 200]
        if "CONTINUING APPROPRIATIONS" in head[:80] or "APPROPRIATIONS" not in head:
            continue
        for key in categories_in(head):
            if key not in found:
                found.append(key)
    return found

TEXT_RANK = ["Enrolled", "Engrossed Amendment House", "Engrossed Amendment Senate",
             "Engrossed in House", "Engrossed in Senate", "Reported"]
def best_text_url(bill):
    vs = [v for v in bill.get("text_versions", []) if v["url"]]
    if not vs: return ""
    def rank(v):
        for i, r in enumerate(TEXT_RANK):
            if v["type"].startswith(r): return i
        return len(TEXT_RANK)
    vs.sort(key=lambda v: (rank(v), v.get("date") or ""))
    m = re.search(r"/pkg/(BILLS-[^/]+)/", vs[0]["url"])
    return (f"https://www.govinfo.gov/content/pkg/{m.group(1)}/html/{m.group(1)}.htm"
            if m else vs[0]["url"])

# ----------------------------------------------------------- funding chain

def apply_measures(measures, fy):
    """Replay the enacted measures in enactment order.

    Returns (stopgap {key: iso}, full_year_via {key: measure}, current_cr,
    warnings, critical). Only enacted measures are replayed; a measure that
    is continuing by title but whose date would not parse is critical, so
    the headline goes unconfirmed instead of quietly keeping an old date
    as if it were confirmed."""
    stopgap, via, warnings, critical = {}, {}, [], []
    section_101, exception_keys, current_cr = {}, set(), None
    enacted = [m for m in measures if m.get("stage") == "Enacted"]
    enacted.sort(key=lambda m: (enacted_date(m) or "9999",
                                (m.get("laws") or [{}])[0].get("number", ""), m["bill"]))
    for m in enacted:
        cr = m.get("cr") or {}
        for key in m.get("full_year", []):
            via[key] = m
        continuing = "continuing appropriations" in (m.get("title") or "").lower()
        if not cr.get("default_date") and not cr.get("exception_date"):
            if continuing:
                critical.append(f"{m['bill']} is an enacted continuing measure whose "
                                f"funding date could not be parsed from its text.")
            continue
        current_cr = m
        own = {int(k): v for k, v in (cr.get("section_101") or {}).items()}
        if not own and not cr.get("amendment") and section_101:
            warnings.append(f"{m['bill']}: no section 101 list parsed from this CR; "
                            f"the previous CR's coverage is carried.")
        if own and not cr.get("amendment"):
            section_101, exception_keys = own, set()   # a new base CR resets the ladder
        mapping = section_101 or own
        if cr.get("exception_paragraphs"):
            if not mapping:
                mapping = STANDARD_101
                critical.append(f"{m['bill']}: the base CR's section 101 list was not "
                                f"available, so its ladder exceptions were mapped by the "
                                f"standard paragraph order -- a fallback, not a reading.")
            exception_keys = {mapping[n] for n in cr["exception_paragraphs"] if n in mapping}
            missing = [n for n in cr["exception_paragraphs"] if n not in mapping]
            if missing:
                critical.append(f"{m['bill']}: section 101 paragraphs {missing} could "
                                f"not be mapped to a category.")
        if cr.get("strikes_exception"):
            exception_keys = set()
        if cr.get("exception_date") and not exception_keys:
            critical.append(f"{m['bill']} sets a section 106(4) exception date, but which "
                            f"bills it covers is not in the confirmed record.")
        covered = set(mapping.values()) if mapping else set(KEYS)
        if not mapping:
            warnings.append(f"{m['bill']}: no section 101 list in the confirmed record; "
                            f"the stopgap is read as covering all 12 bills.")
        if cr.get("default_date"):
            for key in covered - exception_keys:
                stopgap[key] = cr["default_date"]
        if cr.get("exception_date"):
            for key in exception_keys:
                stopgap[key] = cr["exception_date"]
    return stopgap, via, current_cr, warnings, critical

def bill_funding(today, fy, funded_through, full_year, evidence_complete=True):
    """One bill's funding state. funded_through is an ISO date or None."""
    _lo, fy_end = fy_bounds(fy)
    d = date.fromisoformat(funded_through) if funded_through else None
    if full_year or (d and d >= fy_end):
        return "full_year"
    if d:
        return "stopgap" if today <= d else "lapsed"
    return "lapsed" if evidence_complete else "unknown"

def compute_status(today, fy, funding, warnings=(), critical=(),
                   evidence_complete=True, presented_unsigned=()):
    """The headline, from per-bill funding.

    funding: {key: {"funded_through": iso|None, "full_year": bool}}.
    deadline is the earliest relevant date: the first stopgap to expire
    while funded, the earliest expiry while lapsed (so lapse_day counts
    the longest gap), Sep 30 when full-year. A bill with no funding in a
    complete record lapsed at the end of the prior fiscal year."""
    lo, fy_end = fy_bounds(fy)
    states, dates = {}, {}
    for key in KEYS:
        e = funding.get(key) or {}
        states[key] = bill_funding(today, fy, e.get("funded_through"),
                                   e.get("full_year", False), evidence_complete)
        dates[key] = (date.fromisoformat(e["funded_through"]) if e.get("funded_through")
                      else lo - timedelta(days=1))
    lapsed = [k for k in KEYS if states[k] == "lapsed"]
    unknown = [k for k in KEYS if states[k] == "unknown"]
    warnings, critical = list(warnings), list(critical)
    if unknown:
        critical.append("Funding for " + ", ".join(unknown) + " is not in the confirmed record.")
    if all(s == "full_year" for s in states.values()):
        state, deadline, lapse_day = "full_year", fy_end, None
    elif lapsed:
        deadline = min(dates[k] for k in lapsed)
        state = "partial_lapse" if any(s in ("full_year", "stopgap") for s in states.values()) else "lapse"
        lapse_day = (today - deadline).days
    elif unknown:
        state, deadline, lapse_day = "unknown", None, None
    else:
        state = "funded"
        deadline = min(dates[k] for k in KEYS if states[k] == "stopgap")
        lapse_day = None
    presented = list(presented_unsigned)
    if presented and state in ("lapse", "partial_lapse"):
        critical.append("Presented to the President but not confirmed signed after "
                        "expiry: " + ", ".join(presented) + ". A signing may not be "
                        "in either primary source yet.")
    all_warnings = list(dict.fromkeys(warnings + critical))
    return {"state": state,
            "deadline": deadline.isoformat() if deadline else None,
            "lapse_day": lapse_day,
            "lapsed_keys": lapsed,
            "confidence": "unconfirmed" if (critical or state == "unknown") else "confirmed",
            "warnings": all_warnings,
            "presented_unsigned": presented}

# ---------------------------------------------------------------------- main

MEANINGFUL = re.compile(r"Became Public Law|Presented to President|Signed by President|Signed into law|"
                        r"Passed/agreed to|agreed to the (House|Senate) amendment|Passed (House|Senate)|"
                        r"Reported by|Placed on the Union Calendar|Vetoed", re.I)
PASSED = ("Presented to President", "Passed both chambers", "Passed House", "Passed Senate")

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--discover", action="store_true")
    args = ap.parse_args()
    errors, warnings, critical = [], [], []
    now = datetime.now(timezone.utc)
    today = now.astimezone(ET_ZONE).date()
    fy, congresses = fiscal_year_on(today), None
    congresses = congresses_for_fy(fy)
    _fy_start, fy_end = fy_bounds(fy)

    prev = {}
    if (HERE / "data.json").exists():
        try: prev = json.loads((HERE / "data.json").read_text())
        except Exception: prev = {}
    if prev.get("fiscal_year") != fy:
        prev = {}        # a new fiscal year inherits no measures, dates, or signings
    # Last-known-good evidence, persisted in data.json (migrating the
    # pre-refactor shape, which carried one congress at the top level).
    known = {}
    for m in prev.get("measures", []):
        m = {"congress": prev.get("congress", congresses[0]), **m}
        known[bill_id(m)] = m
    prev_regular = {}
    for b in prev.get("bills", []):
        if b.get("type") and b.get("number"):
            prev_regular[b["key"]] = {"congress": b.get("congress", prev.get("congress", congresses[0])),
                                      "type": b["type"], "number": b["number"]}
        elif b.get("bill"):
            mm = re.match(r"(H\.R\.|S\.) (\d+)$", b["bill"])
            if mm:
                prev_regular[b["key"]] = {"congress": prev.get("congress", congresses[0]),
                                          "type": "hr" if mm.group(1) == "H.R." else "s",
                                          "number": int(mm.group(2))}

    last_disc = prev.get("last_discovery_at", "")
    prev_deadline = (prev.get("status") or {}).get("deadline")
    near = bool(prev_deadline) and (date.fromisoformat(prev_deadline) - today).days <= NEAR_DEADLINE_DAYS
    due = args.discover or not known or near or len(prev_regular) < 12
    if last_disc and not due:
        try: due = now - datetime.fromisoformat(last_disc) > timedelta(hours=DISCOVERY_EVERY_HOURS)
        except Exception: due = True
    discovery_failures, discovered_regular = [], {}
    if due:
        found, candidates, discovery_failures = discover(fy, congresses, today, errors)
        for k, v in found.items():
            known.setdefault(k, v)
        discovered_regular = select_regular(candidates)
        if not discovery_failures:
            last_disc = now.isoformat(timespec="seconds")
    if not known and SEED["fiscal_year"] == fy:
        known = {bill_id(m): dict(m) for m in SEED["measures"]}
        warnings.append("Discovery found no measures; the labelled seed fallback was used.")

    signings = white_house_signings(errors)
    measures, fetch_failures = [], []
    for k, ref in sorted(known.items()):
        old = ref if "title" in ref else {}
        try:
            b = fetch_bill(ref["congress"], ref["type"], int(ref["number"]))
        except Exception as e:
            errors.append(f"{k}: {e}"); fetch_failures.append(k)
            if old: measures.append(old)     # last-known-good, never dropped
            continue
        signed = old.get("signed")
        notice = signings.get(b["bill"])
        # A signing notice names a bill number, not a Congress: take it only
        # for a bill of the sitting Congress, or one already presented.
        if notice and (b["congress"] == congress_on(today)
                       or measure_stage(b, None) == "Presented to President"):
            signed = notice
        if signed and measure_stage(b, None) == "Vetoed" and not b["laws"]:
            critical.append(f"{b['bill']}: a White House signing notice conflicts with "
                            f"a veto in Bill Status; the veto is carried and no funding "
                            f"is credited.")
            signed = None
        stage = measure_stage(b, signed)
        m = {x: b[x] for x in ("congress", "type", "number", "bill", "title", "latest_action",
                               "laws", "congress_url", "source_url")}
        m.update(stage=stage, signed=signed, actions=b["actions"][:12],
                 cr=old.get("cr"), full_year=old.get("full_year", []),
                 text_url=old.get("text_url", ""))
        if stage in ("Enacted",) + PASSED:
            url = best_text_url(b)
            if url and (url != m["text_url"] or not m["cr"]):
                try:
                    raw, _ = fetch(url, timeout=60)
                    text = html.unescape(re.sub(r"<[^>]+>", " ", raw.decode("utf-8", "ignore")))
                    cr, divisions = parse_cr(text, fy), parse_full_year_divisions(text)
                    # A newer text version that parses worse than the persisted
                    # evidence does not overwrite it (e.g. a stub enrolled text).
                    if (cr["default_date"] or cr["exception_date"] or divisions
                            or not (m["cr"] or m["full_year"])):
                        m["cr"], m["full_year"], m["text_url"] = cr, divisions, url
                    else:
                        warnings.append(f"{b['bill']}: the latest text version did not "
                                        f"parse; the last-known-good parse is carried.")
                except Exception as e:
                    errors.append(f"{b['bill']} text: {e}")
                    if stage == "Enacted" and not m["cr"]:
                        critical.append(f"{b['bill']} is enacted but its text could not be fetched.")
        m["funded_through"] = (m["cr"] or {}).get("default_date") or old.get("funded_through")
        measures.append(m)

    stopgap, via, current_cr, chain_warnings, chain_critical = apply_measures(measures, fy)
    warnings += chain_warnings; critical += chain_critical

    # The 12 regular bills: discovery first, then the persisted record,
    # then (its own fiscal year only) the seed.
    refs = {}
    for key in KEYS:
        if key in discovered_regular:
            b = discovered_regular[key]
            refs[key] = {k: b[k] for k in ("congress", "type", "number")}
        elif key in prev_regular:
            refs[key] = prev_regular[key]
        elif SEED["fiscal_year"] == fy:
            refs[key] = {"congress": SEED["congress"], "type": "hr", "number": SEED["bills"][key]}
    bills, funding, missing = [], {}, []
    for key, name, agencies, _p in CATEGORIES:
        ref, entry = refs.get(key), None
        if ref:
            try:
                b = fetch_bill(ref["congress"], ref["type"], int(ref["number"]))
                signed = signings.get(b["bill"]) if b["congress"] == congress_on(today) else None
                entry = {"key": key, "name": name, "agencies": agencies,
                         "congress": b["congress"], "type": b["type"], "number": b["number"],
                         "bill": b["bill"], "stage": measure_stage(b, signed),
                         "latest_action": b["latest_action"], "laws": b["laws"],
                         "congress_url": b["congress_url"], "source_url": b["source_url"],
                         "_actions": b["actions"][:8]}
            except Exception as e:
                errors.append(f"{key} {ref}: {e}"); fetch_failures.append(key)
                old = next((x for x in prev.get("bills", []) if x.get("key") == key), None)
                if old:
                    entry = {k: v for k, v in old.items()
                             if k not in ("funding", "funded_through", "enacted_via")}
                    entry["_actions"] = []
        if entry is None:
            missing.append(key)
            entry = {"key": key, "name": name, "agencies": agencies, "congress": None,
                     "type": None, "number": None, "bill": None, "stage": "Not found",
                     "latest_action": {"date": "", "text": "No regular bill found in the bulk record."},
                     "laws": [], "congress_url": "", "source_url": "", "_actions": []}
        own_enacted = entry["stage"] == "Enacted"
        if key in via and not own_enacted:
            p = via[key]
            entry.update(stage="Enacted", enacted_via=p["bill"],
                         latest_action={"date": enacted_date(p) or p["latest_action"]["date"],
                                        "text": f"Enacted for the full year inside {p['bill']}."})
        full = own_enacted or key in via
        funding[key] = {"funded_through": fy_end.isoformat() if full else stopgap.get(key),
                        "full_year": full}
        bills.append(entry)
    if missing:
        critical.append("No regular bill found for: " + ", ".join(missing) + ".")

    evidence_complete = not discovery_failures and not fetch_failures and bool(last_disc)
    presented = [m["bill"] for m in measures if m["stage"] == "Presented to President"]
    status = compute_status(today, fy, funding, warnings, critical,
                            evidence_complete=evidence_complete,
                            presented_unsigned=presented)
    # A discovery or fetch failure matters most exactly when the answer can
    # change: near or past the deadline it drops confidence outright.
    if (discovery_failures or fetch_failures) and status["state"] != "full_year":
        d = date.fromisoformat(status["deadline"]) if status["deadline"] else today
        note = ("Primary-source refresh incomplete (" +
                "; ".join(discovery_failures + [f"{k} fetch failed" for k in fetch_failures]) +
                "); last-known-good evidence carried.")
        if (d - today).days <= NEAR_DEADLINE_DAYS:
            status["confidence"] = "unconfirmed"
        status["warnings"] = list(dict.fromkeys(status["warnings"] + [note]))
    if prev_deadline and status["deadline"] and status["deadline"] < prev_deadline \
            and (prev.get("status") or {}).get("state") == "funded" and status["state"] == "funded":
        status["warnings"] = list(dict.fromkeys(status["warnings"] + [
            f"The confirmed deadline moved earlier, from {prev_deadline} to "
            f"{status['deadline']}, on the enacted record."]))

    for entry in bills:
        e = funding[entry["key"]]
        entry["funding"] = bill_funding(today, fy, e["funded_through"], e["full_year"],
                                        evidence_complete)
        entry["funded_through"] = e["funded_through"] or (
            (fy_bounds(fy)[0] - timedelta(days=1)).isoformat() if evidence_complete else None)

    pending = []
    for m in measures:
        if m["stage"] == "Presented to President" or (
                m["stage"] in PASSED
                and m["latest_action"]["date"] >= (today - timedelta(days=60)).isoformat()):
            pending.append({**m, "presented_unsigned_after_expiry": bool(
                m["stage"] == "Presented to President"
                and status["state"] in ("lapse", "partial_lapse"))})
    recent, seen = [], set()
    pool = [(m["bill"], a) for m in measures for a in m.get("actions", [])] + \
           [(b["bill"], a) for b in bills for a in b.pop("_actions", []) if b["bill"]]
    for m in measures:
        if m["stage"] == "Enacted" and (m.get("signed") or {}).get("date"):
            pool.append((m["bill"], {"date": m["signed"]["date"],
                                     "text": "Signed into law (White House notice)."}))
    for bill, a in sorted(pool, key=lambda x: x[1]["date"], reverse=True):
        if a["date"] < (today - timedelta(days=45)).isoformat() or not MEANINGFUL.search(a["text"]):
            continue
        k = (bill, a["date"], a["text"][:60])
        if k in seen: continue
        seen.add(k); recent.append({"bill": bill, **a})
        if len(recent) >= 8: break

    enacted_keys = [b["key"] for b in bills if funding[b["key"]]["full_year"]]
    data = {"generated_at": now.isoformat(timespec="seconds"), "last_discovery_at": last_disc,
            "source": "U.S. Government Publishing Office (govinfo) Bill Status records and bill text, "
                      "plus White House signing notices — primary sources only",
            "fiscal_year": fy, "congress": congress_on(today), "congresses": congresses,
            "status": status, "funded_through": status["deadline"],
            "deadline_instant": (deadline_instant_for(date.fromisoformat(status["deadline"]))
                                 if status["deadline"] else None),
            "current_cr": current_cr, "pending": pending, "measures": measures, "recent": recent,
            "counts": {"enacted": len(enacted_keys),
                       "passed_house": sum(1 for b in bills if b["stage"] in
                                           ("Passed House", "Passed both chambers",
                                            "Presented to President", "Enacted")),
                       "passed_senate": sum(1 for b in bills if b["stage"] in
                                            ("Passed Senate", "Passed both chambers",
                                             "Presented to President", "Enacted")),
                       "full_year": sum(1 for b in bills if b["funding"] == "full_year"),
                       "lapsed": len(status["lapsed_keys"]), "total": len(bills)},
            "bills": bills, "errors": errors}
    (HERE / "data.json").write_text(json.dumps(data, indent=2) + "\n")
    print(f"FY{fy} congresses={congresses} {status} enacted {len(enacted_keys)}/12 "
          f"bills {[(b['key'], b['bill'], b['stage'], b['funding'], b['funded_through']) for b in bills]} "
          f"measures {[(m['bill'], m['stage'], m.get('funded_through'), m.get('full_year')) for m in measures]} "
          f"errors={errors}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
