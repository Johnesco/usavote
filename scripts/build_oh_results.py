"""Build data/oh/results-2026.json: Ohio's Nov. 3, 2026 statewide races, by county. The results adapter for Ohio
(docs/PIPELINE.md, Part 6; record in docs/records/ohio.md).

Sources, under data/raw/oh/ (not committed):
  official/statewide-races-summary.xlsx: the Secretary of State's "November 3, 2026 General Official Canvass", Statewide Races
    Summary, from the data portal's Past Election Results, saved from Chrome on 2026-12-08 (scripts get a 403). Every vote count
    and every county's ballots counted come from it.
  results/VSSC1622-2026-11-08.xml: the election-night NIST 1500-100 file from the old results site (liveresults.ohiosos.gov,
    now retired), saved by plain curl. It's read only for which races there are, each candidate's party code, last name and term
    dates, and the U.S. House candidates' parties; its votes are replaced by the official canvass's, county by county.
Land area and county codes: the 2020 Census redistricting file's county records (data/raw/oh/census/oh2020.pl.zip).

These results are OFFICIAL: the spreadsheet is the official canvass. Its candidates must be the XML's, but for write-ins the
canvass adds ("(WI)" in its column names), which go in "other".

Maps only statewide candidate races with exactly one Democrat and one Republican; everyone else, Libertarians and write-ins
included, goes in "other". State Issue 3 (yes or no) and the races below statewide aren't mapped.

Stops unless: the XML is the same election-night file, the canvass has all 88 counties matching the Census file one to one, each
of its candidate columns adds up over the counties to its own Total row, every XML candidate is in the canvass and every other
canvass candidate is a write-in, and no county's votes in a race exceed its ballots counted. The XML's checks still run on the XML:
all precincts reporting, counties adding up to its state figures, and its one county with more votes than ballots cast
(BALLOTS_TOO_LOW, below), which any change stops.

Run:  python scripts/build_oh_results.py
"""
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from pathlib import Path

from chamber import chamber_race, summary as chamber_summary

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "oh"
FEED = RAW / "results" / "VSSC1622-2026-11-08.xml"
OUT = ROOT / "data" / "oh" / "results-2026.json"
SITE_URL = "https://liveresults.ohiosos.gov/"
FEED_URL = "https://liveresults.ohiosos.gov/Api/v1/download?filename=VSSC1622XmlFileBlob"
RETRIEVED = "2026-12-08"  # the official canvass; the XML was saved 2026-11-08
OFFICIAL = RAW / "official" / "statewide-races-summary.xlsx"
OFFICIAL_URL = "https://publicfiles.ohiosos.gov/election-results/past-elections/2026/General%20Election:%20November%203,%202026/group1/statewide-races-summary.xlsx"
PORTAL_URL = "https://data.ohiosos.gov/portal/past-election-results"
STATUS = "UnofficialPartial"  # if this changes, state.js's wording has to be read again before the page can say anything new
SQ_M_PER_SQ_MI = 2_589_988.110336
COUNTIES = 88
MONTHS = "Jan. Feb. March April May June July Aug. Sept. Oct. Nov. Dec.".split()
XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
# Wyandot's ballots cast in the file (8,739) is below its votes in all eight mapped races (8,860 to 9,975), and every other county's
# is above them. The file can't say which is wrong. The votes are used as published and ballots cast isn't shown.
BALLOTS_TOO_LOW = {"Wyandot": 8739}
# the file's party code -> ours (the code the pages already know, or words a reader can follow)
PARTY = {"DEM": "DEM", "REP": "REP", "LIB": "L", "Other-part": "Other party", "Write-in": "W"}


def norm(s):
    return re.sub(r"[^A-Z]", "", s.upper())


def day(iso):
    y, m, d = iso.split("-")
    return f"{MONTHS[int(m) - 1]} {int(d)}, {y}"


# the file's name for a race and its term's first day (two Supreme Court seats share a name): (our id, label, menu group), in menu order.
# A label's date comes from the file.
RACES = {
    ("U.S. Senator", None): ("u-s-senate", lambda term: f"U.S. Senate (unexpired term to {day(term['EndDate'])})", "Federal"),
    ("Governor and Lieutenant Governor", None): ("governor", lambda term: "Governor and Lieutenant Governor", "Statewide"),
    ("Attorney General", None): ("attorney-general", lambda term: "Attorney General", "Statewide"),
    ("Auditor of State", None): ("auditor", lambda term: "Auditor of State", "Statewide"),
    ("Secretary of State", None): ("secretary-of-state", lambda term: "Secretary of State", "Statewide"),
    ("Treasurer of State", None): ("treasurer", lambda term: "Treasurer of State", "Statewide"),
    ("Justice of the Supreme Court", "2027-01-01"): ("supreme-court-jan-1", lambda term: f"Supreme Court (term from {day(term['StartDate'])})", "Supreme Court"),
    ("Justice of the Supreme Court", "2027-01-02"): ("supreme-court-jan-2", lambda term: f"Supreme Court (term from {day(term['StartDate'])})", "Supreme Court"),
}

raw = FEED.read_bytes()
print(f"{FEED.name}: SHA-256 {hashlib.sha256(raw).hexdigest()}")
root = ET.fromstring(raw)
assert root.get("Status") == STATUS, ("the file's status changed: read state.js's wording again", root.get("Status"))
generated = root.get("GeneratedDate")
m = re.fullmatch(r"(\d{4}-\d\d-\d\d)T(\d\d:\d\d):\d\dZ", generated)
assert m, generated
UPDATED = f"{day(m[1])}, {m[2]} UTC"  # the file's own stamp, as it writes it

election = root.find("{*}Election")
gp = list(root.find("{*}GpUnitCollection"))
state_id = next(g.get("ObjectId") for g in gp if g.get("Type") == "State")
parties = {p.get("ObjectId"): p.get("Abbreviation") for p in root.find("{*}PartyCollection")}
persons = {p.get("ObjectId"): p for p in root.find("{*}PersonCollection")}
offices = {o.get("ObjectId"): o for o in root.find("{*}OfficeCollection")}
candidates = {c.get("ObjectId"): c for c in election.find("{*}CandidateCollection")}

# ---------- counties: code, name and land area from the Census file ----------
counties, by_name = [], {}
with zipfile.ZipFile(RAW / "census" / "oh2020.pl.zip").open("ohgeo2020.pl") as f:
    for line in io.TextIOWrapper(f, encoding="latin-1"):
        r = line.rstrip("\n").split("|")
        if r[2] == "050" and r[3] == "00" and r[4] == "00":
            name = r[86].removesuffix(" County")
            c = dict(fips=r[8].split("US")[1], name=name, landSqMi=round(float(r[-13]) / SQ_M_PER_SQ_MI, 3))
            counties.append(c); by_name[norm(name)] = c
counties.sort(key=lambda c: c["fips"])
assert len(counties) == COUNTIES, len(counties)
index = {c["fips"]: i for i, c in enumerate(counties)}

# ---------- the file's counties, and how far each has reported ----------
row_of, ballots = {}, [0] * COUNTIES  # the file's id for a county -> its row; each row's ballots cast
uocava = provisional = precincts = 0
units = [g for g in gp if g.get("Type") == "County" and g.get("IsElectoralDistrict") == "false"]
assert len(units) == COUNTIES, len(units)
for g in units:
    c = by_name[norm(g.get("Name"))]  # a KeyError here is a county the Census file doesn't know
    i = index[c["fips"]]
    assert g.get("ObjectId") not in row_of and i not in row_of.values(), ("county listed twice", g.get("Name"))
    row_of[g.get("ObjectId")] = i
    assert g.get("SubUnitsReported") == g.get("TotalSubUnits"), (g.get("Name"), "precincts not all reporting")
    precincts += int(g.get("TotalSubUnits"))
    summary = {s.get("Type"): s for s in g.findall("{*}SummaryCounts")}
    assert summary["Total"].get("BallotsCast") == g.get("VotersParticipated"), g.get("Name")
    ballots[i] = int(g.get("VotersParticipated"))
    uocava += int(summary["Absentee"].get("BallotsOutstanding", 0))  # the file's "Absentee"; the results site calls this column Outstanding UOCAVA Absentees
    provisional += int(summary["Provisional"].get("BallotsOutstanding", 0))
assert len(row_of) == COUNTIES


def counts(selection, what):
    """A selection's votes: (the file's state figure, its count in each county's row). Stops on a county missing or doubled."""
    state, by_row = None, [None] * COUNTIES
    for v in selection.findall(".//{*}VoteCounts"):
        unit, n = v.findtext("{*}GpUnitId"), int(v.get("Count"))
        if unit == state_id:
            assert state is None, what
            state = n
        else:
            assert by_row[row_of[unit]] is None, what
            by_row[row_of[unit]] = n
    assert state is not None and None not in by_row, (what, "a county or the state is missing")
    return state, by_row


races, left_out, over = [], {}, set()
for contest in election.find("{*}ContestCollection"):
    name = contest.get("Name").strip()
    if contest.findtext("{*}JurisdictionalScopeId") != state_id:
        kind = re.sub(r"\s*-\s*District \d+$", "", name)
        left_out[kind] = left_out.get(kind, 0) + 1
        continue
    if contest.get(XSI_TYPE) != "CandidateContest":
        left_out[name] = "yes or no, no candidates"
        continue
    term = offices[contest.findtext("{*}OfficeId")].find("{*}Term").attrib
    key = (name, term.get("StartDate"))
    assert key in RACES, ("a statewide race isn't in the RACES table", key)
    rid, label, group = RACES[key]
    assert (term.get("Type") == "UnexpiredTerm") == (rid == "u-s-senate"), (rid, term)

    table = [[0, 0, 0, 0] for _ in counties]
    cands = []
    for s in contest.findall("{*}BallotSelection"):
        people = [candidates[i.text] for i in s.findall("{*}CandidateId")]
        code = parties[people[0].findtext("{*}PartyId")]
        assert code in PARTY, (name, "a party with no code here", code)
        party = PARTY[code]
        assert (s.get("IsWriteIn") == "true") == (party == "W"), (name, code)
        assert len(people) == 1 or (rid == "governor" and len(people) == 2 and people[0].get("IsTopTicket") == "true"), (name, "ticket shape")
        names = [" ".join(p.findtext("{*}BallotName/{*}LanguageString").split()) for p in people]
        state_votes, by_row = counts(s, (name, names))
        assert sum(by_row) == state_votes, (name, names, "counties don't add up to the state figure", sum(by_row), state_votes)
        for i, v in enumerate(by_row):
            k = {"DEM": 0, "REP": 1}.get(party, 2)
            table[i][k] += v; table[i][3] += v
        last = persons[people[0].findtext("{*}PersonId")].findtext("{*}LastName").strip()
        cands.append(dict(name=" and ".join(names), last=last, party=party, incumbent=False, votes=state_votes))
    found = [c["party"] for c in cands]
    assert found.count("DEM") == 1 and found.count("REP") == 1, (name, found)
    cands.sort(key=lambda c: -c["votes"])
    for row, cast, c in zip(table, ballots, counties):
        assert row[0] + row[1] + row[2] == row[3], (name, c["name"])
        assert row[3] <= cast or BALLOTS_TOO_LOW.get(c["name"]) == cast, (name, c["name"], "more votes than ballots cast", row[3], cast)
        if row[3] > cast: over.add(c["name"])
    assert sum(row[3] for row in table) == sum(c["votes"] for c in cands), name
    races.append(dict(id=rid, office=name, label=label(term), group=group, candidates=cands, counties=table))

assert len(races) == len(RACES), "statewide races differ from the RACES table"

# ---------- the official canvass: every vote count, county by county ----------
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
book = zipfile.ZipFile(OFFICIAL)
print(f"{OFFICIAL.name}: SHA-256 {hashlib.sha256(OFFICIAL.read_bytes()).hexdigest()}")
shared = ["".join(t.text or "" for t in si.iter(X + "t")) for si in ET.fromstring(book.read("xl/sharedStrings.xml"))]
sheet_names = [e.get("name") for e in ET.fromstring(book.read("xl/workbook.xml")).iter(X + "sheet")]
modified = re.search(r"<dcterms:modified[^>]*>(\d{4}-\d\d-\d\d)T", book.read("docProps/core.xml").decode())[1]
UPDATED = day(modified)  # the canvass file's own date


def column(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(): n = n * 26 + ord(ch) - 64
    return n - 1


def canvass(sheet):
    """One sheet: {race title: [(column name, total, [votes in each county's row])]}, and each row's ballots counted."""
    rows = []
    for row in ET.fromstring(book.read(f"xl/worksheets/sheet{sheet_names.index(sheet) + 1}.xml")).iter(X + "row"):
        r = {}
        for c in row.iter(X + "c"):
            v = c.find(X + "v")
            if v is not None: r[column(c.get("r"))] = shared[int(v.text)] if c.get("t") == "s" else v.text
        rows.append(r)
    assert rows[0][0].startswith("November 3, 2026 General Official Canvass"), (sheet, rows[0][0])
    assert [rows[1][j] for j in range(5)] == ["County Name", "Region Name", "Media Market", "Registered Voters", "Ballots Counted"], sheet
    assert rows[2][0] == "Total" and rows[3][0] == "Percentage" and len(rows) == 4 + COUNTIES, sheet
    row_index = [index[by_name[norm(r[0])]["fips"]] for r in rows[4:]]  # a KeyError is a county the Census file doesn't know
    assert sorted(row_index) == list(range(COUNTIES)), (sheet, "counties listed twice or missing")
    cast = [0] * COUNTIES
    for i, r in zip(row_index, rows[4:]): cast[i] = int(r[4])
    assert sum(cast) == int(rows[2][4]), (sheet, "ballots counted don't add up")
    out, title = {}, None
    for j in range(6, max(rows[1]) + 1):
        if rows[0].get(j): title = " ".join(rows[0][j].split()); out[title] = []
        votes = [0] * COUNTIES
        for i, r in zip(row_index, rows[4:]): votes[i] = int(r.get(j, 0))
        assert sum(votes) == int(rows[2][j]), (sheet, title, rows[1][j], "counties don't add up to the Total row")
        out[title].append((" ".join(rows[1][j].split()), int(rows[2][j]), votes))
    return out, cast


official, cast = {}, None
for sheet in ("Statewide Offices", "Supreme Court", "U.S. Congress"):
    got, c = canvass(sheet)
    assert cast is None or c == cast, ("sheets disagree on ballots counted", sheet)
    official.update(got); cast = c
WRITE_IN = re.compile(r"(.+) \(WI\)\*$")
PLAIN = lambda name: re.sub(r" \((D|R|L|WI)\)\*?$", "", name)  # the canvass writes the party after the name
CANVASS_PARTY = {"D": "DEM", "R": "REP", "L": "L", "WI": "W"}  # no letter: an independent or a party the canvass doesn't name


def match_key(name, party):
    """The two files spell some names differently (Robert A. McColley, Robert McColley), so a candidate is matched on the
    first person's last name and the party, which has to be unique in its race."""
    first = name.split(" and ")[0].split()
    last = next(w for w in reversed(first) if w.upper().strip(".") not in {"JR", "SR", "II", "III", "IV"})
    return norm(last), party


def canvass_key(column_name):
    m = re.search(r" \((D|R|L|WI)\)\*?$", column_name)
    return match_key(PLAIN(column_name), CANVASS_PARTY[m[1]] if m else "other")
TITLES = {
    "u-s-senate": "U.S. Senator Unexpired Term Ending 01/03/2029",
    "governor": "Governor and Lieutenant Governor",
    "attorney-general": "Attorney General",
    "auditor": "Auditor of State",
    "secretary-of-state": "Secretary of State",
    "treasurer": "Treasurer of State",
    "supreme-court-jan-1": "Justice of the Supreme Court Term Commencing 01/01/2027",
    "supreme-court-jan-2": "Justice of the Supreme Court Term Commencing 01/02/2027",
}
over_canvass, added_write_ins = set(), []
for race in races:
    cols = {canvass_key(n): (n, total, votes) for n, total, votes in official[TITLES[race["id"]]]}
    assert len(cols) == len(official[TITLES[race["id"]]]), (race["id"], "two candidates with the same last name and party")
    table = [[0, 0, 0, 0] for _ in counties]
    cands = []
    for c in race["candidates"]:
        k = match_key(c["name"], c["party"] if c["party"] in ("DEM", "REP", "L", "W") else "other")
        n, total, votes = cols.pop(k)  # a KeyError is an election-night candidate the canvass doesn't have
        cands.append({**c, "votes": total})
        for i, v in enumerate(votes):
            table[i][{"DEM": 0, "REP": 1}.get(c["party"], 2)] += v; table[i][3] += v
    for n, total, votes in cols.values():  # the canvass's own write-ins
        m = WRITE_IN.fullmatch(n)
        assert m, (race["id"], n, "a candidate the election-night file didn't have who isn't a write-in")
        cands.append(dict(name=m[1], last=m[1].split()[-1], party="W", incumbent=False, votes=total))
        added_write_ins.append((race["id"], m[1]))
        for i, v in enumerate(votes): table[i][2] += v; table[i][3] += v
    for row, n, c in zip(table, cast, counties):
        if row[3] > n: over_canvass.add(c["name"])
    race["candidates"] = sorted(cands, key=lambda c: -c["votes"])
    race["counties"] = table
assert not over_canvass, ("more votes than ballots counted in the official canvass", over_canvass)
print("write-ins in the canvass and not in the election-night file, counted as other:", added_write_ins)
assert over == set(BALLOTS_TOO_LOW), ("the counties with more votes than ballots cast changed", over)
print("election-night file only, replaced below by the canvass: more votes than ballots cast in", BALLOTS_TOO_LOW)
order = [v[0] for v in RACES.values()]
races.sort(key=lambda r: order.index(r["id"]))
print("left out:", left_out)
assert all(sum(row[3] for row in r["counties"]) for r in races)

# ---------- U.S. House: every district, added up by county, with each district's own result (scripts/chamber.py) ----------
HOUSE_PARTY = {**PARTY, "Indep": "IND", "Nonprtycan": "NP"}  # codes the statewide races don't have: independent, nonparty candidate
house_votes, house_expect = {}, {}
for contest in election.find("{*}ContestCollection"):
    m = re.fullmatch(r"Representative to Congress - District (\d+)", contest.get("Name").strip())
    if not m: continue
    assert contest.get(XSI_TYPE) == "CandidateContest" and contest.get("VotesAllowed") == "1", contest.get("Name")
    num, scope = int(m.group(1)), contest.findtext("{*}JurisdictionalScopeId")
    house_votes[num], house_expect[num] = {}, {}
    for s in contest.findall("{*}BallotSelection"):
        people = [candidates[i.text] for i in s.findall("{*}CandidateId")]
        code = parties[people[0].findtext("{*}PartyId")]
        assert len(people) == 1 and code in HOUSE_PARTY, (contest.get("Name"), "ticket shape or a party with no code here", code)
        k = (" ".join(people[0].findtext("{*}BallotName/{*}LanguageString").split()), HOUSE_PARTY[code])
        assert k not in house_expect[num], (contest.get("Name"), k)
        for v in s.findall(".//{*}VoteCounts"):
            unit, n = v.findtext("{*}GpUnitId"), int(v.get("Count"))
            if unit == scope:
                assert k not in house_expect[num], (contest.get("Name"), k); house_expect[num][k] = n
            else:
                here = house_votes[num].setdefault(row_of[unit], {})  # a KeyError is a unit that's neither the district nor a county
                assert k not in here, (contest.get("Name"), k, unit); here[k] = n
        assert k in house_expect[num], (contest.get("Name"), k, "no district total")
# the official canvass's votes in place of the election-night file's, with each candidate's party from that file
for num in house_votes:
    party_of = {match_key(k[0], k[1] if k[1] in ("DEM", "REP", "L", "W") else "other"): k for k in house_expect[num]}
    votes_now, expect_now = {}, {}
    for n, total, votes in official[f"Representative to Congress - District {num:02d}"]:
        m = WRITE_IN.fullmatch(n)
        k = party_of.pop(canvass_key(n), None) or (m and (m[1], "W"))
        assert k, (num, n, "a candidate the election-night file didn't have who isn't a write-in")
        expect_now[k] = total
        for i, v in enumerate(votes):
            if v: votes_now.setdefault(i, {})[k] = v
    assert not party_of, (num, "election-night candidates missing from the canvass", party_of)
    assert set(votes_now) == set(house_votes[num]), (num, "the counties a district's votes come from changed")
    house_votes[num], house_expect[num] = votes_now, expect_now
house = chamber_race("u-s-house", "U.S. House", "Federal", "Representative to Congress", 15, house_votes, COUNTIES, expect=house_expect)
races.append(house)
print(chamber_summary(house))

link = lambda url, text: f'<a href="{url}" target="_blank" rel="noopener">{text}</a>'
TIGER = ("TIGER/Line&reg; is a registered trademark of the U.S. Census Bureau. This site's land grid is reworked from TIGER/Line&reg; "
         "Shapefiles and isn't a Census Bureau product; the name is used here only to say what the source was.")
out = dict(
    meta=dict(
        election="2026 November General Election (Nov. 3, 2026)",
        resultsSource="Ohio Secretary of State, November 3, 2026 General Official Canvass, Statewide Races Summary (official results)",
        resultsUrl=PORTAL_URL, resultsFile=OFFICIAL_URL,
        resultsUpdated=UPDATED, retrieved=RETRIEVED,
        precincts=precincts,
        ballotsCounted=sum(cast),
        landSource="U.S. Census Bureau, 2020 Census Redistricting Data (P.L. 94-171), county land area (AREALAND)",
        countyRow="counties[i] = [Democratic votes, Republican votes, all other votes, total votes] for meta.counties[i]",
        sources=[
            f"Ohio Secretary of State, {link(PORTAL_URL, 'Past Election Results')}, November 3, 2026 General Official Canvass: {link(OFFICIAL_URL, 'Statewide Races Summary')}, the official results by county, dated {UPDATED}, retrieved {RETRIEVED}. Candidates' parties and terms are from the election-night results file of the Secretary of State's former Ohio Decides site. &copy; 2026 Ohio Secretary of State. All Rights Reserved, per the results site's footer.",
            f"U.S. Census Bureau, {link('https://www.census.gov/programs-surveys/decennial-census/about/rdo/summary-files.html', '2020 Census Redistricting Data')} (P.L. 94-171): county land area and codes, cities, and each block's location and adults, for placing dots within a county; {link('https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html', '2020 TIGER/Line&reg; Shapefiles')}, blocks, for where people were counted. <b>{TIGER}</b>",
            f"U.S. Census Bureau, {link('https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html', 'Cartographic Boundary Files')}, 2017 counties, via {link('https://github.com/topojson/us-atlas', 'us-atlas')} v3.0.1 (counties-10m.json).",
            f"Software: {link('https://threejs.org', 'three.js')} r160, {link('https://github.com/d3/d3-geo', 'd3-geo')} 3.1.1, {link('https://github.com/topojson/topojson-client', 'topojson-client')} 3.1.0.",
        ],
    ),
    counties=counties,
    races=races,
)
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(f"OK: {len(races)} races, {COUNTIES} counties, official canvass dated {UPDATED}, {sum(cast):,} ballots counted; counties match the canvass's totals.")
for r in races:
    d = next(c for c in r["candidates"] if c["party"] == "DEM"); p = next(c for c in r["candidates"] if c["party"] == "REP")
    print(f"  {r['id']:22} {r['label']:45} {d['name']} {d['votes']:,} vs {p['name']} {p['votes']:,}; other {sum(c['votes'] for c in r['candidates']) - d['votes'] - p['votes']:,}; D carried {sum(row[0] > row[1] for row in r['counties'])} counties")
