"""Build data/cities.json: Texas cities and towns for the reference labels on the maps (cities.js).

Source: the 2020 Census Redistricting Data (P.L. 94-171) geographic header for Texas, the same file
scripts/build_blockgroups.py downloads into data/raw/census-dl/pl/. Each place (summary level 160) has its name, 2020
population (POP100) and an internal point. Kept: every incorporated city, town and village with at least MIN_CITY
people, and census-designated places (unincorporated communities such as The Woodlands or Atascocita) with at least
MIN_CDP, since those are big enough that readers know them by name.

Output: { meta, cities: [[name, lon, lat, population], ...] } sorted by population, largest first.
Run:  python scripts/build_cities.py [ok|ks|sc|oh|ia|nm|id|or|ga]    (each state's file goes into its own folder, such as data/ok/)
"""
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ST = sys.argv[1] if len(sys.argv) > 1 else "tx"
PL_ZIP = ROOT / {"tx": "data/raw/census-dl/pl/tx2020.pl.zip", "ok": "data/raw/ok/census/ok2020.pl.zip", "ks": "data/raw/ks/census/ks2020.pl.zip", "sc": "data/raw/sc/census/sc2020.pl.zip", "oh": "data/raw/oh/census/oh2020.pl.zip", "ia": "data/raw/ia/census/ia2020.pl.zip", "nm": "data/raw/nm/census/nm2020.pl.zip", "id": "data/raw/id/census/id2020.pl.zip", "or": "data/raw/or/census/or2020.pl.zip", "ga": "data/raw/ga/census/ga2020.pl.zip", "sd": "data/raw/sd/census/sd2020.pl.zip", "ca": "data/raw/ca/census/ca2020.pl.zip", "ri": "data/raw/ri/census/ri2020.pl.zip", "vt": "data/raw/vt/census/vt2020.pl.zip", "wv": "data/raw/wv/census/wv2020.pl.zip", "la": "data/raw/la/census/la2020.pl.zip", "va": "data/raw/va/census/va2020.pl.zip", "al": "data/raw/al/census/al2020.pl.zip", "nh": "data/raw/nh/census/nh2020.pl.zip", "ct": "data/raw/ct/census/ct2020.pl.zip", "de": "data/raw/de/census/de2020.pl.zip", "nj": "data/raw/nj/census/nj2020.pl.zip", "wy": "data/raw/wy/census/wy2020.pl.zip"}[ST]
PL_URL = "https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/" + {"tx": "Texas/tx2020.pl.zip", "ok": "Oklahoma/ok2020.pl.zip", "ks": "Kansas/ks2020.pl.zip", "sc": "South_Carolina/sc2020.pl.zip", "oh": "Ohio/oh2020.pl.zip", "ia": "Iowa/ia2020.pl.zip", "nm": "New_Mexico/nm2020.pl.zip", "id": "Idaho/id2020.pl.zip", "or": "Oregon/or2020.pl.zip", "ga": "Georgia/ga2020.pl.zip", "sd": "South_Dakota/sd2020.pl.zip", "ca": "California/ca2020.pl.zip", "ri": "Rhode_Island/ri2020.pl.zip", "vt": "Vermont/vt2020.pl.zip", "wv": "West_Virginia/wv2020.pl.zip", "la": "Louisiana/la2020.pl.zip", "va": "Virginia/va2020.pl.zip", "al": "Alabama/al2020.pl.zip", "nh": "New_Hampshire/nh2020.pl.zip", "ct": "Connecticut/ct2020.pl.zip", "de": "Delaware/de2020.pl.zip", "nj": "New_Jersey/nj2020.pl.zip", "wy": "Wyoming/wy2020.pl.zip"}[ST]
LARGEST = {"tx": "Houston", "ok": "Oklahoma City", "ks": "Wichita", "sc": "Charleston", "oh": "Columbus", "ia": "Des Moines", "nm": "Albuquerque", "id": "Boise City", "or": "Portland", "ga": "Atlanta", "sd": "Sioux Falls", "ca": "Los Angeles", "ri": "Providence", "vt": "Burlington", "wv": "Charleston", "la": "New Orleans", "va": "Virginia Beach", "al": "Huntsville", "nh": "Manchester", "ct": "Bridgeport", "de": "Wilmington", "nj": "Newark", "wy": "Cheyenne"}[ST]
OUT = ROOT / {"tx": "data/cities.json", "ok": "data/ok/cities.json", "ks": "data/ks/cities.json", "sc": "data/sc/cities.json", "oh": "data/oh/cities.json", "ia": "data/ia/cities.json", "nm": "data/nm/cities.json", "id": "data/id/cities.json", "or": "data/or/cities.json", "ga": "data/ga/cities.json", "sd": "data/sd/cities.json", "ca": "data/ca/cities.json", "ri": "data/ri/cities.json", "vt": "data/vt/cities.json", "wv": "data/wv/cities.json", "la": "data/la/cities.json", "va": "data/va/cities.json", "al": "data/al/cities.json", "nh": "data/nh/cities.json", "ct": "data/ct/cities.json", "de": "data/de/cities.json", "nj": "data/nj/cities.json", "wy": "data/wy/cities.json"}[ST]
MIN_CITY, MIN_CDP = 500, 10000

if not PL_ZIP.exists():
    raise SystemExit(f"{PL_ZIP} is missing: run scripts/build_blockgroups.py first (it downloads {PL_URL})")

cities = []
with zipfile.ZipFile(PL_ZIP).open(f"{ST}geo2020.pl") as f:
    for line in io.TextIOWrapper(f, encoding="latin-1"):
        r = line.rstrip("\n").split("|")
        # place totals only (summary level 160, no geographic component or variant)
        if r[2] != "160" or r[3] != "00" or r[4] != "00":
            continue
        name, funcstat, pop, lat, lon = r[86], r[88], int(r[90]), float(r[92]), float(r[93])
        incorporated = funcstat == "A"
        if pop >= (MIN_CITY if incorporated else MIN_CDP):
            cities.append([name, round(lon, 4), round(lat, 4), pop])
if ST == "ga":  # consolidated city-counties: the Census name isn't what anyone calls the place
    short = {"Augusta-Richmond County consolidated government (balance)": "Augusta", "Athens-Clarke County unified government (balance)": "Athens",
             "Macon-Bibb County": "Macon", "Cusseta-Chattahoochee County": "Cusseta", "Georgetown-Quitman County": "Georgetown"}
    assert set(short) <= {c[0] for c in cities}, "a Census place name has changed"
    for c in cities: c[0] = short.get(c[0], c[0])
cities.sort(key=lambda c: -c[3])
print(f"{len(cities)} places; largest: {cities[:3]}")
assert cities[0][0] == LARGEST

out = {
    "meta": {
        "source": "U.S. Census Bureau, 2020 Census Redistricting Data (P.L. 94-171), geographic header, places (summary level 160)",
        "sourceUrl": PL_URL,
        "kept": f"incorporated places with at least {MIN_CITY} people; census-designated places with at least {MIN_CDP}",
        "row": "[name, lon, lat (internal point), 2020 population]",
    },
    "cities": cities,
}
path = OUT
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
print(f"wrote {path} ({path.stat().st_size / 1e3:.0f} KB)")
