import unittest
from datetime import date
import update as u

# Real text, trimmed: H.R. 5860 (118th), the FY2024 base CR -- section 101
# paragraph headings as enacted, conditions after each act name cut.
BASE_2024 = (
    "Sec. 101. Such amounts as may be necessary, at a rate for operations as provided "
    "in the applicable appropriations Acts for fiscal year 2023 and under the authority "
    "and conditions provided in such Acts, for continuing projects or activities that were "
    "conducted in fiscal year 2023, and for which appropriations, funds, or other authority "
    "were made available in the following appropriations Acts: "
    "(1) The Agriculture, Rural Development, Food and Drug Administration, and Related Agencies Appropriations Act, 2023 (division A of Public Law 117-328), except section 729. "
    "(2) The Commerce, Justice, Science, and Related Agencies Appropriations Act, 2023 (division B of Public Law 117-328), except section 540. "
    "(3) The Department of Defense Appropriations Act, 2023 (division C of Public Law 117-328). "
    "(4) The Energy and Water Development and Related Agencies Appropriations Act, 2023 (division D of Public Law 117-328). "
    "(5) The Financial Services and General Government Appropriations Act, 2023 (division E of Public Law 117-328). "
    "(6) The Department of Homeland Security Appropriations Act, 2023 (division F of Public Law 117-328). "
    "(7) The Department of the Interior, Environment, and Related Agencies Appropriations Act, 2023 (division G of Public Law 117-328). "
    "(8) The Departments of Labor, Health and Human Services, and Education Appropriations Act, 2023 (division H of Public Law 117-328). "
    "(9) The Legislative Branch Appropriations Act, 2023 (division I of Public Law 117-328). "
    "(10) The Military Construction, Veterans Affairs, and Related Agencies Appropriations Act, 2023 (division J of Public Law 117-328). "
    "(11) The Department of State, Foreign Operations, and Related Programs Appropriations Act, 2023 (division K of Public Law 117-328). "
    "(12) The Transportation, Housing and Urban Development, and Related Agencies Appropriations Act, 2023 (division L of Public Law 117-328). "
    "Sec. 102. (a) No appropriation or funds made available or authority granted pursuant to section 101 "
    "for the Department of Defense shall be used for new production. "
    "Sec. 106. Unless otherwise provided for in this Act or in the applicable appropriations Act for "
    "fiscal year 2024, appropriations and funds made available and authority granted pursuant to this "
    "Act shall be available until whichever of the following first occurs: (1) The enactment into law "
    "of an appropriation for any project or activity provided for in this Act. (2) The enactment into "
    "law of the applicable appropriations Act for fiscal year 2024 without any provision for such "
    "project or activity. (3) November 17, 2023.")
# Real text: BILLS-118hr6363enr, the laddered CR.
LADDER_6363 = (
    "by striking the date specified in section 106(3) and inserting ``February 2, 2024, except as "
    "provided in paragraph (4)''; (2) by inserting after paragraph (3) of section 106 the following: "
    "``(4) In the case of appropriations and funds made available and authority granted pursuant to "
    "sections 101(1), 101(4), 101(10), 101(12), 134, and 137, January 19, 2024.'';")
# Real text: BILLS-118hr2872enr, striking both ladder dates.
LADDER_2872 = (
    "by striking the date specified in section 106(3) and inserting ``March 8, 2024''; "
    "(2) by striking the date specified in section 106(4) and inserting ``March 1, 2024'';")

def measure(bill, text, fy, enacted, title=None, stage="Enacted"):
    return {"bill": bill, "stage": stage,
            "title": title or f"Continuing Appropriations Act, {fy}",
            "laws": [{"type": "Public Law", "number": "1"}] if stage == "Enacted" else [],
            "actions": [{"date": enacted, "text": "Became Public Law No: 1."}],
            "latest_action": {"date": enacted, "text": ""}, "signed": None,
            "cr": u.parse_cr(text, fy), "full_year": u.parse_full_year_divisions(text)}

def funding(stopgap=None, full=()):
    return {k: {"funded_through": (stopgap or {}).get(k), "full_year": k in full}
            for k in u.KEYS}

class Calendar(unittest.TestCase):
    def test_fy_boundaries(self):
        self.assertEqual(u.fiscal_year_on(date(2026, 9, 30)), 2026)
        self.assertEqual(u.fiscal_year_on(date(2026, 10, 1)), 2027)
        self.assertEqual(u.fiscal_year_on(date(2027, 9, 30)), 2027)
    def test_congress_boundaries(self):
        self.assertEqual(u.congress_on(date(2027, 1, 2)), 119)
        self.assertEqual(u.congress_on(date(2027, 1, 3)), 120)
        self.assertEqual(u.congress_on(date(2026, 12, 12)), 119)
        self.assertEqual(u.congresses_for_fy(2027), [119, 120])   # spans Jan 3, 2027
        self.assertEqual(u.congresses_for_fy(2028), [120])
        self.assertEqual(u.ordinal(121), "121st"); self.assertEqual(u.ordinal(113), "113th")
    def test_eastern_midnight(self):
        self.assertEqual(u.deadline_instant_for(date(2027, 3, 19)), "2027-03-20T04:00:00Z")  # DST
        self.assertEqual(u.deadline_instant_for(date(2026, 12, 11)), "2026-12-12T05:00:00Z") # standard

class Dates(unittest.TestCase):
    def test_section_106_and_amendment(self):
        self.assertEqual(u.parse_funded_through(BASE_2024, 2024), date(2023, 11, 17))
        self.assertEqual(u.parse_funded_through(
            "by striking the date specified in section 106(3) and inserting ``March 19, 2027'';", 2027),
            date(2027, 3, 19))
    def test_date_sanity(self):
        for bad in ("March 19, 2031", "September 30, 2026", "October 1, 2027"):
            self.assertIsNone(u.parse_funded_through(
                f"striking the date specified in section 106(3) and inserting ``{bad}''", 2027), bad)
        self.assertIsNone(u.parse_funded_through(
            "extensions through March 31, 2027 and September 30, 2027", 2027))
        self.assertIsNone(u.parse_funded_through("", 2027))
        # Sep 30 of the fiscal year is a full-year CR, and sane.
        self.assertEqual(u.parse_funded_through(
            "striking the date specified in section 106(3) and inserting ``September 30, 2027''", 2027),
            date(2027, 9, 30))
    def test_section_101_parsed_not_assumed(self):
        m = u.parse_section_101(BASE_2024)
        self.assertEqual([m[i] for i in range(1, 13)], u.KEYS)
        # A CR for only the unfunded bills renumbers: 101(1) is not Agriculture here.
        partial = ("Sec. 101. Such amounts as may be necessary, at a rate for operations, for "
                   "continuing projects or activities, in the following appropriations Acts: "
                   "(1) The Department of Homeland Security Appropriations Act, 2026. "
                   "(2) The Financial Services and General Government Appropriations Act, 2026. "
                   "Sec. 102. x")
        self.assertEqual(u.parse_section_101(partial), {1: "homeland", 2: "fsgg"})

class Ladder(unittest.TestCase):
    def test_fy2024_ladder_bill_by_bill(self):
        base = measure("H.R. 5860", BASE_2024, 2024, "2023-09-30")
        m6363 = measure("H.R. 6363", LADDER_6363, 2024, "2023-11-17",
                        "Further Continuing Appropriations and Other Extensions Act, 2024")
        stopgap, _via, _cr, _w, critical = u.apply_measures([base, m6363], 2024)
        self.assertEqual(critical, [])
        early = {k for k, d in stopgap.items() if d == "2024-01-19"}
        self.assertEqual(early, {"agriculture", "energy", "milcon", "thud"})  # 101(1),(4),(10),(12)
        self.assertEqual(stopgap["fsgg"], "2024-02-02")
        # Earliest deadline governs the headline; the rest are still funded.
        s = u.compute_status(date(2024, 1, 10), 2024, funding(stopgap))
        self.assertEqual((s["state"], s["deadline"], s["confidence"]),
                         ("funded", "2024-01-19", "confirmed"))
        s = u.compute_status(date(2024, 1, 21), 2024, funding(stopgap))
        self.assertEqual((s["state"], s["lapse_day"]), ("partial_lapse", 2))
        self.assertEqual(sorted(s["lapsed_keys"]), sorted(early))
        # H.R. 2872 strikes both dates; the exception keys carry forward.
        m2872 = measure("H.R. 2872", LADDER_2872, 2024, "2024-01-19",
                        "Further Additional Continuing Appropriations and Other Extensions Act, 2024")
        stopgap, _via, cr, _w, critical = u.apply_measures([base, m6363, m2872], 2024)
        self.assertEqual(critical, [])
        self.assertEqual({k for k, d in stopgap.items() if d == "2024-03-01"}, early)
        self.assertEqual(stopgap["defense"], "2024-03-08")
        self.assertEqual(cr["bill"], "H.R. 2872")

class States(unittest.TestCase):
    def test_2013_full_shutdown(self):
        # FY2014 began Oct 1, 2013 with nothing enacted; a complete record
        # with no funding is a lapse, day-counted from Sep 30.
        s = u.compute_status(date(2013, 10, 5), 2014, funding())
        self.assertEqual((s["state"], s["deadline"], s["lapse_day"], len(s["lapsed_keys"])),
                         ("lapse", "2013-09-30", 5, 12))
    def test_2018_19_partial_shutdown(self):
        full = ["defense", "labor", "energy", "legislative", "milcon"]
        stopgap = {k: "2018-12-21" for k in u.KEYS if k not in full}
        s = u.compute_status(date(2019, 1, 10), 2019, funding(stopgap, full))
        self.assertEqual((s["state"], s["deadline"], s["lapse_day"]),
                         ("partial_lapse", "2018-12-21", 20))
        self.assertIn("fsgg", s["lapsed_keys"]); self.assertNotIn("defense", s["lapsed_keys"])
        # Signing after the lapse (Jan 25, 2019) funds again from that record.
        stopgap = {k: "2019-02-15" for k in u.KEYS if k not in full}
        s = u.compute_status(date(2019, 1, 26), 2019, funding(stopgap, full))
        self.assertEqual((s["state"], s["deadline"]), ("funded", "2019-02-15"))
    def test_deadline_day_still_funded_then_lapse(self):
        f = funding({k: "2027-03-19" for k in u.KEYS})
        self.assertEqual(u.compute_status(date(2027, 3, 19), 2027, f)["state"], "funded")
        s = u.compute_status(date(2027, 3, 22), 2027, f)
        self.assertEqual((s["state"], s["lapse_day"]), ("lapse", 3))
    def test_full_year_and_full_year_cr(self):
        s = u.compute_status(date(2027, 5, 1), 2027, funding(full=u.KEYS))
        self.assertEqual((s["state"], s["deadline"]), ("full_year", "2027-09-30"))
        s = u.compute_status(date(2027, 5, 1), 2027, funding({k: "2027-09-30" for k in u.KEYS}))
        self.assertEqual(s["state"], "full_year")
    def test_incomplete_record_is_unknown_not_a_guess(self):
        s = u.compute_status(date(2027, 3, 22), 2027, funding(), evidence_complete=False)
        self.assertEqual((s["state"], s["confidence"]), ("unknown", "unconfirmed"))
        self.assertTrue(s["warnings"])

class Enactment(unittest.TestCase):
    def test_last_minute_cr_presented_then_signed(self):
        # H.R. 1520: presented Dec 11, 2026, the day the CR expired; signed Dec 12.
        bill = {"laws": [], "actions": [{"date": "2026-12-11", "text": "Presented to President."}]}
        self.assertEqual(u.measure_stage(bill, None), "Presented to President")
        f = funding({k: "2026-12-11" for k in u.KEYS})
        s = u.compute_status(date(2026, 12, 12), 2027, f, presented_unsigned=["H.R. 1520"])
        self.assertEqual(s["state"], "lapse")
        self.assertEqual(s["confidence"], "unconfirmed")          # signing may lag the record
        self.assertEqual(s["presented_unsigned"], ["H.R. 1520"])  # explicit, not buried
        self.assertEqual(u.measure_stage(bill, {"date": "2026-12-12"}), "Enacted")
        base = measure("H.R. 6500", BASE_2024.replace("November 17, 2023", "December 11, 2026")
                       .replace("fiscal year 2024", "fiscal year 2027"), 2027, "2026-09-02")
        pkg = measure("H.R. 1520",
                      "DIVISION A--FURTHER CONTINUING APPROPRIATIONS ACT, 2027 Sec. 101. "
                      "by striking the date specified in section 106(3) and inserting "
                      "``March 19, 2027''; "
                      "DIVISION B--LEGISLATIVE BRANCH APPROPRIATIONS ACT, 2027 Sec. 101. x "
                      "DIVISION C--MILITARY CONSTRUCTION, VETERANS AFFAIRS, AND RELATED "
                      "AGENCIES APPROPRIATIONS ACT, 2027",
                      2027, "2026-12-12",
                      "Further Continuing Appropriations, Legislative Branch, Military "
                      "Construction and Veterans Affairs, and Extensions Act, 2027")
        stopgap, via, cr, _w, critical = u.apply_measures([base, pkg], 2027)
        self.assertEqual(critical, [])
        self.assertEqual(sorted(via), ["legislative", "milcon"])
        self.assertEqual(stopgap["fsgg"], "2027-03-19")
        s = u.compute_status(date(2026, 12, 12), 2027, funding(stopgap, via))
        self.assertEqual((s["state"], s["deadline"], s["confidence"]),
                         ("funded", "2027-03-19", "confirmed"))
    def test_veto_does_not_fund(self):
        bill = {"laws": [], "actions": [{"date": "2027-03-20", "text": "Vetoed by President."},
                                        {"date": "2027-03-19", "text": "Presented to President."}]}
        self.assertEqual(u.measure_stage(bill, {"date": "2027-03-20"}), "Vetoed")
        vetoed = measure("H.R. 9", "striking the date specified in section 106(3) and "
                                   "inserting ``September 30, 2027''", 2027, "2027-03-20",
                         stage="Vetoed")
        passed = measure("S. 9", "striking the date specified in section 106(3) and "
                                 "inserting ``September 30, 2027''", 2027, "2027-03-20",
                         stage="Passed both chambers")
        stopgap, via, cr, _w, _c = u.apply_measures([vetoed, passed], 2027)
        self.assertEqual((stopgap, via, cr), ({}, {}, None))
    def test_normal_full_year_divisions(self):
        t = ("DIVISION A--AGRICULTURE, RURAL DEVELOPMENT, FOOD AND DRUG ADMINISTRATION, AND "
             "RELATED AGENCIES APPROPRIATIONS ACT, 2027 Sec. 101. x "
             "DIVISION B--DEPARTMENT OF DEFENSE APPROPRIATIONS ACT, 2027 Sec. 101. x "
             "DIVISION C--OTHER MATTERS Sec. 101. x")
        self.assertEqual(sorted(u.parse_full_year_divisions(t)), ["agriculture", "defense"])
        omnibus = measure("H.R. 1", t, 2027, "2027-03-01", "Consolidated Appropriations Act, 2027")
        _s, via, _cr, _w, critical = u.apply_measures([omnibus], 2027)
        self.assertEqual((sorted(via), critical), (["agriculture", "defense"], []))
    def test_unparsed_enacted_cr_is_unconfirmed(self):
        odd = measure("H.R. 7", "Sec. 101. Funds are provided as in the prior year, "
                                "until the date in section 999.", 2027, "2027-03-19")
        _s, _v, _cr, _w, critical = u.apply_measures([odd], 2027)
        self.assertTrue(critical)
        s = u.compute_status(date(2027, 3, 20), 2027,
                             funding({k: "2027-03-19" for k in u.KEYS}), critical=critical)
        self.assertEqual(s["confidence"], "unconfirmed")

class Discovery(unittest.TestCase):
    def test_measure_titles(self):
        for title in ("Further Continuing Appropriations, Legislative Branch, and Extensions Act, 2027",
                      "Full-Year Continuing Appropriations and Extensions Act, 2027",
                      "Consolidated Appropriations Act, 2027",
                      "Making continuing appropriations for fiscal year 2027, and for other purposes.",
                      "Energy and Water Development and Legislative Branch Appropriations Act, 2027"):
            self.assertTrue(u.is_funding_measure(title, 2027), title)
        for title in ("Continuing Appropriations Act, 2026",
                      "Prevent Government Shutdowns Act of 2027",
                      "Financial Services and General Government Appropriations Act, 2027"):
            self.assertFalse(u.is_funding_measure(title, 2027), title)
    def test_simulated_future_discovery(self):
        # Oct 2030: FY2031, across the 121st and 122nd. No number here is known
        # to the code; classification is by derived year, committee, and title.
        fy = u.fiscal_year_on(date(2030, 10, 1))
        self.assertEqual((fy, u.congresses_for_fy(fy)), (2031, [121, 122]))
        def bill(t, n, title, committee, official=None, laws=()):
            return {"congress": 121, "type": t, "number": n, "bill": f"{u.DISPLAY[t]} {n}",
                    "title": title, "committees": [committee], "laws": list(laws),
                    "actions": [], "introduced_date": "2030-05-01",
                    "titles": ([{"type": "Official Title as Introduced", "title": official}]
                               if official else [])}
        cr = bill("s", 4321, "Further Continuing Appropriations Act, 2031", "ssap00")
        vehicle = bill("hr", 17, "Continuing Appropriations and Extensions Act, 2031", "hsif00")
        self.assertTrue(u.is_funding_measure(cr["title"], fy))       # Senate-originated
        self.assertTrue(u.is_funding_measure(vehicle["title"], fy))  # unrelated vehicle, current title
        house = bill("hr", 9001, "Financial Services and General Government Appropriations Act, 2031", "hsap00")
        senate = bill("s", 900, "Making appropriations for financial services and general government "
                                "for the fiscal year ending September 30, 2031, and for other purposes.",
                      "ssap00")
        self.assertEqual(u.regular_category(house, fy), "fsgg")
        self.assertEqual(u.regular_category(senate, fy), "fsgg")
        self.assertEqual(u.select_regular({"fsgg": [senate, house]})["fsgg"]["type"], "hr")
        senate["laws"] = [{"type": "Public Law", "number": "121-9"}]
        self.assertEqual(u.select_regular({"fsgg": [senate, house]})["fsgg"]["type"], "s")
        # Not regular bills: wrong committee, a supplemental, last year's bill,
        # and an omnibus whose portion titles name every category.
        self.assertIsNone(u.regular_category(
            bill("hr", 2, "Defense Appropriations Act, 2031", "hsas00"), fy))
        self.assertIsNone(u.regular_category(
            bill("hr", 3, "Emergency Supplemental Appropriations Act, 2031", "hsap00"), fy))
        self.assertIsNone(u.regular_category(
            bill("hr", 4, "Financial Services and General Government Appropriations Act, 2030",
                 "hsap00"), fy))
        omnibus = bill("hr", 5, "Consolidated Appropriations Act, 2031", "hsap00")
        omnibus["titles"] = [{"type": "Short Title(s) as Passed House for portions of this bill",
                              "title": "Financial Services and General Government Appropriations Act, 2031"}]
        self.assertIsNone(u.regular_category(omnibus, fy))
    def test_bill_xml_shape(self):
        raw = b"""<billStatus><bill><title>Legislative Branch Appropriations Act, 2031</title>
        <introducedDate>2030-05-01</introducedDate><committees><item><systemCode>hsap00</systemCode>
        </item></committees><latestAction><actionDate>2030-06-01</actionDate><text>Reported.</text>
        </latestAction></bill></billStatus>"""
        b = u.parse_bill_xml(raw, 121, "hr", 9002)
        self.assertEqual(u.regular_category(b, 2031), "legislative")
        self.assertIn("121st-congress", b["congress_url"])

if __name__ == "__main__": unittest.main()
