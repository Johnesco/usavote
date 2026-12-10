# Wyoming: the record

Built 2026-12-10, for the 2026 general election only, and **county-only**: bar view by county and dot view, with no By precinct or By district view. Wyoming has one U.S. House seat, elected at large. This has the shape of `docs/PIPELINE.md`, Part 7.

**Not from the state's own site.** Wyoming's site terms limit reuse (`docs/PIPELINE.md`, Part 8: the 2026-11-08 survey put Wyoming under "Limiting wording"). The results here come from the MIT Election Data and Science Lab's (MEDSL) copy of the state's official precinct results, which it publishes under CC0 1.0, a public-domain dedication. The owner chose on 2026-12-09 to build Wyoming this way ("Wyoming first"), after being told that whether Wyoming's own terms still reach data republished this way is their call. Nobody at MEDSL or the Secretary of State's office has been asked.

**Five races.** U.S. Senate, U.S. House, Governor, Secretary of State and Superintendent of Public Instruction. The State Auditor and State Treasurer races had a Republican only, so they aren't shown. Judicial retentions, Proposition One, the Legislature and county races aren't here.

**Official results.** The Secretary of State's [2026 General Election results page](https://sos.wyo.gov/Elections/Docs/2026/2026GeneralResults.aspx), read 2026-12-10, is headed "2026 Official General Election Results" and links the State Canvassing Board's minutes and certification. MEDSL's README names that page as its source and says Wyoming was added on 2026-12-01. So `state.js` sets `official: true`, and the page says "as of Dec. 1, 2026".

**Write-ins count as other votes**, as one "Write-ins" line per race. Undervotes and overvotes aren't counted.

## Raw files, under `data/raw/wy/` (not committed)

Saved 2026-12-10 with `curl` (`results/saved-at.txt`: 2026-12-10T20:29Z). The owner approved the five downloads on 2026-12-10 ("Yes, all five"): these four files and `pyarrow` 26.0.1 from PyPI, which reads the parquet format.

| What | Path | Size | SHA-256 (first 16) |
|---|---|---:|---|
| MEDSL, Precinct-Level Returns 2026 by Individual State, [doi:10.7910/DVN/MZDYO0](https://doi.org/10.7910/DVN/MZDYO0), version 7.0 (updated 2026-12-03), Dataverse file 14503124, through the Dataverse access API; MD5 `fee9c063f9b783191a042bcf353faa46`, matching Dataverse's own record | `results/wy26.parquet` | 76,886 | `645a94c848c497e7` |
| 2020 Census redistricting file ([zip](https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/Wyoming/wy2020.pl.zip)) | `census/wy2020.pl.zip` | 5,554,716 | `98dd7d035942fea2` |
| 2020 census block shapes, TIGER2020PL edition ([zip](https://www2.census.gov/geo/tiger/TIGER2020PL/STATE/56_WYOMING/56/tl_2020_56_tabblock20.zip)) | `census/tl_2020_56_tabblock20.zip` | 85,237,560 | `42a14cc75a087e10` |
| 2020 voting districts ([zip](https://www2.census.gov/geo/tiger/TIGER2020PL/STATE/56_WYOMING/56/tl_2020_56_vtd20.zip)), for the precinct match test only | `census/tl_2020_56_vtd20.zip` | 3,920,047 | `b8ab8bdb4d24a522` |
| Wyoming Secretary of State, "Statewide Candidates Official Summary", 2026 General Election ([PDF](https://sos.wyo.gov/Elections/Docs/2026/Results/General/2026_General_Statewide_Candidates_Summary.pdf), 7 pages; server Last-Modified Nov. 7, 2026), saved 2026-12-10T21:00Z with the owner's OK ("Yes, save and compare"), for the check only | `state/2026_General_Statewide_Candidates_Summary.pdf` | 130,447 | `2f65cdfd310ccefe` |
| The same as `pdftotext -table` text, which the build reads (it writes it if missing) | `state/2026_General_Statewide_Candidates_Summary.txt` | | `90192cc0b51c20cd` |

**The block file is the TIGER2020PL edition**, not the TIGER2020/TABBLOCK20 one other states use. The PL edition has the same 2020 block shapes but no POP20 or HOUSING20 columns, so `build_landmask.py` takes each block's POP100 and HU100 from the P.L. 94-171 geographic header instead, matched on GEOID. Same 2020 counts; Delaware's land grid, rebuilt after the change, came out identical.

## Build

```bash
python -P scripts/build_wy_results.py   # needs pyarrow; -P keeps user packages without loading code from the current folder
python scripts/build_cities.py wy
python scripts/build_landmask.py wy
python scripts/build_precincts.py wy
```

| Writes | SHA-256 (first 16) |
|---|---|
| `data/wy/results-2026.json` | `25156a555731dd49` |
| `data/wy/blocks.json.gz` (53,769 blocks, 22,100 with adults; 441,337 adults) | `c8fea8d23a4ce091` |
| `data/wy/cities.json` (53 places; largest Cheyenne) | `4d3eb6434e83828f` |
| `data/wy/landmask.bin.gz` (5,888 x 4,528 cells of 100 m; 39.4% of the box lived on) | `29d35caceea1c9a2` |

**Checks that stop the build:** every row is Wyoming's 2026 general election, mode TOTAL, and none of the five races is a special election (one State Senate seat was); the 23 counties match the Census names and codes; every one of the 432 precincts reports all five races; in each precinct the five races add up to the same number of ballots once undervotes and overvotes are counted, with one known exception (below); each race adds up to 191,713 ballots statewide; one Democrat and one Republican per race; the winner has a majority; every candidate's statewide total matches `EXPECT`, the figures read from the file on 2026-12-10; and every county's figure, for every candidate and for write-ins, overvotes and undervotes, plus the totals, matches the state's official summary exactly.

**The one exception:** in Sheridan County, the Secretary of State race has one ballot fewer in precinct 12-1 (1,423) and one more in 13-1 (464) than the other four races there. It looks like one ballot tallied in the next precinct for that race. Statewide it evens out, and the county total is the same either way. The build allows exactly this pair. A Supreme Court retention is also one ballot off in Sheridan's 04-1; retentions aren't used.

**Checked against the state's own summary, 2026-12-10.** The Secretary of State's "Statewide Candidates Official Summary" gives every statewide race by county. For all five races, all 23 counties and the totals, MEDSL's figures match it exactly: each candidate, write-ins, overvotes and undervotes. The build now repeats this check every time. The PDF is used only for the check; nothing from it is published, and the Sources list links it. pdftotext's `-layout` mode scrambles its columns and `-raw` loses rows, so the build reads `-table` output. The summary names the Governor's Democrat "Kenneth R. Casner", with the period the build restores.

**Expect:**

- U.S. Senate: Harriet Hageman (R) 122,174, James Byrd (D) 65,105, write-ins 1,039. Byrd carried Albany and Teton.
- U.S. House: Chuck Gray (R) 99,906, Lisa Kinney (D) 61,689, Shawn Johnson (Libertarian) 13,667, Jeffrey Haggit (Constitution) 7,961, write-ins 1,031. Kinney carried Albany and Teton.
- Governor: Eric Barlow (R) 128,496, Rebecca Bextel (Constitution) 31,444, Kenneth R. Casner (D) 27,472, write-ins 1,212. The Democrat finished third and carried no county.
- Secretary of State: Robert Short (R) 124,940, Bryan McCarty (D) 43,877, Tamara Trujillo (Constitution) 15,507, write-ins 452. McCarty carried Teton.
- Superintendent of Public Instruction: Steve Harshman (R) 136,763, Ana Cordova (D) 45,322, write-ins 1,649. Cordova carried Teton.
- 191,713 ballots in 432 precincts.

No incumbents are marked: none of the five offices had its holder on the ballot (Sen. Lummis and Gov. Gordon didn't run; Rep. Hageman ran for the Senate and Secretary of State Gray for the House). This comes from the candidate lists, not from a source that says so.

**No precinct view.** Only 29% of U.S. Senate votes fell in precincts whose names or codes match the Census 2020 voting districts, under the 90% the pipeline needs. Wyoming redrew its precincts with the 2022 legislative map. Many 2020 Census districts are named for polling places ("NORTH ALBANY COMMUNITY HALL"), not numbers like "13-1".

## On the page

- **Governor's runner-up isn't the Democrat.** Rebecca Bextel (Constitution) had 16.7% and Kenneth R. Casner (D) 14.6%. The headline used to compare the winner with the other major-party candidate only; `app.js` now compares with whoever came second when a third-party candidate beat the losing major-party candidate, and names the major-party candidate as third. No other state's 2026 race has this, so nothing else changes. The color, the bars and the dots still treat the race as Democrat against Republican, with Bextel's votes in gray.
- **The Sources page** said every result comes from the state office that runs the election, and that every build checks counties against the state's published totals. It now names Wyoming as the exception to the first, and the second reads "where the source publishes statewide totals" (Alabama's files have none either).
- Checked in the preview on 2026-12-10: all five races, Flat and Dots (188,318 dots), the homepage link and the Sources page, with no console errors.

## Terms of use, read 2026-12-10

This is a reading of published pages and records, not legal advice. No one was asked.

| Source | What it says | What it asks of us |
|---|---|---|
| Harvard Dataverse's record of [the 2026 dataset](https://doi.org/10.7910/DVN/MZDYO0), version 7.0, read through its API on 2026-12-10 | License: **CC0 1.0** (`CC0-1.0`). No custom terms of use, terms of access, restrictions, citation requirements or conditions are set | Nothing binding. The CC0 deed and Dataverse's Community Norms were read on 2026-11-27 (`docs/PIPELINE.md`, Part 8): copy, modify and distribute, even commercially, without asking; a data citation is asked for but not required. The page's sources credit MEDSL anyway |
| [MEDSL/2026-elections-official](https://github.com/MEDSL/2026-elections-official) on GitHub, README read in full | No license file (GitHub reports none). The README asks users to report issues, warns about modes and zero-vote rows, and lists each state's source | Not used for data: the same file was taken from Dataverse, where it is CC0. Its [`codebook.md`](https://github.com/MEDSL/2026-elections-official/blob/main/codebook.md), read 2026-12-10, defines the fields used: `WRITE-IN` is total write-ins, `UNDERVOTES` and `OVERVOTES` are coded as candidates, and middle initials lose their period, which the build puts back |
| [Harvard Dataverse API Terms of Use](https://support.dataverse.harvard.edu/harvard-dataverse-api-terms-use), read 2026-11-27 | API users shall not "Sell, lease, or sublicense datasets" downloaded from Dataverse servers | Matters only for selling. The file was saved through the access API, so for merchandise, treat Wyoming as not cleared, or save it again through the website |
| Wyoming Secretary of State, site terms | Read in the 2026-11-08 survey as limiting (Part 8). **Not read again for this build**: the state's own files aren't used, and its results page was read only to confirm the results are official | See the first paragraph: the owner's choice |

**The reading:** MEDSL dedicates its file to the public domain, so republishing it, redrawn and simplified, is covered as far as MEDSL is concerned. Whether Wyoming's limiting terms follow its results into MEDSL's copy is the open question the owner decided to accept.

## Gaps

- Wyoming's site terms weren't read again; this record leans on the 2026-11-08 survey.
- The CC0 legal code wasn't read, only the deed (as on 2026-11-27).
