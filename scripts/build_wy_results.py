"""Build data/wy/results-2026.json: Wyoming's Nov. 3, 2026 U.S. Senate, U.S. House, Governor, Secretary of State and
Superintendent of Public Instruction races by county. The results adapter for Wyoming (docs/PIPELINE.md, Part 6; record in
docs/records/wyoming.md).

Source, under data/raw/wy/ (not committed):
  results/wy26.parquet: MIT Election Data and Science Lab (MEDSL), "Precinct-Level Returns 2026 by Individual State",
    doi:10.7910/DVN/MZDYO0, version 7.0, Harvard Dataverse file 14503124, License: CC0 1.0. One row per option per precinct,
    every row mode TOTAL. MEDSL's README gives its source as the Wyoming Secretary of State's 2026 General Election results
    page, which calls them official, and says Wyoming was added on 2026-12-01.
  results/saved-at.txt: when it was saved (UTC) and from where
  state/2026_General_Statewide_Candidates_Summary.pdf: the Secretary of State's "Statewide Candidates Official Summary",
    every statewide race by county, for the check only (its .txt beside it is pdftotext -table output, which this script
    writes if missing and reads); state/saved-at.txt and summary.headers.txt: when and how it was saved
  census/wy2020.pl.zip: county codes, names and land area

Wyoming's own site terms limit reuse (docs/PIPELINE.md, Part 8), so these results come from MEDSL's public-domain release, by
the owner's choice of 2026-12-09; docs/records/wyoming.md has the reading.

Write-ins count as other votes, as one "Write-ins" line; undervotes and overvotes aren't counted. Wyoming's Auditor and Treasurer
races had a Republican only, and the court retentions and Proposition One aren't candidate races, so they aren't here.

Stops unless: the file holds Wyoming's 2026 general election only, every row a precinct total; the 23 counties match the Census
names and codes; every precinct reports every race; in each precinct, all five races add up to the same number of
ballots once undervotes and overvotes are counted; one Democrat and one Republican per race; the winner has a majority; and
the statewide totals match EXPECT, the figures read from the file on 2026-12-10; and every county's figure for every
candidate, write-ins, overvotes and undervotes, and the totals, match the state's official summary exactly.

Run:  python -P scripts/build_wy_results.py   (needs pyarrow to read the file)
"""
import io
import json
import re
import subprocess
import zipfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "wy"
OUT = ROOT / "data" / "wy" / "results-2026.json"
DOI_URL = "https://doi.org/10.7910/DVN/MZDYO0"
README_URL = "https://github.com/MEDSL/2026-elections-official"
STATE_URL = "https://sos.wyo.gov/Elections/Docs/2026/2026GeneralResults.aspx"
UPDATED = "Dec. 1, 2026"  # the date MEDSL's README gives for adding Wyoming
SQ_M_PER_SQ_MI = 2_589_988.110336
COUNTIES = 23
PARTY = {"DEMOCRAT": "DEM", "REPUBLICAN": "REP", "LIBERTARIAN": "LIB", "CONSTITUTION": "CON"}  # from party_detailed
SUFFIX = {"SR", "JR", "II", "III", "IV"}
# file office -> id, label, group, office title; the order Wyoming's ballot lists them
RACES = {
    "US SENATE": ("u-s-senate", "U.S. Senate", "Federal", "United States Senator"),
    "US HOUSE": ("u-s-house", "U.S. House", "Federal", "United States Representative"),
    "GOVERNOR": ("governor", "Governor", "Statewide", "Governor"),
    "SECRETARY OF STATE": ("secretary-of-state", "Secretary of State", "Statewide", "Secretary of State"),
    "SUPERINTENDENT OF PUBLIC INSTRUCTION": ("superintendent", "Superintendent of Public Instruction", "Statewide",
                                             "Superintendent of Public Instruction"),
}
NOT_VOTES = {"UNDERVOTES", "OVERVOTES"}
# Every race's statewide totals, as read from the file on 2026-12-10 (candidates, then write-ins). A new version of the file
# that changes any of them stops the build, so the record and the page get checked again.
EXPECT = {
    "US SENATE": {"HARRIET HAGEMAN": 122174, "JAMES BYRD": 65105, "WRITE-IN": 1039},
    "US HOUSE": {"CHUCK GRAY": 99906, "LISA KINNEY": 61689, "SHAWN JOHNSON": 13667, "JEFFREY HAGGIT": 7961, "WRITE-IN": 1031},
    "GOVERNOR": {"ERIC BARLOW": 128496, "REBECCA BEXTEL": 31444, "KENNETH R CASNER": 27472, "WRITE-IN": 1212},
    "SECRETARY OF STATE": {"ROBERT SHORT": 124940, "BRYAN MCCARTY": 43877, "TAMARA TRUJILLO": 15507, "WRITE-IN": 452},
    "SUPERINTENDENT OF PUBLIC INSTRUCTION": {"STEVE HARSHMAN": 136763, "ANA CORDOVA": 45322, "WRITE-IN": 1649},
}
BALLOTS = 191_713  # each of the five races' options, undervotes and overvotes add up to this, in the file


def nice(name):
    """HARRIET HAGEMAN -> Harriet Hageman; BRYAN MCCARTY -> Bryan McCarty; KENNETH R CASNER -> Kenneth R. Casner (MEDSL's
    codebook drops the period after a middle initial)"""
    out = []
    for w in name.split():
        t = w if w in SUFFIX else "-".join(p[:1] + p[1:].lower() for p in w.split("-"))
        t = t + "." if len(t) == 1 and out else t
        out.append(re.sub(r"^(Mc)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t))
    return " ".join(out)


rows = pq.read_table(RAW / "results" / "wy26.parquet").to_pylist()
assert {(r["state_po"], r["year"], r["stage"], r["date"], r["mode"]) for r in rows} == {
    ("WY", "2026", "GEN", "2026-11-03", "TOTAL")}, "not one file of Wyoming's 2026 general election totals"
assert {r["special"] for r in rows if r["office"] in RACES} == {"FALSE"}  # one State Senate seat was a special election

# ---------- counties: code, name and land area from the Census file ----------
counties = []
with zipfile.ZipFile(RAW / "census" / "wy2020.pl.zip").open("wygeo2020.pl") as f:
    for line in io.TextIOWrapper(f, encoding="latin-1"):
        r = line.rstrip("\n").split("|")
        if r[2] == "050" and r[3] == "00" and r[4] == "00":
            counties.append(dict(fips=r[8].split("US")[1], name=r[86].removesuffix(" County"), landSqMi=round(float(r[-13]) / SQ_M_PER_SQ_MI, 3)))
counties.sort(key=lambda c: c["fips"])
assert len(counties) == COUNTIES
index = {c["fips"]: i for i, c in enumerate(counties)}
assert {(r["county_fips"], r["county_name"]) for r in rows} == {(c["fips"], c["name"].upper()) for c in counties}, "county names or codes differ"

# ---------- every precinct, all five races, the same ballots (see ODD) ----------
precincts = {(r["county_fips"], r["precinct"]) for r in rows}
ballots = defaultdict(lambda: defaultdict(int))  # precinct -> office -> options + undervotes + overvotes
for r in rows:
    if r["office"] in RACES:
        ballots[(r["county_fips"], r["precinct"])][r["office"]] += int(r["votes"])
# The one exception: in Sheridan County (033), the Secretary of State race has one ballot fewer in precinct 12-1 and one more
# in 13-1 than the other four races, as if one ballot was tallied in the next precinct for that race; statewide it evens out.
ODD = {("033", "12-1"): -1, ("033", "13-1"): +1}
for p in precincts:
    assert set(RACES) == set(ballots[p]), (p, "doesn't report every race")
    b = dict(ballots[p])
    b["SECRETARY OF STATE"] -= ODD.get((p[0][2:], p[1]), 0)
    assert len(set(b.values())) == 1, (p, "races add up to different numbers of ballots", dict(ballots[p]))
for office in RACES:
    assert sum(b[office] for b in ballots.values()) == BALLOTS, (office, "ballots")

# ---------- races ----------
races = []
for office, (rid, label, group, title) in RACES.items():
    sel = [r for r in rows if r["office"] == office and r["candidate"] not in NOT_VOTES]
    assert {r["district"] for r in sel} == {"AT-LARGE" if office == "US HOUSE" else "STATEWIDE"}
    tab = [[0, 0, 0, 0] for _ in counties]
    votes, party = defaultdict(int), {}
    for r in sel:
        n, v = r["candidate"], int(r["votes"])
        p = "W" if r["writein"] == "TRUE" else PARTY[r["party_detailed"]]
        assert (n == "WRITE-IN") == (p == "W"), (office, n)
        assert party.setdefault(n, p) == p, (office, n, "two parties")
        votes[n] += v
        row = tab[index[r["county_fips"]]]
        row[{"DEM": 0, "REP": 1}.get(p, 2)] += v
        row[3] += v
    assert dict(votes) == EXPECT[office], (office, "statewide totals changed", dict(votes))
    cl = [dict(name="Write-ins" if p == "W" else nice(n), last="Write-ins" if p == "W" else nice(n).split()[-1],
               party=p, incumbent=False, votes=votes[n]) for n, p in party.items()]
    parties = [c["party"] for c in cl]
    assert parties.count("DEM") == 1 and parties.count("REP") == 1, (office, parties)
    cl.sort(key=lambda c: (c["party"] == "W", -c["votes"]))
    total = sum(r[3] for r in tab)
    assert total == sum(votes.values()) and 2 * cl[0]["votes"] > total, (office, "no majority")
    races.append(dict(id=rid, office=title, label=label, group=group, candidates=cl, counties=tab))
# ---------- the state's own official summary, county by county ----------
SUMMARY = RAW / "state" / "2026_General_Statewide_Candidates_Summary.pdf"
STATE_PDF_URL = "https://sos.wyo.gov/Elections/Docs/2026/Results/General/2026_General_Statewide_Candidates_Summary.pdf"
COLUMNS = {  # the summary's columns, left to right, as MEDSL names them
    "US SENATE": ["HARRIET HAGEMAN", "JAMES BYRD"],
    "US HOUSE": ["CHUCK GRAY", "LISA KINNEY", "SHAWN JOHNSON", "JEFFREY HAGGIT"],
    "GOVERNOR": ["ERIC BARLOW", "KENNETH R CASNER", "REBECCA BEXTEL"],
    "SECRETARY OF STATE": ["ROBERT SHORT", "BRYAN MCCARTY", "TAMARA TRUJILLO"],
    "SUPERINTENDENT OF PUBLIC INSTRUCTION": ["STEVE HARSHMAN", "ANA CORDOVA"],
}
txt = SUMMARY.with_suffix(".txt")
if not txt.exists(): subprocess.run(["pdftotext", "-table", str(SUMMARY), str(txt)], check=True, timeout=120)
titles = {RACES[o][3]: o for o in RACES} | {"State Auditor": None, "State Treasurer": None}
names = {c["name"]: c["fips"] for c in counties} | {"Total": "total"}
state, office = defaultdict(dict), None  # office -> county code or "total" -> figures
for line in txt.read_text(encoding="utf-8", errors="replace").splitlines():
    s = " ".join(line.split())
    if s in titles: office = titles[s]; continue
    m = re.match(r"^([A-Za-z ]+?) ([\d,]+(?: [\d,]+)*)$", s)
    if office and m and m.group(1) in names:
        state[office][names[m.group(1)]] = [int(x.replace(",", "")) for x in m.group(2).split()]
assert set(state) == set(RACES), ("races missing from the summary", set(RACES) - set(state))
for office, cols in COLUMNS.items():
    cols = cols + ["WRITE-IN", "OVERVOTES", "UNDERVOTES"]
    medsl = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r["office"] == office:
            medsl[r["county_fips"]][r["candidate"]] += int(r["votes"]); medsl["total"][r["candidate"]] += int(r["votes"])
    assert set(state[office]) == set(names.values()), (office, "counties missing from the summary", set(names.values()) - set(state[office]))
    for code, figs in state[office].items():
        assert figs == [medsl[code][c] for c in cols], (office, code, "the state's summary", figs, "MEDSL", [medsl[code][c] for c in cols])
print(f"  matches the state's official summary for every county, candidate, write-ins, overvotes and undervotes")

# none of the five offices had its holder on the ballot: Sen. Lummis and Gov. Gordon didn't run, Rep. Hageman ran for the
# Senate, and Secretary of State Gray for the House, so every candidate has incumbent=False

saved = datetime.fromisoformat((RAW / "results" / "saved-at.txt").read_text().split()[0].replace("Z", "+00:00"))
RETRIEVED = (saved - timedelta(hours=7)).date().isoformat()  # Mountain

link = lambda url, text: f'<a href="{url}" target="_blank" rel="noopener">{text}</a>'
out = dict(
    meta=dict(
        election="2026 General Election (Nov. 3, 2026)",
        resultsSource="MIT Election Data and Science Lab, Precinct-Level Returns 2026 (CC0), from the Wyoming Secretary of State's official results",
        resultsUrl=DOI_URL,
        resultsUpdated=UPDATED, retrieved=RETRIEVED,
        reporting=dict(counties=COUNTIES, countiesReporting=COUNTIES, precincts=len(precincts), precinctsReporting=len(precincts)),
        landSource="U.S. Census Bureau, 2020 Census Redistricting Data (P.L. 94-171), county land area (AREALAND)",
        countyRow="counties[i] = [Democratic votes, Republican votes, all other votes, total votes] for meta.counties[i]",
        sources=[
            f"MIT Election Data and Science Lab, {link(DOI_URL, 'Precinct-Level Returns 2026 by Individual State')}, Harvard Dataverse, version 7.0 (License: CC0 1.0, public domain): Wyoming's {len(precincts)} precincts, added Dec. 1, 2026, retrieved {RETRIEVED}, added up by county here.",
            f"MEDSL's {link(README_URL, 'documentation')} gives its source as the Wyoming Secretary of State's {link(STATE_URL, '2026 official general election results')}. Write-ins count as other votes; undervotes and overvotes aren't counted. The Auditor and Treasurer races had a Republican only and aren't shown.",
            f"Wyoming Secretary of State, {link(STATE_PDF_URL, 'Statewide Candidates Official Summary')}: every county's figures in the Election Lab's file match it exactly, for every candidate, write-ins, overvotes and undervotes.",
            f"U.S. Census Bureau, {link('https://www.census.gov/programs-surveys/decennial-census/about/rdo/summary-files.html', '2020 Census Redistricting Data')} (P.L. 94-171): county land area and codes, cities, and each block's location and adults, for placing dots within a county.",
            f"U.S. Census Bureau, {link('https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html', '2020 TIGER/Line&reg; Shapefiles')}, tabulation blocks: where people were counted, for keeping dots off empty land. TIGER/Line&reg; is a registered trademark of the Census Bureau; the land grid here isn't a Census Bureau product.",
            f"U.S. Census Bureau, {link('https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html', 'Cartographic Boundary Files')}, 2017 counties, via {link('https://github.com/topojson/us-atlas', 'us-atlas')} v3.0.1 (counties-10m.json).",
            f"Software: {link('https://threejs.org', 'three.js')} r160, {link('https://github.com/d3/d3-geo', 'd3-geo')} 3.1.1, {link('https://github.com/topojson/topojson-client', 'topojson-client')} 3.1.0.",
        ],
    ),
    counties=counties,
    races=races,
)
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
for r in races:
    print(f"  {r['id']:18} " + ", ".join(f"{c['name']} ({c['party']}) {c['votes']:,}" for c in r["candidates"])
          + f"; D carried {sum(x[0] > x[1] for x in r['counties'])} of {COUNTIES}")
print(f"OK: {len(races)} races on {COUNTIES} counties, {len(precincts)} precincts, {BALLOTS:,} ballots; MEDSL as of {UPDATED}")
