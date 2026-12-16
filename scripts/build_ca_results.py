"""Build data/ca/results-2026.json: California's Nov. 3, 2026 statewide races, by county. The results adapter for California
(docs/PIPELINE.md, Part 6; record in docs/records/california.md).

Sources, under data/raw/ca/ (not committed):
  sov/NN-<race>.xlsx: the Secretary of State's certified Statement of Vote, one file per statewide race: votes by county
  sov/06-sov-summary.xlsx: its summary, for full names, parties, incumbents (marked *) and statewide totals
  census/ca2020.pl.zip: county codes, names and land area

Maps every statewide contest with exactly one Democrat and one Republican. California's top-two system can put two candidates of one
party in November (Insurance Commissioner had two Democrats), and Superintendent of Public Instruction is nonpartisan; those are left
out and listed. There's no U.S. Senate race in California in 2026.

Until 2026-12-15 this read the results site's feed (scripts/ca_results_save.py), whose last count, of Dec. 3, is the certified one but
for 2 votes for each Democrat in Yolo County.

Stops unless: every race has all 58 counties, matching the Census names; its candidates and parties are the summary's; and each
candidate's counties add up to both files' statewide totals.

Run:  python scripts/build_ca_results.py
"""
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "ca"
OUT = ROOT / "data" / "ca" / "results-2026.json"
SITE_URL = "https://www.sos.ca.gov/elections/prior-elections/statewide-election-results/general-election-november-3-2026/statement-vote"
CERTIFIED = "Dec. 11, 2026"  # the date on the Secretary of State's certificate, sov/19-sov-certificate.pdf
RETRIEVED = "2026-12-15"
SQ_M_PER_SQ_MI = 2_589_988.110336
COUNTIES = 58

# the file: (the summary's race name, our id). Governor first: the race this state opens on.
RACES = {
    "20-gov": ("Governor", "governor"),
    "23-lt-gov": ("Lieutenant Governor", "lieutenant-governor"),
    "26-sos": ("Secretary of State", "secretary-of-state"),
    "29-sco": ("Controller", "controller"),
    "32-treasurer": ("Treasurer", "treasurer"),
    "35-ag": ("Attorney General", "attorney-general"),
}
OTHER_RACES = ["Insurance Commissioner", "Superintendent of Public Instruction"]
PARTY = {"DEM": "DEM", "REP": "REP", "LIB": "L", "GRN": "G", "PF": "PF", "AI": "AI", "NP": "NP"}
SUFFIX = {"SR", "JR", "II", "III", "IV"}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def last_name(name):
    words = [w for w in re.sub(r"\(.*?\)", "", name).split() if w.upper().strip(".,") not in SUFFIX]
    return words[-1].strip(",")


def sheet(name):
    """A workbook's first sheet: one {column letter: text} per row."""
    z = zipfile.ZipFile(RAW / "sov" / f"{name}.xlsx")
    shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(NS + "si")]
    rows = []
    for r in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(NS + "row"):
        row = {}
        for c in r.iter(NS + "c"):
            v = c.find(NS + "v")
            if v is not None: row[re.match(r"[A-Z]+", c.get("r")).group(0)] = shared[int(v.text)] if c.get("t") == "s" else v.text
        rows.append(row)
    return rows


# ---------- counties: code, name and land area from the Census file ----------
counties = []
with zipfile.ZipFile(RAW / "census" / "ca2020.pl.zip").open("cageo2020.pl") as f:
    for line in io.TextIOWrapper(f, encoding="latin-1"):
        r = line.rstrip("\n").split("|")
        if r[2] == "050" and r[3] == "00" and r[4] == "00":
            counties.append(dict(fips=r[8].split("US")[1], name=r[86].removesuffix(" County"), landSqMi=round(float(r[-13]) / SQ_M_PER_SQ_MI, 3)))
counties.sort(key=lambda c: c["fips"])
assert len(counties) == COUNTIES, len(counties)
index = {c["name"]: i for i, c in enumerate(counties)}

# ---------- the summary: each statewide race's candidates, in the first three columns ----------
summary, office = {}, None
for row in sheet("06-sov-summary"):
    text = (row.get("A") or "").strip()
    if not text: office = None; continue
    if row.get("B") == "Votes": office = text; summary[office] = []; continue
    m = re.fullmatch(r"(.+?)(\*?), ([A-Z]+)", text)
    if office and m: summary[office].append((m[1], m[3], int(row["B"]), bool(m[2])))

races = []
for file, (office, rid) in RACES.items():
    cands = summary[office]
    parties = [p for _, p, _, _ in cands]
    assert parties.count("DEM") == 1 and parties.count("REP") == 1, (office, parties)
    rows = sheet(file)
    cols = sorted(rows[0])
    here = [(re.sub(r"\s+", " ", rows[0][c]).strip().rstrip("*"), rows[1][c].strip()) for c in cols]  # * marks an incumbent
    assert sorted(here) == sorted((n, p) for n, p, _, _ in cands), (office, here, "candidates differ from the summary's")
    table, totals = [None] * COUNTIES, None
    for row in rows[2:]:
        name = (row.get("A") or "").strip()
        if not name or name == "Percent": continue
        votes = [int(row[c]) for c in cols]
        if name == "State Totals": totals = votes; continue
        assert totals is None and table[index[name]] is None, (office, name)
        out = table[index[name]] = [0, 0, 0, sum(votes)]
        for (_, party), v in zip(here, votes): out[{"DEM": 0, "REP": 1}.get(party, 2)] += v
    assert all(table), (office, "a county is missing")
    by_name = {n: v for (n, _), v in zip(here, totals)}
    assert all(by_name[n] == v for n, _, v, _ in cands), (office, "totals differ from the summary's")
    assert [sum(r[k] for r in table) for k in (0, 1)] == [next(v for _, p, v, _ in cands if p == q) for q in ("DEM", "REP")], office
    assert sum(r[3] for r in table) == sum(totals), (office, "counties don't add up to the statewide totals")
    cs = [dict(name=n, last=last_name(n), party=PARTY[party], incumbent=inc, votes=v) for n, party, v, inc in sorted(cands, key=lambda t: -t[2])]
    races.append(dict(id=rid, office=office, label=office, group="Statewide", candidates=cs, counties=table))

left_out = [(o, summary[o]) for o in OTHER_RACES]
for office, c in left_out:
    parties = [p for _, p, _, _ in c]
    assert len(c) == 2 and (parties.count("DEM") != 1 or parties.count("REP") != 1), (office, "now a Democrat against a Republican: map it")
for row in races[0]["counties"]:
    assert row[3] >= 10, "a county with under 10 Governor votes"

link = lambda url, text: f'<a href="{url}" target="_blank" rel="noopener">{text}</a>'
word = {"DEM": "Democrat", "REP": "Republican", "NP": "nonpartisan"}
left_text = "; ".join(f"{office}, " + " and ".join(f"{n} ({word.get(p, p)})" for n, p, _, _ in sorted(c, key=lambda t: -t[2])) for office, c in left_out)
out = dict(
    meta=dict(
        election="2026 General Election (Nov. 3, 2026)",
        resultsSource="California Secretary of State, Statement of Vote, Nov. 3, 2026 General Election (certified Dec. 11, 2026)",
        resultsUrl=SITE_URL,
        resultsUpdated=CERTIFIED, retrieved=RETRIEVED,
        reporting=dict(counties=COUNTIES, countiesReporting=COUNTIES),
        landSource="U.S. Census Bureau, 2020 Census Redistricting Data (P.L. 94-171), county land area (AREALAND)",
        countyRow="counties[i] = [Democratic votes, Republican votes, all other votes, total votes] for meta.counties[i]",
        sources=[
            f"California Secretary of State, {link(SITE_URL, 'Statement of Vote')}, Nov. 3, 2026 general election: the certified results by county, {CERTIFIED}, retrieved {RETRIEVED}. The State of California's {link('https://www.ca.gov/use/', 'Conditions of Use')} say information on its websites is, unless otherwise indicated, in the public domain.",
            f"Left out, because they aren't a Democrat against a Republican: {left_text}. There's no U.S. Senate race in California in 2026. Ballot measures, and races not on the ballot statewide, aren't here either.",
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
print("left out:", [o for o, _ in left_out])
print(f"OK: {len(races)} races on {COUNTIES} counties; certified {CERTIFIED}, retrieved {RETRIEVED}.")
for r in races:
    d = next(c for c in r["candidates"] if c["party"] == "DEM"); p = next(c for c in r["candidates"] if c["party"] == "REP")
    print(f"  {r['id']:20} {d['name']} {d['votes']:,} vs {p['name']} {p['votes']:,}; total {sum(row[3] for row in r['counties']):,}; D carried {sum(row[0] > row[1] for row in r['counties'])} counties")
print("fewest Governor votes:", min((row[3], counties[i]["name"]) for i, row in enumerate(races[0]["counties"])))
