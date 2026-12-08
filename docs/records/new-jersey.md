# New Jersey: the record

Built 2026-12-08, for the 2026 general election only, and **county-only** with a By district view for U.S. House: bar view by county or district and dot view, with no By precinct view. This has the shape of `docs/PIPELINE.md`, Part 7.

**Two races.** U.S. Senate and U.S. House (12 districts). Governor and the Legislature weren't on the 2026 ballot; county and local races aren't here.

**Official results.** The Division of Elections posted each race's "Official List" of candidates and votes by county, dated Dec. 2, 2026, so `state.js` sets `official: true` and no rebuild is due.

**Slogans, not parties.** New Jersey recognizes two parties; other candidates run by petition under a slogan of up to three words, which can differ from county to county (Ramon Mora Jr. in District 2 and Aristotle Eliopoulos in District 8 used several). The build shows "Green Party" as Green and every other slogan as an independent. Socialist Workers Party appears as a slogan too, and is shown as independent.

**Write-ins aren't counted.** The official lists don't include them. The pages say so.

## Raw files, under `data/raw/nj/` (not committed)

Saved 2026-12-08 with `curl` (`results/saved-at.txt`: 2026-12-08T23:45:35Z for the results). The owner approved downloading the waiting states' official results on 2026-12-08 ("grab information and build states we'd been waiting on results from").

| What | Path | Size | SHA-256 (first 16) |
|---|---|---:|---|
| Official List, Candidates for US Senate, dated 12/02/2026 ([PDF](https://www.nj.gov/state/elections/assets/pdf/election-results/2026/2026-official-general-results-us-senate.pdf)) | `results/2026-official-general-results-us-senate.pdf` | 332,302 | `f914f12dd56bbc46` |
| Official List, Candidates for House of Representatives, dated 12/02/2026 ([PDF](https://www.nj.gov/state/elections/assets/pdf/election-results/2026/2026-official-general-results-us-house.pdf)) | `results/2026-official-general-results-us-house.pdf` | 333,646 | `b7d5f9a24bd05002` |
| Registered voters, ballots cast and election districts by county, NJDOE-12/2/2026 ([PDF](https://www.nj.gov/state/elections/assets/pdf/election-results/2026/2026-official-general-voter-turnout.pdf)) | `results/2026-official-general-voter-turnout.pdf` | 105,409 | `e34fa30f3b631b6d` |
| The same three as `pdftotext -raw` text, which the build reads (it writes them if missing) | `results/*.txt` | | see the files |
| 2020 Census redistricting file ([zip](https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/New_Jersey/nj2020.pl.zip)) | `census/nj2020.pl.zip` | 34,066,393 | `caf0da4a9e9d46ce` |
| 2020 census block shapes ([zip](https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/tl_2020_34_tabblock20.zip)) | `census/tl_2020_34_tabblock20.zip` | 122,300,178 | `33e5475f232d0f01` |
| 2024 congressional districts, TIGER/Line ([zip](https://www2.census.gov/geo/tiger/TIGER2024/CD/tl_2024_34_cd119.zip)), for the check only | `census/tl_2024_34_cd119.zip` | 953,990 | `b92450cb23c8246f` |

The 21 county Senate PDFs and the per-district House PDFs on the same page weren't saved: the two statewide lists already give every county's figures.

## Build

```bash
python scripts/build_nj_results.py
python scripts/build_cities.py nj
python scripts/build_landmask.py nj
python scripts/build_precincts.py nj
python scripts/build_districts.py nj
```

| Writes | SHA-256 (first 16) |
|---|---|
| `data/nj/results-2026.json` | `3837d599bd06bc3f` |
| `data/nj/blocks.json.gz` | `024f1545582cd3b1` |
| `data/nj/cities.json` (352 places; largest Newark) | `a8729ca9dec248cc` |
| `data/nj/landmask.bin.gz` (1,466 x 2,871 cells of 100 m) | `bc9be3584273dcfa` |
| `data/nj/districts/u-s-house.json.gz` (12 districts, from the 2024 cartographic file) | `268c3f455362195a` |

**Checks that stop the build:** the 21 counties match the Census names; each candidate's counties add up to their total, and each district's candidates to its total; the number of candidates per slogan matches each list's own "Candidate Totals for Party"; each race's winner is the one marked (w); every county's U.S. Senate votes are no more than its ballots cast; the Senate race has one Democrat and one Republican. `build_districts.py` checks that every district's people live in exactly the counties its results came from.

**Expect:**

- U.S. Senate: Cory Booker (D, inc.) 1,873,538, Justin Murphy (R) 1,038,633, Veronica Fernandez ("End the Corruption!") 50,185, Joanne Kuniansky (Socialist Workers Party) 28,485. Booker carried 16 of 21 counties.
- U.S. House: 12 districts, 11 Democratic and 1 Republican (District 4, Christopher H. Smith), 2,953,194 votes. District 8 had no Republican.
- 3,057,283 ballots cast in 6,457 election districts.

## Terms of use, read 2026-11-19 and again 2026-12-08


This is a reading of the published pages, not legal advice. Nobody at the Division of Elections has been asked.

| Source | What it says | What it asks of us |
|---|---|---|
| [NJ.gov: Legal Statement & Disclaimers](https://nj.gov/nj/legal.html), the "State of New Jersey Conditions of Use Notice", read in full, linked from the Division of Elections' pages | Section F: "anyone may view, copy or distribute State information found here without obligation to the State, unless otherwise stated on particular material". Other sections: accuracy, links, endorsement, monitoring, the State Seal (restricted by law), and "Unauthorized attempts to modify ... any information stored on the State's web pages" (tampering with the site). It notes that departments "may have additional privacy and use policies". | **Permission to copy and distribute.** Don't use the State Seal or agency logos |
| [Department of State: Legal Notices](https://www.nj.gov/state/dos-legal-notices.shtml) | Notices of public meetings, not terms of use | Nothing |

**The reading:** **permission given.** New Jersey is the only state read so far whose terms say outright that anyone may copy and distribute state information. That covers republishing results; redrawing them as maps isn't named, but nothing limits it. No Division of Elections terms beyond these were found.

Read again in full on 2026-12-08 from [the page](https://nj.gov/nj/legal.html) (it now redirects to `legal.shtml`): unchanged. Sections A to H as above; Section F still reads that anyone "may view, copy or distribute State information found here without obligation to the State". The State Seal (Section G) isn't used here.
