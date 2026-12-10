"""Build data/nj/results-2026.json: New Jersey's Nov. 3, 2026 U.S. Senate and U.S. House races by county, from the Division of
Elections' official results. The results adapter for New Jersey (docs/PIPELINE.md, Part 6; record in docs/records/new-jersey.md).

Sources, under data/raw/nj/ (not committed):
  results/2026-official-general-results-us-senate.pdf: New Jersey Division of Elections, "Official List, Candidates for US Senate",
    dated 12/02/2026: each candidate's votes in each of the 21 counties, and the total
  results/2026-official-general-results-us-house.pdf: the same for the House of Representatives, district by district, with each
    district's counties and its total
  results/2026-official-general-voter-turnout.pdf: each county's ballots cast and election districts
  results/saved-at.txt: when they were saved (UTC). The .txt files beside them are pdftotext -raw output, which this script reads.
  census/nj2020.pl.zip: county codes, names and land area

New Jersey recognizes two political parties; other candidates file by petition with a slogan of up to three words, which can
differ from county to county. Here a slogan of "Green Party" is shown as Green, and every other one as an independent.
Write-in votes aren't in these lists, so they aren't counted here.

Stops unless: the 21 counties match the Census names; each candidate's counties add up to their total, and each district's
candidates to its total; the parties' candidate counts match the list's own "Candidate Totals for Party"; each race's winner
is the one marked (w); every county's U.S. Senate votes are no more than its ballots cast; one Democrat and one Republican in
the Senate race.

Run:  python scripts/build_nj_results.py   (then python scripts/build_precincts.py nj, python scripts/build_districts.py nj)
"""
import io
import json
import re
import subprocess
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

from chamber import chamber_race, summary

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "nj"
RES = RAW / "results"
OUT = ROOT / "data" / "nj" / "results-2026.json"
PAGE_URL = "https://www.nj.gov/state/elections/election-information-2026.shtml"
PDF_URL = "https://www.nj.gov/state/elections/assets/pdf/election-results/2026/"
SENATE, HOUSE, TURNOUT = (f"2026-official-general-{n}.pdf" for n in ("results-us-senate", "results-us-house", "voter-turnout"))
SQ_M_PER_SQ_MI = 2_589_988.110336
SUFFIX = {"SR", "JR", "JR.", "SR.", "II", "III", "IV"}
ORDINAL = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth"]
PARTY = {"Democratic": "DEM", "Republican": "REP", "Green Party": "GRE"}  # every other slogan: IND
COUNTIES = ["ATLANTIC","BERGEN","BURLINGTON","CAMDEN","CAPE MAY","CUMBERLAND","ESSEX","GLOUCESTER","HUDSON","HUNTERDON","MERCER","MIDDLESEX","MONMOUTH","MORRIS","OCEAN","PASSAIC","SALEM","SOMERSET","SUSSEX","UNION","WARREN"]
SKIP = re.compile(r"^(Page \d+ of \d+|Tally|Slogan|County|Party|Name Address|Candidates for .*|For GENERAL ELECTION .*|\d\d/\d\d/\d{4}( Official List)?|Official List|\d\d/\d\d/\d{4} Page \d+ of \d+)$")
def parse(pdf):
    """The official list's candidates, district by district ("STATE" for a statewide race): name, (w), *, slogan, total, counties."""
    txt = RES / pdf.replace(".pdf", ".txt")
    if not txt.exists(): subprocess.run(["pdftotext", "-raw", str(RES / pdf), str(txt)], check=True)
    lines = [l.strip() for l in txt.read_text(encoding="utf-8").splitlines() if l.strip()]
    i = lines.index("Candidate Totals for Party") if "Candidate Totals for Party" in lines else None
    body, tail = lines[:i], lines[i+1:]
    labels = {}
    for l in tail[:tail.index(next(x for x in tail if x.startswith("Total Candidates")))]:
        m = re.match(r"^(.*\S) (\d+)$", l)
        if m and not l.startswith("Total Candidates"): labels[m.group(1)] = int(m.group(2))
    dists, cur, buf, pending = {}, None, [], None
    k = 0
    while k < len(body):
        l = body[k]
        m = re.match(r"^(\w+) Congressional District:", l)
        if m:
            while not body[k].endswith("Counties"): k += 1
            cur = m.group(1); dists.setdefault(cur, {"cands": [], "total": None}); k += 1; continue
        if cur is None: cur = "STATE"; dists.setdefault(cur, {"cands": [], "total": None})
        if SKIP.match(l): k += 1; continue
        m = re.match(r"^Total ([\d,]+)$", l)
        if m:
            dists[cur]["cands"].append((buf, int(m.group(1).replace(",", "")))); buf = []; k += 1; continue
        if re.match(r"^[\d,]+$", l) and k + 1 < len(body) and body[k+1] == "Total":
            dists[cur]["total"] = int(l.replace(",", "")); k += 2; continue
        buf.append(l); k += 1
    out = {}
    for d, v in dists.items():
        cl = []
        for b, total in v["cands"]:
            lab = [x for x in b if x in labels]
            assert len(lab) == 1, (d, b)
            lab = lab[0]
            first = b[0]
            m = re.match(r"^(.+?)( \(w\))?( \*)? (?=\d|P\.O\.)", first)
            assert m, (d, first)
            text = " ".join(b[b.index(lab) + 1:])
            alt = "|".join(COUNTIES)
            rows, slogans = {}, set()
            pos = 0
            for mm in re.finditer(r"(" + alt + r") (.*?) ?([\d,]+)(?= (?:" + alt + r") |$)", text):
                assert mm.start() == pos, (d, text[pos:mm.start()]); pos = mm.end() + 1
                assert mm.group(1) not in rows, (d, mm.group(1)); rows[mm.group(1)] = int(mm.group(3).replace(",", "")); slogans.add(mm.group(2))
            assert pos >= len(text), (d, text[pos:])
            assert sum(rows.values()) == total, (d, m.group(1), rows, total)
            cl.append(dict(name=m.group(1), won=bool(m.group(2)), inc=bool(m.group(3)), label=lab, slogans=sorted(slogans), total=total, counties=rows))
        if v["total"] is not None: assert sum(c["total"] for c in cl) == v["total"], (d, v["total"])
        out[d] = dict(cands=cl, total=v["total"])
    n = sum(len(v["cands"]) for v in out.values())
    assert n == sum(labels.values()), (n, labels)
    return out, labels


NAME_FIX = {"LAMONICA": "LaMonica"}  # LaMonica McIver: https://mciver.house.gov


def nice(name):
    """CHRISTOPHER H. SMITH -> Christopher H. Smith; LAMONICA R. MCIVER -> LaMonica R. McIver; O'TOOLE -> O'Toole"""
    out = []
    for w in name.split():
        if w in NAME_FIX: out.append(NAME_FIX[w]); continue
        if w in SUFFIX: out.append(w.title() if w.startswith(("JR", "SR")) else w); continue
        t = re.sub(r"[A-Z]+", lambda m: m.group(0)[0] + m.group(0)[1:].lower(), w)
        out.append(re.sub(r"^(Mc)([a-z])", lambda m: m.group(1) + m.group(2).upper(), t))
    return " ".join(out)


def last_name(name):
    return next(w for w in reversed(name.split()) if w.upper().strip(".,") not in SUFFIX).strip(",")


# ---------- counties: code, name and land area from the Census file ----------
counties = []
with zipfile.ZipFile(RAW / "census" / "nj2020.pl.zip").open("njgeo2020.pl") as f:
    for line in io.TextIOWrapper(f, encoding="latin-1"):
        r = line.rstrip("\n").split("|")
        if r[2] == "050" and r[3] == "00" and r[4] == "00":
            counties.append(dict(fips=r[8].split("US")[1], name=r[86].removesuffix(" County"), landSqMi=round(float(r[-13]) / SQ_M_PER_SQ_MI, 3)))
counties.sort(key=lambda c: c["fips"])
assert [c["name"].upper() for c in counties] == sorted(COUNTIES), [c["name"] for c in counties]
row = {c["name"].upper(): i for i, c in enumerate(counties)}
N = len(counties)

# ---------- turnout: ballots cast and election districts, by county ----------
turnout = (RES / TURNOUT.replace(".pdf", ".txt"))
if not turnout.exists(): subprocess.run(["pdftotext", "-raw", str(RES / TURNOUT), str(turnout)], check=True)
cast, eds = {}, {}
for l in turnout.read_text(encoding="utf-8").splitlines():
    m = re.match(r"^([A-Za-z ]+?) ([\d,]+) ([\d,]+) ([\d,]+) (\d+)% ([\d,]+)$", l.strip())
    if m:
        k = m.group(1).upper()
        cast[k], eds[k] = int(m.group(3).replace(",", "")), int(m.group(6).replace(",", ""))
total_cast, total_eds = cast.pop("TOTAL"), eds.pop("TOTAL")
assert set(cast) == set(row) and sum(cast.values()) == total_cast and sum(eds.values()) == total_eds, (cast, total_cast)

party = lambda c: PARTY.get(c["label"], "IND")


def check_winner(cands, where):
    top = max(cands, key=lambda c: c["total"])
    assert [c for c in cands if c["won"]] == [top], (where, "the winner marked (w) isn't the top vote-getter")


# ---------- U.S. Senate ----------
sen, sen_labels = parse(SENATE)
assert list(sen) == ["STATE"]
cands = sen["STATE"]["cands"]
check_winner(cands, "U.S. Senate")
tab = [[0, 0, 0, 0] for _ in counties]
cl = []
for c in cands:
    assert set(c["counties"]) == set(row), (c["name"], "not in every county")
    p = party(c)
    for k, v in c["counties"].items():
        t = tab[row[k]]
        t[{"DEM": 0, "REP": 1}.get(p, 2)] += v
        t[3] += v
    n = nice(c["name"])
    cl.append(dict(name=n, last=last_name(n), party=p, incumbent=c["inc"], votes=c["total"]))
assert [c["party"] for c in cl].count("DEM") == 1 and [c["party"] for c in cl].count("REP") == 1
cl.sort(key=lambda c: -c["votes"])
for k, i in row.items():
    assert tab[i][3] <= cast[k], (k, "more Senate votes than ballots cast")
races = [dict(id="u-s-senate", office="U.S. Senator", label="U.S. Senate", group="Federal", candidates=cl, counties=tab)]

# ---------- U.S. House ----------
house, _ = parse(HOUSE)
assert not house.pop("STATE", {"cands": []})["cands"], "candidates before the first district"
assert list(house) == ORDINAL, list(house)
votes, expect, incumbents = {}, {}, set()
for num, name in enumerate(ORDINAL, 1):
    d = house[name]
    check_winner(d["cands"], f"district {num}")
    votes[num], expect[num] = {}, {}
    for c in d["cands"]:
        key = (nice(c["name"]), party(c))
        if c["inc"]: incumbents.add(key)
        expect[num][key] = c["total"]
        for k, v in c["counties"].items():
            votes[num].setdefault(row[k], {})[key] = v
races.append(chamber_race("u-s-house", "U.S. House", "Federal", "U.S. Representative", len(ORDINAL), votes, N, incumbents, expect))

# ---------- dates ----------
dated = re.search(r"(?m)^(\d\d)/(\d\d)/(\d{4})(?: Official List)?$", (RES / SENATE.replace(".pdf", ".txt")).read_text(encoding="utf-8")).groups()
listed = datetime(int(dated[2]), int(dated[0]), int(dated[1]))
UPDATED = f"{listed:%b}. {listed.day}, {listed.year}"
saved = datetime.fromisoformat((RES / "saved-at.txt").read_text().split()[0].replace("Z", "+00:00"))
RETRIEVED = (saved - timedelta(hours=6)).date().isoformat()  # Central

link = lambda url, text: f'<a href="{url}" target="_blank" rel="noopener">{text}</a>'
out = dict(
    meta=dict(
        election="2026 General Election (Nov. 3, 2026)",
        resultsSource="New Jersey Division of Elections, 2026 Official General Election Results (official results)",
        resultsUrl=PAGE_URL,
        resultsUpdated=UPDATED, retrieved=RETRIEVED,
        ballotsCast=total_cast,
        reporting=dict(counties=N, countiesReporting=N, precincts=total_eds, precinctsReporting=total_eds),
        landSource="U.S. Census Bureau, 2020 Census Redistricting Data (P.L. 94-171), county land area (AREALAND)",
        countyRow="counties[i] = [Democratic votes, Republican votes, all other votes, total votes] for meta.counties[i]",
        sources=[
            f"New Jersey Division of Elections, {link(PAGE_URL, '2026 election information')}: the official lists of candidates and their votes by county for {link(PDF_URL + SENATE, 'U.S. Senate')} and the {link(PDF_URL + HOUSE, 'House of Representatives')}, dated {UPDATED}, and {link(PDF_URL + TURNOUT, 'ballots cast')} in each county's {total_eds:,} election districts; retrieved {RETRIEVED}.",
            "Every candidate's counties add up to the total the lists give, and each district's candidates to its total. New Jersey candidates outside the two parties run under a slogan, which can differ by county; here \"Green Party\" is shown as Green and every other slogan as an independent. Write-in votes aren't in the lists and aren't counted here. Governor and the Legislature weren't on the 2026 ballot; county and local races aren't here.",
            f"U.S. Census Bureau, {link('https://www.census.gov/programs-surveys/decennial-census/about/rdo/summary-files.html', '2020 Census Redistricting Data')} (P.L. 94-171): county land area and codes, cities, and each block's location and adults, for placing dots within a county.",
            f"U.S. Census Bureau, {link('https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html', '2020 TIGER/Line&reg; Shapefiles')}, tabulation blocks: where people were counted, for keeping dots off empty land. TIGER/Line&reg; is a registered trademark of the Census Bureau; the land grid here isn't a Census Bureau product.",
            f"U.S. Census Bureau, {link('https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html', 'Cartographic Boundary Files')}, 2017 counties, via {link('https://github.com/topojson/us-atlas', 'us-atlas')} v3.0.1 (counties-10m.json), and 2024 congressional districts (119th Congress), for the By district view.",
            f"Software: {link('https://threejs.org', 'three.js')} r160, {link('https://github.com/d3/d3-geo', 'd3-geo')} 3.1.1, {link('https://github.com/topojson/topojson-client', 'topojson-client')} 3.1.0.",
        ],
    ),
    counties=counties,
    races=races,
)
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
r = races[0]
print("  u-s-senate  " + ", ".join(f"{c['name']} ({c['party']}{', inc.' if c['incumbent'] else ''}) {c['votes']:,}" for c in r["candidates"])
      + f"; D carried {sum(x[0] > x[1] for x in r['counties'])} of {N}")
print(summary(races[1]))
print(f"OK: U.S. Senate and {len(ORDINAL)} U.S. House districts on {N} counties, {total_eds:,} election districts, "
      f"{total_cast:,} ballots cast, official list of {UPDATED}")
