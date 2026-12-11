"""v4 playoff odds: seeding rules and simulation sanity on small leagues."""
import pytest

from pipeline import odds


def rec(w, l, pf, t=0):
    return {"wins": w, "losses": l, "ties": t, "pointsFor": pf}


def test_seed_order_record_then_points():
    wins = {"A": 7, "B": 7, "C": 8}
    pts = {"A": 1000, "B": 1100, "C": 900}
    assert odds.seed_order(["A", "B", "C"], wins, pts, None, 0) == ["C", "B", "A"]


def test_division_winners_seed_first():
    wins = {"A": 9, "B": 8, "C": 6, "D": 7}
    pts = {k: 1000 for k in wins}
    div = {"A": 1, "B": 1, "C": 2, "D": 2}
    # B (8 wins) loses the division to A and drops below division winner D (7 wins)
    assert odds.seed_order(list(wins), wins, pts, div, 2) == ["A", "D", "B", "C"]


def test_playoff_byes():
    assert odds.playoff_byes(6) == 2 and odds.playoff_byes(4) == 0 and odds.playoff_byes(8) == 0
    assert odds.playoff_byes(12) == 4 and odds.playoff_byes(10) == 6 and odds.playoff_byes(1) == 0


def test_head_to_head_symmetry_and_direction():
    assert odds.head_to_head(100, 100, 25) == pytest.approx(0.5)
    assert odds.head_to_head(120, 100, 25) > 0.7
    assert odds.head_to_head(120, 100, 25) + odds.head_to_head(100, 120, 25) == pytest.approx(1.0)


def test_weekly_sd_needs_three_games():
    assert odds.weekly_sd({"A": [100, 120]}) == odds.DEFAULT_SD
    assert odds.weekly_sd({"A": [100, 120, 110], "B": [90, 90, 90]}) == pytest.approx(5.0)


def league():
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(9, 1, 1200), "B": rec(5, 5, 1000), "C": rec(5, 5, 990), "D": rec(1, 9, 800)}
    schedule = [(11, "A", "D"), (11, "B", "C"), (12, "A", "B"), (12, "C", "D")]
    means = {(w, n): m for w in (11, 12) for n, m in (("A", 130), ("B", 110), ("C", 110), ("D", 90))}
    return teams, records, schedule, means


def test_simulation_is_deterministic_and_sane():
    teams, records, schedule, means = league()
    a = odds.simulate(teams, records, schedule, means, 25, 2, sims=2000)
    b = odds.simulate(teams, records, schedule, means, 25, 2, sims=2000)
    assert a == b                                              # fixed seed
    assert a["A"]["playoffPct"] == 100.0                       # 9 wins, nobody can catch up in 2 games
    assert a["D"]["playoffPct"] == 0.0                         # 1 win, can reach 3 at most
    assert 0 < a["B"]["playoffPct"] < 100 and 0 < a["C"]["playoffPct"] < 100
    assert sum(t["playoffPct"] for t in a.values()) == pytest.approx(200.0, abs=0.2)   # two spots
    assert a["A"]["projWins"] == pytest.approx(9 + 2 * 0.6, abs=0.6)


def test_focus_reports_if_win_and_if_lose_on_the_same_draws():
    teams, records, schedule, means = league()
    plain = odds.simulate(teams, records, schedule, means, 25, 2, sims=4000)
    r = odds.simulate(teams, records, schedule, means, 25, 2, sims=4000, focus="B")
    assert "ifWin" not in plain["B"]                          # no focus, output unchanged
    assert r["B"]["playoffPct"] == plain["B"]["playoffPct"]   # same draws, same odds
    assert r["B"]["ifWin"] >= r["B"]["ifLose"]
    assert r["B"]["ifLose"] <= r["B"]["playoffPct"] <= r["B"]["ifWin"]
    assert all("ifWin" not in v for k, v in r.items() if k != "B")


def test_bye_pct_counts_top_seeds_only():
    teams, records, schedule, means = league()
    r = odds.simulate(teams, records, schedule, means, 25, 3, byes=1, sims=1000)
    assert r["A"]["byePct"] == 100.0 and sum(t["byePct"] for t in r.values()) == pytest.approx(100.0, abs=0.2)


# ---------------------------------------------------------------- clinched and eliminated (arithmetic, no sims)

def test_clinched_and_eliminated_without_divisions():
    # A can finish no lower than 11 and nobody else reaches 10. B and C can both still reach 6 or 7, D tops out at 2.
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(10, 2, 1200), "B": rec(6, 6, 1000), "C": rec(5, 7, 990), "D": rec(1, 11, 800)}
    schedule = [(13, "A", "D"), (13, "B", "C")]
    got = odds.clinch_status(teams, records, schedule, None, 0, 2)
    assert got == {"A": "clinched", "B": None, "C": None, "D": "eliminated"}


def test_tie_possible_blocks_clinch():
    # B can finish 4-0 and tie A's 4-0, so A is not clinched with one spot
    teams = ["A", "B", "C"]
    records = {"A": rec(4, 0, 900), "B": rec(3, 0, 800), "C": rec(0, 3, 500)}
    schedule = [(14, "B", "C")]
    assert odds.clinch_status(teams, records, schedule, None, 0, 1)["A"] is None


def test_no_tie_possible_clinches():
    # Same as above, but B has only 2 wins, so B's best finish is 3 and A's 4 is safe
    teams = ["A", "B", "C"]
    records = {"A": rec(4, 0, 900), "B": rec(2, 0, 800), "C": rec(0, 3, 500)}
    schedule = [(14, "B", "C")]
    assert odds.clinch_status(teams, records, schedule, None, 0, 1)["A"] == "clinched"


def test_tie_in_floor_is_not_sure_ahead():
    # A's floor equals B's ceiling, so B is not guaranteed ahead of A and nobody is eliminated
    teams = ["A", "B", "C"]
    records = {"A": rec(4, 0, 900), "B": rec(3, 0, 800), "C": rec(0, 3, 500)}
    schedule = [(14, "B", "C")]
    got = odds.clinch_status(teams, records, schedule, None, 0, 1)
    assert got["B"] is None and got["C"] == "eliminated"


def test_zero_games_left_is_settled_by_record():
    teams = ["A", "B", "C"]
    records = {"A": rec(5, 0, 900), "B": rec(3, 2, 800), "C": rec(1, 4, 500)}
    got = odds.clinch_status(teams, records, [], None, 0, 1)
    assert got == {"A": "clinched", "B": "eliminated", "C": "eliminated"}


def test_ties_count_half_a_win():
    teams = ["A", "B"]
    records = {"A": rec(3, 0, 900, t=2), "B": rec(4, 0, 800)}   # A floor 4, B floor 4, nothing left
    got = odds.clinch_status(teams, records, [], None, 0, 1)
    assert got == {"A": None, "B": None}   # both at 4, each can finish first


def test_divisions_add_a_seat_to_the_clinch_check():
    # Without divisions A is clinched with 2 spots. With 2 divisions and unknown membership, a division winner
    # could sit above A, so the count keeps the extra seat and A is not clinched. A is 5-0, so with known
    # membership only the other division adds a seat (0 + 1 < 2) and A is clinched.
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(5, 0, 900), "B": rec(4, 1, 800), "C": rec(3, 2, 700), "D": rec(0, 5, 500)}
    assert odds.clinch_status(teams, records, [], None, 0, 2)["A"] == "clinched"
    div = {"A": 1, "B": 1, "C": 2, "D": 2}
    assert odds.clinch_status(teams, records, [], div, 2, 2)["A"] == "clinched"
    assert odds.clinch_status(teams, records, [], {"B": 1, "C": 2, "D": 2}, 2, 2)["A"] is None


def test_known_division_clinch_does_not_count_its_own_division_twice():
    # 3 spots, 2 divisions. Only C can finish ahead of A (5-0 ties it, and B is stuck at 4). Any winner of A's
    # division is A or B, so it is already counted or is A, and only the other division adds a seat: 1 + (2 - 1) < 3.
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(5, 0, 900), "B": rec(4, 1, 800), "C": rec(5, 0, 700), "D": rec(2, 3, 500)}
    div = {"A": 1, "B": 1, "C": 2, "D": 2}
    assert odds.clinch_status(teams, records, [], div, 2, 3)["A"] == "clinched"


def test_unknown_division_keeps_the_extra_seat_so_same_case_is_not_clinched():
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(5, 0, 900), "B": rec(4, 1, 800), "C": rec(5, 0, 700), "D": rec(2, 3, 500)}
    assert odds.clinch_status(teams, records, [], {}, 2, 3)["A"] is None          # membership unknown: C + D = 3
    assert odds.clinch_status(teams, records, [], None, 2, 3)["A"] is None
    # A's division is missing, but C (5-0) is known to be in division 2, so division 2's winner has at least 5 wins
    # and is A or is in C. Only division 1 can seat a winner outside C: 1 + 1 < 3.
    assert odds.clinch_status(teams, records, [], {"B": 1, "C": 2, "D": 2}, 2, 3)["A"] == "clinched"
    # With C's division unknown too, no division is covered: 1 + 2 = 3, not clinched
    assert odds.clinch_status(teams, records, [], {"B": 1, "D": 2}, 2, 3)["A"] is None


def test_a_division_led_at_or_above_t_takes_no_extra_seat():
    # HWH week 14: 6 spots, 2 divisions, one week left. Scatt Pack (8-5, division 2) can be caught by 5 teams.
    # Division 1 is led by a 12-1 team, so its winner ends with 12 or more wins and is one of those 5. Division 2's
    # winner is Scatt Pack or one of those 5 too. So at most 5 teams sit ahead: 5 + 0 < 6, clinched.
    teams = ["S1", "O1", "G1", "K1", "Z1", "T1", "P2", "L2", "R2", "A2", "C2", "J2"]
    w = {"S1": 12, "O1": 11, "G1": 8, "K1": 7, "Z1": 5, "T1": 1, "P2": 8, "L2": 7, "R2": 6, "A2": 6, "C2": 6, "J2": 1}
    records = {n: rec(w[n], 13 - w[n], 1000) for n in teams}
    div = {n: int(n[1]) for n in teams}
    schedule = [(14, teams[i], teams[i + 1]) for i in range(0, 12, 2)]
    got = odds.clinch_status(teams, records, schedule, div, 2, 6)
    assert got["P2"] == "clinched" and got["G1"] == "clinched"
    assert got["L2"] is None   # 7-6: six teams can finish at or above it
    # If division 1's best team were below 8 wins, the rule could not place its winner among those 5, so division 1
    # keeps its seat: 5 + 1 = 6, not clinched
    low = dict(records, S1=rec(7, 6, 1000), O1=rec(7, 6, 1000), G1=rec(7, 6, 1000))
    assert odds.clinch_status(teams, low, schedule, div, 2, 6)["P2"] is None


def test_divisions_clinch_and_division_elimination():
    # 3 playoff spots, 2 divisions, no games left. A is clinched: nobody can pass it. B has only A able to pass it.
    # C has A and B able to pass it, but both divisions are covered (A leads division 1, C itself is in division 2),
    # so no winner sits ahead from outside those two: 2 + 0 < 3. C has in fact won its division.
    # D has 3 teams sure ahead, and C in its own division is ahead of it, so D is eliminated.
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(5, 0, 900), "B": rec(4, 1, 800), "C": rec(3, 2, 700), "D": rec(0, 5, 500)}
    div = {"A": 1, "B": 1, "C": 2, "D": 2}
    got = odds.clinch_status(teams, records, [], div, 2, 3)
    assert got == {"A": "clinched", "B": "clinched", "C": "clinched", "D": "eliminated"}


def test_division_winner_exception_blocks_elimination():
    # E is 1-8 with three teams ahead of it, but E is alone in its division, so it can still win the division
    teams = ["A", "B", "C", "E"]
    records = {"A": rec(9, 0, 1200), "B": rec(8, 1, 1100), "C": rec(7, 2, 1000), "E": rec(1, 8, 700)}
    div = {"A": 1, "B": 1, "C": 2, "E": 3}
    assert odds.clinch_status(teams, records, [], div, 3, 2)["E"] is None
    # Same record, but E shares A's division, and A is ahead of it, so E cannot win the division
    div_same = {"A": 1, "B": 1, "C": 2, "E": 1}
    assert odds.clinch_status(teams, records, [], div_same, 2, 2)["E"] == "eliminated"


def test_unknown_divisions_never_eliminate():
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(9, 0, 1200), "B": rec(8, 1, 1100), "C": rec(7, 2, 1000), "D": rec(1, 8, 700)}
    got = odds.clinch_status(teams, records, [], {}, 2, 2)   # divisions exist but membership is unknown
    assert got["D"] is None
    got = odds.clinch_status(teams, records, [], {"A": 1, "B": 1, "C": 2}, 2, 2)   # D's division is missing
    assert got["D"] is None
    assert got["A"] == "clinched"   # A is 9-0 and its own division is known: 0 + 1 < 2


def test_unknown_division_count_gives_none_for_every_team():
    teams = ["A", "B", "C", "D"]
    records = {"A": rec(10, 2, 1200), "B": rec(6, 6, 1000), "C": rec(5, 7, 990), "D": rec(1, 11, 800)}
    schedule = [(13, "A", "D"), (13, "B", "C")]
    got = odds.clinch_status(teams, records, schedule, None, None, 2)
    assert got == {"A": None, "B": None, "C": None, "D": None}


def test_odds_keep_two_decimals_so_near_certain_is_not_rounded_to_100():
    # A loses only when B wins the head to head (then B wins the tiebreak on points). That is about 2 in 10000 sims.
    records = {"A": rec(6, 4, 1000), "B": rec(5, 5, 1000)}
    r = odds.simulate(["A", "B"], records, [(11, "A", "B")], {(11, "A"): 215, (11, "B"): 100}, 25, 1, focus="A")
    assert 99.95 <= r["A"]["playoffPct"] < 100 and 0 < r["B"]["playoffPct"] <= 0.05
    assert r["A"]["playoffPct"] + r["B"]["playoffPct"] == pytest.approx(100.0)
