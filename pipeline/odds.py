"""v4 standings and playoff odds. Pure functions, no I/O.

Each remaining regular season week, every team scores a normal draw around its own expected
score that week (its best lineup under the board's projections and rates) with one league
wide spread (the average week to week SD of team scores this season). Higher score wins.
The season is played out many times with a fixed seed, so the same inputs give the same odds.

Seeding: with divisions, each division winner is in and seeded first (best record, then points
for), then the rest by record and points for. Without divisions, record then points for.
"""
from __future__ import annotations

import math
import statistics

import numpy as np

DEFAULT_SD = 25.0
SIMS = 10000
SEED = 20261118


def win_pct(w: int, l: int, t: int) -> float:
    g = w + l + t
    return (w + 0.5 * t) / g if g else 0.0


def weekly_sd(history: dict) -> float:
    """history: team -> [weekly points]. Average of each team's own SD, teams with 3+ games."""
    sds = [statistics.stdev(v) for v in history.values() if len(v) >= 3]
    return round(statistics.fmean(sds), 2) if sds else DEFAULT_SD


def head_to_head(mean_a: float, mean_b: float, sd: float) -> float:
    """Chance team A outscores team B in one week."""
    z = (mean_a - mean_b) / (sd * math.sqrt(2))
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def seed_order(names: list[str], wins, points, division: dict | None, n_div: int) -> list[str]:
    """Teams in seed order. wins and points are dicts name -> number (wins may include half ties)."""
    key = lambda n: (-wins[n], -points[n], n)
    if not n_div or not division:
        return sorted(names, key=key)
    winners = []
    for d in sorted({division.get(n) for n in names} - {None}):
        members = [n for n in names if division.get(n) == d]
        winners.append(sorted(members, key=key)[0])
    rest = [n for n in names if n not in winners]
    return sorted(winners, key=key) + sorted(rest, key=key)


def simulate(teams: list[str], records: dict, schedule: list[tuple[int, str, str]], means: dict, sd: float,
             playoff_teams: int, division: dict | None = None, n_div: int = 0, byes: int = 2,
             sims: int = SIMS, seed: int = SEED, focus: str | None = None) -> dict:
    """Play out the rest of the regular season many times.

    records: name -> {"wins", "losses", "ties", "pointsFor"}
    schedule: (week, team a, team b) for every remaining game
    means: (week, name) -> expected points
    focus: optional team. Its entry also gets ifWin and ifLose, its playoff pct when it wins or
    loses its game in the first remaining week (None when it has no game that week). Same draws.
    Returns name -> {"playoffPct", "byePct", "projWins", "avgSeed"}.
    """
    rng = np.random.default_rng(seed)
    idx = {n: i for i, n in enumerate(teams)}
    k = len(teams)
    base_w = np.array([records[n]["wins"] + 0.5 * records[n]["ties"] for n in teams], dtype=float)
    base_pf = np.array([records[n]["pointsFor"] for n in teams], dtype=float)
    wins = np.tile(base_w, (sims, 1))
    pf = np.tile(base_pf, (sims, 1))
    first = min((w for w, _, _ in schedule), default=None)
    focus_won = None   # per sim: did the focus team win its first remaining game
    for week, a, b in schedule:
        ia, ib = idx[a], idx[b]
        sa = rng.normal(means[(week, a)], sd, sims)
        sb = rng.normal(means[(week, b)], sd, sims)
        if focus and focus_won is None and week == first and focus in (a, b):
            focus_won = (sa > sb) if a == focus else (sb > sa)
        wins[:, ia] += sa > sb
        wins[:, ib] += sb > sa
        pf[:, ia] += sa
        pf[:, ib] += sb
    made = np.zeros(k)
    bye = np.zeros(k)
    seed_sum = np.zeros(k)
    focus_made = np.zeros(sims, dtype=bool)
    # Ties in the sort key are broken by points for, then name, the same as seed_order
    for s in range(sims):
        order = seed_order(teams, dict(zip(teams, wins[s])), dict(zip(teams, pf[s])), division, n_div)
        for pos, n in enumerate(order):
            i = idx[n]
            seed_sum[i] += pos + 1
            if pos < playoff_teams:
                made[i] += 1
                if n == focus:
                    focus_made[s] = True
            if pos < byes:
                bye[i] += 1
    # Two decimals, the resolution of 10000 sims, so the site can show 99.97 as "over 99.9%" and not as 100
    out = {n: {"playoffPct": round(100 * made[idx[n]] / sims, 2), "byePct": round(100 * bye[idx[n]] / sims, 2),
               "projWins": round(float(wins[:, idx[n]].mean()), 1), "avgSeed": round(float(seed_sum[idx[n]] / sims), 1)}
           for n in teams}
    if focus in out and focus_won is not None:
        def pct(mask):
            return round(100 * float(focus_made[mask].mean()), 2) if mask.any() else None
        out[focus]["ifWin"] = pct(focus_won)
        out[focus]["ifLose"] = pct(~focus_won)
    return out


def clinch_status(teams: list[str], records: dict, schedule: list[tuple[int, str, str]], division: dict | None,
                  n_div: int | None, playoff_teams: int) -> dict:
    """Certain playoff outcomes, from the arithmetic alone (no simulation). name -> "clinched", "eliminated" or None.

    floor = wins + half ties now. ceil = floor + games left (schedule: the unplayed games, current week included).
    Clinched: fewer than playoff_teams teams can finish ahead. C counts other teams with ceil >= floor. Any team
    that is not a division winner and finishes ahead of T is in C. Division winners can also sit ahead, at most one
    per division. A division is covered when a team known to be in it (T included) has floor >= T's floor: its winner
    ends with at least that many wins, so the winner is T or is in C and takes no extra seat. Each division that is
    not covered adds one seat, so C + seats is the most that can be seated ahead. With T's division known, that is at
    most C + (D - 1). With membership unknown every division adds a seat, C + D. Points tiebreaks are ignored.
    Eliminated: at least playoff_teams teams are sure to finish ahead (floor > ceil), and the team cannot win its
    division. With divisions, a team of unknown division is never eliminated. Without divisions that check is skipped.
    n_div None means the divisions are unknown, so every team is None.
    """
    if n_div is None:
        return {n: None for n in teams}
    left = {n: 0 for n in teams}
    for _, a, b in schedule:
        for n in (a, b):
            if n in left:
                left[n] += 1
    floor = {n: records[n]["wins"] + 0.5 * records[n]["ties"] for n in teams}
    ceil = {n: floor[n] + left[n] for n in teams}
    division = division or {}
    known = {n: division.get(n) for n in teams if division.get(n) is not None}
    n_seats = max(n_div, len(set(known.values())))   # never fewer divisions than the data shows
    out = {}
    for t in teams:
        others = [n for n in teams if n != t]
        could_pass = sum(1 for n in others if ceil[n] >= floor[t])
        covered = {d for n, d in known.items() if floor[n] >= floor[t]} if n_div else set()
        seats = n_seats - len(covered) if n_div else 0   # one possible division winner outside C per uncovered division
        if could_pass + seats < playoff_teams:
            out[t] = "clinched"
            continue
        sure_ahead = sum(1 for n in others if floor[n] > ceil[t])
        if n_div == 0:
            locked_out = True   # no divisions, so there is no division exception
        elif division.get(t) is None:
            locked_out = False  # unknown division: the division exception might apply, so never eliminated
        else:
            locked_out = any(division.get(n) == division[t] and floor[n] > ceil[t] for n in others)
        out[t] = "eliminated" if sure_ahead >= playoff_teams and locked_out else None
    return out


def playoff_byes(playoff_teams: int) -> int:
    """First round byes: enough to make the second round a power of two (6 teams -> 2 byes)."""
    if playoff_teams < 2:
        return 0
    nxt = 2 ** math.floor(math.log2(playoff_teams))
    return 0 if nxt == playoff_teams else 2 * nxt - playoff_teams
