#!/usr/bin/env python3
"""
Funding tracker updater — primary sources only.

Fetches the official Bill Status XML that the Government Publishing Office
(govinfo) publishes for Congress.gov, for:
  * the current continuing resolution, and
  * each of the 12 regular FY appropriations bills (House measures).

Writes data.json next to index.html. The page reads only data.json, so it
never depends on a third-party news site, an API key, or a CORS proxy.

Run:  python3 update.py
Schedule: .github/workflows/update.yml runs this hourly and commits data.json.
To follow a NEW stopgap: add its bill number to WATCH_CRS below — one line.
"""
import json, sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

CONGRESS = 119
BASE = "https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}{t}{n}.xml"
HERE = Path(__file__).resolve().parent

# name, bill number, plain-English agencies (for the reader, not the record)
BILLS = [
    ("Agriculture, Rural Development, FDA", 8646, "USDA, SNAP & WIC, Food and Drug Administration"),
    ("Commerce, Justice, Science", 8845, "Commerce, Justice / FBI, NASA, National Science Foundation"),
    ("Defense", 9495, "Department of Defense, including military pay"),
    ("Energy and Water Development", 9022, "Department of Energy, Army Corps of Engineers"),
    ("Financial Services and General Government", 8495, "The Judiciary — the federal courts — plus Treasury / IRS, Executive Office of the President, SBA"),
    ("Homeland Security", 9310, "DHS: TSA, CBP, ICE, FEMA, Coast Guard, CISA"),
    ("Interior, Environment", 9171, "Interior / National Park Service, EPA, Forest Service"),
    ("Labor, Health and Human Services, Education", 9260, "Labor, HHS / NIH & CDC, Education, Social Security operations"),
    ("Legislative Branch", 9010, "Congress, Library of Congress, GAO"),
    ("Military Construction, Veterans Affairs", 8469, "Military construction, Department of Veterans Affairs"),
    ("National Security, Department of State", 8595, "State Department, passports & consular work, foreign assistance"),
    ("Transportation, Housing and Urban Development", 9170, "Transportation / FAA, Housing and Urban Development"),
]

# Continuing resolutions / funding laws to watch, newest last.
# The last one that is actually a public law sets the current deadline.
WATCH_CRS = [
    {"type": "hr", "number": 6500, "public_law": "119-103",
     "title": "Continuing Appropriations and Extensions Act, 2027",
     "funded_through": "2026-12-11"},  # Div. A, Sec. 106(3) of the law text
]

def fetch_bill(bill_type, number):
    url = BASE.format(c=CONGRESS, t=bill_type, n=number)
    req = urllib.request.Request(url, headers={"User-Agent": "robertmcatee.net/funding (primary-source tracker)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        root = ET.fromstring(r.read())
    b = root.find("bill")
    def txt(path):
        e = b.find(path)
        return (e.text or "").strip() if e is not None and e.text else ""
    laws = []
    laws_el = b.find("laws")
    if laws_el is not None:
        for law in laws_el.findall("item"):
            laws.append({"type": law.findtext("type", ""), "number": law.findtext("number", "")})
    actions = []
    acts_el = b.find("actions")
    if acts_el is not None:
        for item in acts_el.findall("item"):
            actions.append({
                "date": item.findtext("actionDate", ""),
                "text": (item.findtext("text", "") or "").strip(),
                "chamber": item.findtext("actionBy", ""),
            })
    return {
        "number": number, "type": bill_type.upper().replace("HR", "H.R."),
        "title": txt("title"), "update_date": txt("updateDate"),
        "latest_action": {"date": txt("latestAction/actionDate"), "text": txt("latestAction/text")},
        "laws": laws, "actions": actions,
        "congress_url": f"https://www.congress.gov/bill/{CONGRESS}th-congress/house-bill/{number}",
        "source_url": url,
    }

def stage_for(bill):
    if bill["laws"]:
        return "Enacted"
    texts = [a["text"] for a in bill["actions"]]
    if any(t.startswith("Passed Senate") or "Passed/agreed to in Senate" in t for t in texts):
        return "Passed Senate"
    if any(t.startswith("Passed House") or "Passed/agreed to in House" in t or "On passage Passed" in t for t in texts):
        return "Passed House"
    if any("Reported" in t or "Placed on the Union Calendar" in t for t in texts):
        return "Reported"
    return "Introduced"

def main():
    out_bills, errors = [], []
    for name, num, agencies in BILLS:
        try:
            b = fetch_bill("hr", num)
            out_bills.append({
                "name": name, "agencies": agencies, "bill": f"H.R. {num}",
                "stage": stage_for(b), "latest_action": b["latest_action"],
                "laws": b["laws"], "congress_url": b["congress_url"], "source_url": b["source_url"],
            })
        except Exception as e:  # keep last good data.json rather than blanking the page
            errors.append(f"H.R. {num}: {e}")
    if errors and len(errors) == len(BILLS):
        print("All fetches failed; leaving data.json untouched.", file=sys.stderr); return 1
    cr = None
    for w in WATCH_CRS:
        try:
            b = fetch_bill(w["type"], w["number"])
            if b["laws"] or w is WATCH_CRS[-1]:
                cr = {**w, "bill": f"H.R. {w['number']}", "laws": b["laws"],
                      "latest_action": b["latest_action"], "congress_url": b["congress_url"]}
        except Exception as e:
            errors.append(f"CR H.R. {w['number']}: {e}")
    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "U.S. Government Publishing Office (govinfo) Bill Status XML — the primary record behind Congress.gov",
        "fiscal_year": 2027, "congress": CONGRESS,
        "funded_through": cr["funded_through"] if cr else None,
        "deadline_instant": "2026-12-12T05:00:00Z",  # midnight ET at the start of Dec 12
        "current_cr": cr,
        "counts": {
            "enacted": sum(1 for b in out_bills if b["stage"] == "Enacted"),
            "passed_house": sum(1 for b in out_bills if b["stage"] in ("Passed House", "Passed Senate", "Enacted")),
            "passed_senate": sum(1 for b in out_bills if b["stage"] in ("Passed Senate", "Enacted")),
            "total": len(out_bills),
        },
        "bills": out_bills, "errors": errors,
    }
    (HERE / "data.json").write_text(json.dumps(data, indent=2) + "\n")
    print(f"Wrote data.json — enacted {data['counts']['enacted']}/12, "
          f"House {data['counts']['passed_house']}/12, Senate {data['counts']['passed_senate']}/12, errors: {len(errors)}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
