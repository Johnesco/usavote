"""Build data/ks/results-2026.json: Kansas's Nov. 3, 2026 statewide races, by county, official results; and its precinct votes, for
build_precincts.py. The results adapter for Kansas (docs/PIPELINE.md, Part 6; record in docs/records/kansas.md).

Sources, under data/raw/ks/ (not committed):
  sos/2026-General-Election-*-Precinct-Level-Results.xlsx: the Secretary of State's official precinct results, one workbook per race.
    The first sheet has 101 counties, one row per precinct and candidate. Johnson, Sedgwick, Shawnee and Wyandotte have a sheet each,
    one row per precinct, with the county's totals at the bottom. In Johnson and Shawnee, the votes of very small precincts are
    redacted (K.S.A. 25-2701(a)(2)); the county's totals still count them.
  census/ks2020.pl.zip: land area and county codes, from the 2020 Census redistricting file's county records.
  shapes/ks_2024g.zip and sos/2024-*: checked here, because build_precincts.py ks relies on them (below).

Maps every statewide race with exactly one Democrat and one Republican; third parties go in "other".

Also writes data/raw/ks/derived/precinct-votes.json (not committed): 2026 votes on IKE Lab's 2024 precinct outlines, matched by
scripts/ks_crosswalk.py: { races, units: [{ fips, name, outlines, votes: [[dem, rep, other] per race], est }] }.

Stops unless, for every race: all 105 counties are there; candidates are the ones expected, whatever their order on a sheet; the same
precincts are listed, and the same ones redacted, as in the other races; each county's precincts add up to its totals row (or to no
more than it, where some are redacted); and every candidate's counties add up to the official statewide total (OFFICIAL_2026), but for one known vote in five races (ONE_OVER).

Also stops unless IKE Lab's 2024 President votes match the Secretary of State's official figures, candidate by candidate, in every
county and statewide; 2024-Presidential-Results.xlsx for counties, the official totals PDF (read by hand, OFFICIAL_2024) statewide.

Run:  python scripts/build_ks_results.py
"""
import io
import json
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from ks_crosswalk import COMBINE, match

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "ks"
OUT = ROOT / "data" / "ks" / "results-2026.json"
DERIVED = RAW / "derived" / "precinct-votes.json"
PAGE = "https://sos.ks.gov/elections/election-results.html"
SOS_2026 = "https://sos.ks.gov/elections/26elec/2026-General-Election-Official-Vote-Totals.pdf"
IKE_PAGE = "https://ike-lab.com/electionresults.html"
IKE_ZIP = "https://ike-lab.com/files/ks_2024g.zip"
IKE_ABOUT = "https://ike-lab.com/about_ike.html"
CC_BY = "https://creativecommons.org/licenses/by/4.0/"
SOS_2024 = "https://sos.ks.gov/elections/24elec/2024-General-Election-Official-Vote-Totals.pdf"
TIGER_DOC = "https://www2.census.gov/geo/pdfs/maps-data/data/tiger/tgrshp2020pl/TGRSHP2020PL_TechDoc.pdf"
SQ_M_PER_SQ_MI = 2_589_988.110336
COUNTIES = 105
POSTED = "Dec. 11, 2026"  # the workbooks' Last-Modified date
RETRIEVED = "2026-12-15"
OWN_SHEET = ["Johnson", "Sedgwick", "Shawnee", "Wyandotte"]  # sheets 2 to 5

# a workbook's name for a race: (our id, the state's name for the office, label, menu group, candidates). Votes: the official statewide
# totals, read by hand from 2026-General-Election-Official-Vote-Totals.pdf (Dec. 1, 2026).
OFFICIAL_2026 = {
    "United-States-Senate": ("u-s-senate", "United States Senate", "U.S. Senate", "Federal",
        [("Adam Hamilton", "DEM", 572_401), ("Roger Marshall", "REP", 512_385), ("David C Graham", "L", 33_947)]),
    "Governor": ("governor", "Governor / Lt. Governor", "Governor", "Statewide",
        [("Cindy Holscher", "DEM", 562_367), ("Ty Masterson", "REP", 551_225)]),
    "Attorney-General": ("attorney-general", "Attorney General", "Attorney General", "Statewide",
        [("Chris Mann", "DEM", 563_794), ("Kris Kobach", "REP", 546_854)]),
    "Secretary-of-State": ("secretary-of-state", "Secretary of State", "Secretary of State", "Statewide",
        [("Pat Proctor", "REP", 531_709), ("Jennifer Day", "DEM", 526_060), ("Scott E. Morgan", "United Kansas", 47_043)]),
    "State-Treasurer": ("state-treasurer", "State Treasurer", "State Treasurer", "Statewide",
        [("Steven Johnson", "REP", 561_840), ("Juan C. Luengo", "DEM", 489_753), ("Eric Lund", "L", 50_108)]),
    "Commissioner-of-Insurance": ("insurance-commissioner", "Commissioner of Insurance", "Commissioner of Insurance", "Statewide",
        [("Daniel Hawkins", "REP", 538_046), ("Dinah Sykes", "DEM", 523_535), ("Ric Koehn", "L", 39_530)]),
}
# In five races the precinct files have one more vote for the Democrat than the official statewide total. Nothing in them says where, so
# the files' counts are kept as they are, and the pages say so (state.js, KANSAS.statewideTotals)
ONE_OVER = {"governor": "Cindy Holscher", "attorney-general": "Chris Mann", "secretary-of-state": "Jennifer Day",
            "state-treasurer": "Juan C. Luengo", "insurance-commissioner": "Dinah Sykes"}
# 2024-General-Election-Official-Vote-Totals.pdf, first page, read by hand
OFFICIAL_2024 = {"D": 544_853, "R": 758_802, "L": 7_614, "K": 16_322}
IKE_FIELDS = {"G24PREDHAR": "D", "G24PRERTRU": "R", "G24PRELOLI": "L", "G24PREIKEN": "K"}


def norm(s):
    return re.sub(r"[^A-Z]", "", s.upper())


def workbook_rows(path, sheet):
    z = zipfile.ZipFile(path)
    m = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    strings = ["".join(t.text or "" for t in si.iter(m + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(m + "si")]
    for row in ET.fromstring(z.read(f"xl/worksheets/sheet{sheet}.xml")).find(m + "sheetData"):
        cells = {}
        for c in row:
            v = c.find(m + "v")
            if v is not None: cells[re.match("[A-Z]+", c.get("r")).group()] = strings[int(v.text)] if c.get("t") == "s" else v.text
        yield cells


def count(v):
    assert float(v) == int(float(v)) >= 0, v
    return int(float(v))


def precinct_name(s):
    s = re.sub(r"\s+", " ", s).strip()
    return f"{float(s):.2f}" if re.fullmatch(r"\d+\.\d{3,}", s) else s  # 316.02999999999997, as the workbook has it, is 316.03


# ---------- counties: code, name and land area from the Census file ----------
counties, by_name = [], {}
with zipfile.ZipFile(RAW / "census" / "ks2020.pl.zip").open("ksgeo2020.pl") as f:
    for line in io.TextIOWrapper(f, encoding="latin-1"):
        r = line.rstrip("\n").split("|")
        if r[2] == "050" and r[3] == "00" and r[4] == "00":
            name = r[86].removesuffix(" County")
            c = dict(fips=r[8].split("US")[1], name=name, landSqMi=round(float(r[-13]) / SQ_M_PER_SQ_MI, 3))
            counties.append(c); by_name[norm(name)] = c
counties.sort(key=lambda c: c["fips"])
assert len(counties) == COUNTIES, len(counties)
index = {c["fips"]: i for i, c in enumerate(counties)}

# ---------- the workbooks: each race's votes by county and by precinct ----------
races = []
codes = defaultdict(dict)  # county -> precinct code -> name, for the four counties with codes
precincts = {}  # county -> precinct -> [[dem, rep, other] per race], or None if redacted
for n_race, (book, (rid, office, label, group, people)) in enumerate(OFFICIAL_2026.items()):
    path = RAW / "sos" / f"2026-General-Election-{book}-Precinct-Level-Results.xlsx"
    last = {name.split()[-1]: name for name, _, _ in people}
    slot = {name: {"DEM": 0, "REP": 1}.get(party, 2) for name, party, _ in people}
    assert len(last) == len(people) and sorted(slot.values())[:2] == [0, 1] and list(slot.values()).count(0) == list(slot.values()).count(1) == 1


    def who(cell):  # "Hamilton, Adam", "DEM Adam Hamilton" or "Cindy Holscher / KC Ohaebosim"
        cell = cell.split("/")[0]
        found = [name for key, name in last.items() if key in re.findall(r"\w+", cell)]
        assert len(found) == 1, (office, cell)
        return found[0]


    votes = defaultdict(lambda: defaultdict(Counter))  # county -> precinct -> candidate -> votes
    redacted = defaultdict(set)
    totals = {}
    for i, r in enumerate(workbook_rows(path, 1)):
        if not i or not r: continue
        assert r["C"] == office, r
        name, p = who(r["D"]), precinct_name(r["B"])
        assert name not in votes[r["A"].strip()][p], (office, r, "a precinct listed twice")
        votes[r["A"].strip()][p][name] = count(r["F"])
    for c, rows in votes.items():
        assert all(len(v) == len(people) for v in rows.values()), (office, c, "a precinct without every candidate")
        totals[c] = sum(rows.values(), Counter())
    for sheet, c in enumerate(OWN_SHEET, 2):
        head, names, *rows = workbook_rows(path, sheet)
        cols = {col: who(v) for col, v in names.items()}
        assert len(set(cols.values())) == len(people), (office, c, names)
        named = "A" not in cols and "B" not in cols  # Wyandotte's Secretary of State sheet has codes but no precinct names
        for r in filter(None, rows):
            if r.get("A") == "ZZZ" or r.get("B") == "COUNTY TOTALS":
                assert c not in totals
                totals[c] = Counter({name: count(r[col]) for col, name in cols.items()})
                continue
            p = precinct_name(r["B"]) if named else codes[c][r["A"]]
            if not n_race: codes[c][r["A"]] = p
            assert p not in votes[c] and p not in redacted[c] and codes[c][r["A"]] == p, (office, c, r)
            cells = [r.get(col) for col in cols]
            if all(v is not None and re.fullmatch(r"[\d.]+", v) for v in cells):
                votes[c][p] = Counter({name: count(r[col]) for col, name in cols.items()})
            else:  # "REDACTED", "redacted per KSA 25-2701(a)(2)", or nothing at all
                assert not any(v and re.fullmatch(r"[\d.]+", v) for v in cells), (office, c, r)
                redacted[c].add(p)
        summed = sum(votes[c].values(), Counter())
        if redacted[c]: assert all(summed[name] <= totals[c][name] for name in slot), (office, c, "precincts over the county's total")
        else: assert all(summed[name] == totals[c][name] for name in slot), (office, c, "precincts don't add up to the county's total")
    assert {norm(c) for c in totals} == set(by_name), (office, "counties differ")
    for name, _, v in people:
        extra = sum(t[name] for t in totals.values()) - v
        assert extra == (ONE_OVER.get(rid) == name), (office, name, extra, "counties don't add up to the official total")

    table = [None] * COUNTIES
    for c, t in totals.items():
        row = [0, 0, 0, 0]
        for name, k in slot.items(): row[k] += t[name]; row[3] += t[name]
        table[index[by_name[norm(c)]["fips"]]] = row
    listed = {c: {**{p: "counted" for p in votes[c]}, **{p: "redacted" for p in redacted[c]}} for c in totals}
    if not n_race: precincts, first = {c: {p: [] if how == "counted" else None for p, how in ps.items()} for c, ps in listed.items()}, listed
    assert listed == first, (office, "its precincts, or the redacted ones, differ from the first race's")
    for c in totals:
        for p, t in votes[c].items():
            v = [0, 0, 0]
            for name, k in slot.items(): v[k] += t[name]
            precincts[c][p].append(v)
    cands = [dict(name=name, last=name.split()[-1], party=party, incumbent=False, votes=sum(t[name] for t in totals.values())) for name, party, _ in people]  # the files don't say who is an incumbent
    races.append(dict(id=rid, office=office, label=label, group=group, candidates=sorted(cands, key=lambda c: -c["votes"]), counties=table))


# ---------- the base race: IKE Lab's 2024 votes against the Secretary of State's ----------
sos_county, sos_precinct, sos_all = defaultdict(Counter), defaultdict(Counter), Counter()
who = {"Kamala": "D", "Donald": "R", "Chase": "L", "Robert": "K"}
for i, c in enumerate(workbook_rows(RAW / "sos" / "2024-Presidential-Results.xlsx", 1)):
    if not i: continue  # the header row
    k, v, cn = who[c["H"].split()[0]], int(c["J"]), c["E"].strip()
    sos_county[norm(cn)][k] += v; sos_precinct[f"{cn}-{c['F'].strip()}"][k] += v; sos_all[k] += v
assert sos_all == Counter(OFFICIAL_2024), ("the workbook differs from the official totals", sos_all)

z = zipfile.ZipFile(RAW / "shapes" / "ks_2024g.zip")
dbf = z.read("ks_2024g.dbf")
n, hlen, rlen = struct.unpack("<IHH", dbf[4:12])
fields, off, pos = {}, 32, 1
while dbf[off] != 0x0D:
    fields[dbf[off:off + 11].split(b"\0")[0].decode()] = (pos, dbf[off + 16]); pos += dbf[off + 16]; off += 32
fld = lambda i, name: dbf[hlen + i * rlen + fields[name][0]: hlen + i * rlen + fields[name][0] + fields[name][1]].decode("latin-1").strip()
ike_county, ike_precinct, ike_all, outlines = defaultdict(Counter), {}, Counter(), defaultdict(dict)
for i in range(n):
    cn, votes = fld(i, "coname"), Counter({k: int(fld(i, f) or 0) for f, k in IKE_FIELDS.items()})
    ike_county[norm(cn)].update(votes); ike_all.update(votes); ike_precinct[fld(i, "precinct")] = votes
    outlines[cn][fld(i, "precinct").removeprefix(cn + "-")] = [votes["D"], votes["R"], votes["L"] + votes["K"]]
assert ike_all == Counter(OFFICIAL_2024), ("IKE Lab's 2024 votes differ from the official totals", ike_all)
assert set(ike_county) == set(by_name) == set(sos_county), "county names differ"
assert all(ike_county[c] == sos_county[c] for c in ike_county), "IKE Lab's 2024 votes differ from the state's in a county"
differs = {k: (dict(+v), dict(+ike_precinct[k])) for k, v in sos_precinct.items() if k in ike_precinct and +v != +ike_precinct[k]}
only_sos = {k: sum(v.values()) for k, v in sos_precinct.items() if k not in ike_precinct and sum(v.values())}
only_ike = {k: sum(v.values()) for k, v in ike_precinct.items() if k not in sos_precinct and sum(v.values())}
print(f"2024 President: IKE Lab matches the official totals statewide and in all {COUNTIES} counties; D {ike_all['D']:,}, R {ike_all['R']:,}, others {ike_all['L'] + ike_all['K']:,}")
print(f"  by precinct: {len(ike_precinct):,} shapes, {len(sos_precinct):,} rows in the state's file, {len(differs)} named in both with different votes, votes only in the state's file {only_sos}, only in IKE Lab's {only_ike}")
for k, (a, b) in differs.items(): print(f"    {k}: state {a}, IKE Lab {b}")

# ---------- 2026's precincts on 2024's outlines ----------
def share(votes, weights):
    """Whole votes in proportion to weights, adding up exactly (largest remainders)."""
    total = sum(weights)
    exact = [votes * w / total for w in weights]
    out = [int(x) for x in exact]
    for i in sorted(range(len(out)), key=lambda i: out[i] - exact[i])[:votes - sum(out)]: out[i] += 1
    return out


units, kinds, unplaced, n_redacted = [], defaultdict(lambda: [0, 0, 0]), {}, {}
for c, ps in sorted(precincts.items()):
    then = outlines[c]
    assert all(any(map(sum, v)) == (sum(v[0]) > 0) or sum(map(sum, v)) < 10 for v in ps.values() if v), (c, "a precinct with votes, but none for U.S. Senate")
    groups, left = match(c, {p: v and sum(v[0]) for p, v in ps.items()}, {p: sum(v) for p, v in then.items()})
    if left: unplaced[c] = {p: sum(ps[p][0]) for p in left}
    if any(v is None for v in ps.values()): n_redacted[c] = sum(v is None for v in ps.values())
    for now, old in groups:
        votes = [[sum(ps[p][r][k] for p in now) for k in range(3)] for r in range(len(races))]
        size = sum(votes[0])
        kind = "counted" if len(now) == len(old) == 1 else "combined" if size <= COMBINE else "estimated"
        for i, v in enumerate((1, size, len(old))): kinds[kind][i] += v
        base = dict(fips=by_name[norm(c)]["fips"], est=kind == "estimated")
        if kind != "estimated":
            name = " + ".join(now) if len(now) <= 3 else f"{now[0]} and {len(now) - 1} more, combined"
            units.append(dict(base, name=name, outlines=old, votes=votes))
            continue
        pattern = [[then[p][k] for p in old] for k in range(3)]
        everyone = [sum(then[p]) for p in old]
        split = [[share(votes[r][k], pattern[k] if sum(pattern[k]) else everyone) for k in range(3)] for r in range(len(races))]
        units += [dict(base, name=f"{p} (est.)", outlines=[p], votes=[[split[r][k][i] for k in range(3)] for r in range(len(races))]) for i, p in enumerate(old)]
placed = [sum(sum(u["votes"][r]) for u in units) for r in range(len(races))]
DERIVED.parent.mkdir(parents=True, exist_ok=True)
DERIVED.write_text(json.dumps(dict(races=[r["id"] for r in races], units=units), separators=(",", ":")), encoding="utf-8")
total_senate = sum(row[3] for row in races[0]["counties"])
off_map = total_senate - placed[0]
print(f"2026 precincts on 2024 outlines: {len(units):,} units; U.S. Senate votes: {dict((k, tuple(v)) for k, v in kinds.items())} (groups, votes, outlines)")
print(f"  no outline: {unplaced}; redacted precincts: {n_redacted}; votes on no precinct: {off_map:,} of {total_senate:,} ({100 * off_map / total_senate:.2f}%)")

# ---------- write ----------
link = lambda url, text: f'<a href="{url}" target="_blank" rel="noopener">{text}</a>'
est = kinds["estimated"][1]
out = dict(
    meta=dict(
        election="2026 General Election (Nov. 3, 2026)",
        resultsSource="Kansas Secretary of State, 2026 General Election, Precinct Level Results (official results)",
        resultsUrl=PAGE,
        resultsUpdated=POSTED, retrieved=RETRIEVED,
        landSource="U.S. Census Bureau, 2020 Census Redistricting Data (P.L. 94-171), county land area (AREALAND)",
        countyRow="counties[i] = [Democratic votes, Republican votes, all other votes, total votes] for meta.counties[i]",
        sources=[
            f"Kansas Secretary of State, {link(PAGE, '2026 General Election, Precinct Level Results')}, one file per race, posted {POSTED}, retrieved {RETRIEVED}: official votes by precinct, and added up here by county. Every candidate's counties add up to the {link(SOS_2026, 'official statewide totals')}, except that the precinct files have one more vote for the Democrat in each race but U.S. Senate. The state redacts the votes of very small precincts in Johnson and Shawnee counties (K.S.A. 25-2701(a)(2)); they are in those counties' totals.",
            f"IKE Lab, Wichita State University, {link(IKE_PAGE, 'Precinct Result Shapefiles')}, {link(IKE_ZIP, '2024 General')}: 2024 precinct outlines, and 2024 President votes where precinct lines have changed, released under a {link(CC_BY, 'CC-BY')} license ({link(IKE_ABOUT, 'IKE Lab')}). Changes made here: outlines converted to longitude and latitude and simplified, 2026 votes put on them by precinct name, precincts under 10 votes merged into the nearest one in their county, and precincts with no votes left out.",
            f"Where the precinct votes come from: of {total_senate:,} U.S. Senate votes, {100 * kinds['counted'][1] / total_senate:.1f}% are as counted in one precinct, {100 * kinds['combined'][1] / total_senate:.1f}% are counts for precincts combined here because lines or names changed since 2024, and {100 * est / total_senate:.1f}% (in Derby and part of Overland Park) are shared among 2024 precincts by their 2024 votes and marked (est.). The other {off_map:,} votes, in redacted precincts or in new ones with no outline, are counted by county only.",
            f"Kansas Secretary of State, {link(SOS_2024, '2024 General Election Official Vote Totals')} and 2024 Presidential Results, by precinct: a cross-check on IKE Lab's 2024 votes, which match in every county.",
            f"U.S. Census Bureau, {link('https://www.census.gov/programs-surveys/decennial-census/about/rdo/summary-files.html', '2020 Census Redistricting Data')} (P.L. 94-171): county land area and codes, cities, and each block's location and adults. {link('https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html', '2020 TIGER/Line&reg;')} blocks: where people were counted, for the grid that keeps dots off empty land. TIGER/Line&reg; is a registered trademark of the Census Bureau. This site and its data files aren't Census Bureau products, and the Bureau hasn't reviewed them ({link(TIGER_DOC, 'technical documentation')}, Chapter 1).",
            f"U.S. Census Bureau, {link('https://www.census.gov/geographies/mapping-files/time-series/geo/carto-boundary-file.html', 'Cartographic Boundary Files')}, 2017 counties, via {link('https://github.com/topojson/us-atlas', 'us-atlas')} v3.0.1 (counties-10m.json).",
            f"Software: {link('https://threejs.org', 'three.js')} r160, {link('https://github.com/d3/d3-geo', 'd3-geo')} 3.1.1, {link('https://github.com/topojson/topojson-client', 'topojson-client')} 3.1.0.",
        ],
    ),
    counties=counties,
    races=races,
)
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(f"OK: {len(races)} races, {COUNTIES} counties; every candidate matches the official statewide total, but for one vote for the Democrat in {len(ONE_OVER)} of them.")
for r in races:
    d = next(c for c in r["candidates"] if c["party"] == "DEM"); p = next(c for c in r["candidates"] if c["party"] == "REP")
    total = sum(row[3] for row in r["counties"])
    print(f"  {r['id']:24} {d['name']} {d['votes']:,} vs {p['name']} {p['votes']:,}; total {total:,}, margin {abs(d['votes'] - p['votes']):,} ({100 * abs(d['votes'] - p['votes']) / total:.2f}%); D carried {sum(row[0] > row[1] for row in r['counties'])} counties")
