"""Kansas's 2026 precincts matched to IKE Lab's 2024 precinct outlines, for scripts/build_ks_results.py (docs/records/kansas.md).

No 2026 outlines were found with clear terms, so 2026 votes go on 2024 lines. Most precincts kept their name and their size. Where
they didn't, the precincts involved are put in a group: 2026 precincts on one side, the 2024 outlines they seem to cover on the other.

A precinct is looked at when it has votes and its name isn't in the other year's list; when a name in both years has votes in only one
of them (the county moved votes to another line); or when its votes, next to the county's change since 2024, grew or shrank by more
than CHANGED times, a sign that its lines moved. Groups are looked for among those precincts by name: the same name without its
enclave, district or part (Sedgwick's 217.01 and 217.02 are 2024's 217); the same ward; the same city or township. Then the same three
steps again, with that place's unchanged precincts added, as long as the group stays small enough to draw as one. A group must balance:
its votes, next to the county's change, must be within BALANCE times of its 2024 votes, or within SLACK votes.

Of what's left, a name in both years is taken as the same precinct, and names in only one year are put together by county if they
balance (LAST). 2026 precincts still without a place are left off the precinct map; their votes are in the county's total.

A group with one 2026 precinct and one outline is that precinct, as counted. A group with up to COMBINE votes is drawn as one
precinct, its outlines joined and its votes added up: still a count. A bigger group would hide too much, so its votes are shared among
its 2024 outlines by each party's 2024 votes there, and each of those says "(est.)".
"""
import re
from collections import defaultdict

CHANGED = 1.67   # a precinct's votes against the county's change since 2024, up or down, before its lines count as moved
ENOUGH = 50      # votes a precinct needs, in one year or the other, for that test to mean anything
BALANCE = 1.35   # how far a group's votes may be from its 2024 votes, next to the county's change
LAST = 2         # the same, for what's left in a county
SLACK = 25       # or how many votes apart, for tiny groups
COMBINE = 3300   # the most votes a group can have and still be drawn as one precinct: about the state's tallest precinct

GENERIC = set("north south east west central city ward precinct prec pct the and voting district part exclave enclave".split())
# Since 2024, Sedgwick County gave six small cities codes of their own, apart from the township around them; build_ks_results.py checks
# that each one's center is inside that township's 2024 outline
SPLIT_OFF = {"an": ("Andale", "sh"), "bn": ("Bentley", "ea"), "ch": ("Cheney", "mo"), "co": ("Colwich", "un"), "eb": ("Eastborough", "mi"), "mh": ("Mount Hope", "gr")}
SAME = {"twp": "township", "indep": "independence", "indeptwp": "independence township", "crestwell": "creswell"}


def norm(name):
    words = re.sub(r"\s+", " ", name.lower().replace(",", " ")).strip().split()
    return " ".join(SAME.get(w, w) for w in words)


def keys(name, county):
    """The name without its enclave, district or part; its ward; its city or township."""
    n = norm(name)
    if county == "Sedgwick":  # codes: 217.01, ba03.02, db101. Plain numbers are Wichita
        base = n.split(".")[0]
        letters = re.match(r"[a-z]*", base).group() or "wichita"
        return base, base, SPLIT_OFF[letters][1] if letters in SPLIT_OFF else letters
    base = re.sub(r"\(.*?\)", " ", n)
    base = re.split(r" (?:exclave|enclave|part|[hscd]\d+|cc\d?|bridge)\b", base)[0].strip()
    ward = re.search(r"^(.*\bward \d+)", base)
    place = {w for w in base.split() if w not in GENERIC and len(w) > 2 and w.isalpha()}
    return " ".join(sorted(base.split())), ward.group(1) if ward else base, " ".join(sorted(place))


def match(county, now, then):
    """now: {2026 precinct: votes, or None if redacted}; then: {2024 outline: votes}. Returns (groups, unplaced): each group is
    ([2026 names], [2024 names]); unplaced is the 2026 precincts with votes and no outline."""
    a = {norm(k): k for k in now}; b = {norm(k): k for k in then}
    assert len(a) == len(now) and len(b) == len(then), (county, "two precincts with one name")
    A = {k: now[n] for k, n in a.items()}; B = {k: then[n] for k, n in b.items()}
    change = sum(v or 0 for v in A.values()) / sum(B.values())

    def near(ns, ts, times, slack):
        v, t = sum(A[k] for k in ns), sum(B[k] for k in ts) * change
        return bool(ns and ts) and (t > 0 and 1 / times <= v / t <= times or abs(v - t) <= slack)

    live = [k for k in A if A[k]]  # with votes, and not redacted
    odd = {k for k in live if k in b and max(A[k], B[k] * change) >= ENOUGH and not (B[k] and 1 / CHANGED <= A[k] / (B[k] * change) <= CHANGED)}
    left_now = {k for k in live if k not in b} | odd
    left_then = {k for k in b if (k not in a or A[k] == 0) and B[k]} | odd
    steady = {k for k in live if k in b} - odd
    key = {k: keys(a.get(k) or b[k], county) for k in set(a) | set(b)}
    groups = []
    for with_steady in (False, True):
        for step in range(3):
            places = defaultdict(lambda: (set(), set()))
            for k in left_now: places[key[k][step]][0].add(k)
            for k in left_then: places[key[k][step]][1].add(k)
            for place, (ns, ts) in sorted(places.items()):
                if not place: continue
                same = {k for k in steady if key[k][step] == place} if with_steady else set()
                if with_steady and (not same or sum(A[k] for k in ns | same) > COMBINE): continue
                if near(ns | same, ts | same, BALANCE, SLACK):
                    groups.append((ns | same, ts | same))
                    left_now -= ns; left_then -= ts; steady -= same
    only_now, only_then, both = left_now - set(b), left_then - set(a), left_now & left_then
    for more in (set(), both):
        if near(only_now | more, only_then | more, LAST, 0):
            groups.append((only_now | more, only_then | more))
            only_now = set(); left_now -= more
            break
    groups += [({k}, {k}) for k in steady | (left_now & set(b))]
    taken = [k for _, ts in groups for k in ts]
    assert len(taken) == len(set(taken)), (county, "an outline used twice")
    placed = [k for ns, _ in groups for k in ns]
    assert sorted(placed + list(only_now)) == sorted(live), (county, "a precinct lost or used twice")
    return [([a[k] for k in sorted(ns)], [b[k] for k in sorted(ts)]) for ns, ts in groups], [a[k] for k in sorted(only_now)]
