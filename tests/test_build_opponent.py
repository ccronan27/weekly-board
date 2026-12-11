"""This week's opponent: detection, the shared lineup rules, errors, bench, and that the trade analyzer is unaffected."""
import copy
import json
from datetime import datetime, timezone

import pytest

from pipeline import build as bd
from pipeline.adapters.espn_rosters import PATH as ROSTERS_FILE
from pipeline.common import RAW

SEASON, WEEK = 2026, 14
HAVE_RAW = (RAW / str(SEASON) / str(WEEK) / "status.json").exists()
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def needs_raw(test):
    """Reads the saved raw pull, so it is a data test (pytest.ini) and skips when the cache is missing."""
    return pytest.mark.data(pytest.mark.skipif(not HAVE_RAW, reason="no cached raw data")(test))


def rec(pid, pos, points, slot="BN", eligible=True, locked=False, flags=()):
    """A player record shaped like player_record() output, enough for the lineup rules."""
    return {"id": pid, "name": pid.upper(), "pos": pos, "team": "XX", "points": points, "espn": None, "rotowire": None,
            "floor": None, "ceiling": None, "flags": list(flags), "eligible": eligible, "game": None, "injuryNotes": None,
            "locked": locked, "ppg": None, "games": None, "newsUpdated": None, "recent": [], "slot": slot}


SLOTS = ["QB", "RB", "WR", "K"]


# ---- opponent_summary: errors, fixes, gains, bench

def test_out_starter_and_empty_slot_give_errors_with_the_right_fix_and_gain():
    players = [rec("q1", "QB", 18.0, slot="START", eligible=False, flags=["OUT"]),
               rec("rb1", "RB", 12.0), rec("rb2", "RB", 5.0), rec("q2", "QB", 20.0),
               rec("w1", "WR", 9.0, slot="START"), rec("k1", "K", 8.0, slot="START")]
    o = bd.opponent_summary("Rival", 14, SLOTS, ["q1", None, "w1", "k1"], players)
    assert o["name"] == "Rival" and o["week"] == 14
    assert o["currentPoints"] == 17.0 and o["bestPoints"] == 49.0 and o["gain"] == 32.0
    out_err, empty_err = o["errors"]
    assert (out_err["kind"], out_err["slot"], out_err["player"]["id"], out_err["fix"]["id"], out_err["gain"]) == \
        ("out", "QB", "q1", "q2", 20.0)
    assert out_err["shift"] == [] and empty_err["shift"] == []
    assert (empty_err["kind"], empty_err["slot"], empty_err["player"], empty_err["fix"]["id"], empty_err["gain"]) == \
        ("empty", "RB", None, "rb1", 12.0)
    assert [s["recommended"]["id"] for s in o["slots"]] == ["q2", "rb1", "w1", "k1"]
    assert [s["changed"] for s in o["slots"]] == [True, True, False, False]
    assert len(o["moves"]) == 2 and o["moves"][0]["in"]["id"] == "q2" and o["moves"][0]["out"]["id"] == "q1"
    assert o["moves"][0]["gain"] == 20.0


def test_a_fix_that_shuffles_a_starter_names_the_bench_player_and_counts_each_gain_once():
    # RB is out. The best lineup moves the FLEX RB to RB and fills FLEX from the bench with the WR.
    # The fix is the bench WR (+9.0), not the FLEX RB who was already starting (+15.0)
    slots = ["RB", "WR", "FLEX"]
    players = [rec("rb1", "RB", 11.0, slot="START", eligible=False, flags=["OUT"]), rec("w1", "WR", 10.0, slot="START"),
               rec("rb2", "RB", 15.0, slot="START"), rec("w2", "WR", 9.0), rec("w3", "WR", 3.0)]
    o = bd.opponent_summary("Rival", 14, slots, ["rb1", "w1", "rb2"], players)
    assert [s["recommended"]["id"] for s in o["slots"]] == ["rb2", "w1", "w2"]
    (e,) = o["errors"]
    assert (e["kind"], e["slot"], e["fix"]["id"], e["gain"]) == ("out", "RB", "w2", 9.0)
    assert [(x["player"]["id"], x["slot"]) for x in e["shift"]] == [("rb2", "RB")]
    assert o["better"] == [] and o["gain"] == 9.0
    assert sum(x["gain"] for x in o["errors"]) + sum(m["gain"] for m in o["better"]) == o["gain"]


def test_better_lists_only_what_is_left_after_the_mistakes():
    players = [rec("q1", "QB", 18.0, slot="START", eligible=False, flags=["OUT"]), rec("q2", "QB", 20.0),
               rec("rb1", "RB", 12.0), rec("rb2", "RB", 5.0, slot="START"), rec("w1", "WR", 9.0, slot="START"),
               rec("k1", "K", 8.0, slot="START")]
    o = bd.opponent_summary("Rival", 14, SLOTS, ["q1", "rb2", "w1", "k1"], players)
    assert [(m["in"]["id"], m["out"]["id"], m["slot"], m["gain"]) for m in o["better"]] == [("rb1", "rb2", "RB", 7.0)]
    assert sum(x["gain"] for x in o["errors"]) + sum(m["gain"] for m in o["better"]) == o["gain"] == 27.0


def test_locked_out_starter_is_an_error_with_no_fix_and_locked_bench_cannot_come_in():
    players = [rec("q1", "QB", 18.0, slot="START", eligible=False, locked=True, flags=["OUT"]),
               rec("q2", "QB", 20.0), rec("rb1", "RB", 12.0, locked=True), rec("rb2", "RB", 5.0, slot="START"),
               rec("w1", "WR", 9.0, slot="START"), rec("k1", "K", 8.0, slot="START")]
    o = bd.opponent_summary("Rival", 14, SLOTS, ["q1", "rb2", "w1", "k1"], players)
    assert [s["recommended"]["id"] for s in o["slots"]] == ["q1", "rb2", "w1", "k1"], "locked starter keeps QB, locked bench stays out"
    assert len(o["errors"]) == 1
    e = o["errors"][0]
    assert (e["kind"], e["slot"], e["player"]["id"], e["fix"], e["gain"]) == ("out", "QB", "q1", None, 0.0)


def test_bench_lists_eligible_first_then_points_then_name():
    players = [rec("q1", "QB", 18.0, slot="START"), rec("rb1", "RB", 12.0), rec("rb2", "RB", 5.0), rec("q2", "QB", 20.0),
               rec("ir1", "WR", 30.0, slot="IR", flags=["IR"]), rec("k1", "K", 8.0, slot="START"), rec("w1", "WR", 9.0, slot="START")]
    o = bd.opponent_summary("Rival", 14, SLOTS, ["q1", None, "w1", "k1"], players)
    assert [b["id"] for b in o["bench"]] == ["q2", "rb1", "rb2", "ir1"], "the IR player has the most points but is ineligible"
    assert o["bench"][-1]["eligible"] is False


def test_opponent_summary_leaves_the_records_untouched():
    players = [rec("q1", "QB", 18.0, slot="START"), rec("ir1", "WR", 20.0, slot="IR"), rec("w1", "WR", 9.0, slot="START"),
               rec("k1", "K", 8.0, slot="START")]
    before = copy.deepcopy(players)
    bd.opponent_summary("Rival", 14, SLOTS, ["q1", None, "w1", "k1"], players)
    assert players == before, "the shared team_recs records must not change"


def test_user_path_still_marks_ir_ineligible_on_the_records_it_is_given():
    players = [rec("ir1", "WR", 20.0, slot="IR"), rec("w1", "WR", 9.0, slot="START")]
    ev = bd.evaluate_lineup(["WR"], ["w1"], players)
    assert players[0]["eligible"] is False and "IR" in players[0]["flags"]
    assert ev["rec"] == ["w1"] and ev["cur_total"] == 9.0


# ---- find_opponent

SLEEPER = {"platform": "sleeper", "key": "x"}
ESPN = {"platform": "espn", "key": "y"}


def test_sleeper_opponent_is_the_other_roster_with_the_same_matchup_id():
    norm = {"teams": [{"rosterId": 1, "teamName": "Mine", "isMine": True},
                      {"rosterId": 2, "teamName": "Their team ", "isMine": False},
                      {"rosterId": 3, "teamName": "Bye guy", "isMine": False}],
            "matchups": {"14": [{"rosterId": 1, "matchupId": 4}, {"rosterId": 2, "matchupId": 4},
                                {"rosterId": 3, "matchupId": None}],
                         "15": [{"rosterId": 1, "matchupId": None}, {"rosterId": 3, "matchupId": 7}]}}
    assert bd.find_opponent(SLEEPER, 14, norm, None, 14) == "Their team "
    assert bd.find_opponent(SLEEPER, 15, norm, None, 14) is None, "your bye"
    assert bd.find_opponent(SLEEPER, 16, norm, None, 14) is None, "no matchups for the week"


def test_espn_opponent_is_the_other_side_of_your_schedule_row_either_way():
    rosters = {"teams": [{"teamId": 14, "name": "Mine"}, {"teamId": 7, "name": "QWOP"}, {"teamId": 3, "name": "Other"}],
               "schedule": [{"week": 14, "homeTeamId": 14, "awayTeamId": 7},
                            {"week": 15, "homeTeamId": 3, "awayTeamId": 14},
                            {"week": 16, "homeTeamId": 3, "awayTeamId": 9}]}
    assert bd.find_opponent(ESPN, 14, None, rosters, 14) == "QWOP", "home side"
    assert bd.find_opponent(ESPN, 15, None, rosters, 14) == "Other", "away side"
    assert bd.find_opponent(ESPN, 13, None, rosters, 14) is None, "no row for the week"
    assert bd.find_opponent(ESPN, 16, None, rosters, 14) is None, "your team is not in the row"
    assert bd.find_opponent(ESPN, 14, None, {"teams": rosters["teams"], "schedule": []}, 14) is None, "no schedule data"
    assert bd.find_opponent(ESPN, 14, None, None, 14) is None


# ---- opponent_block: any failure in the opponent path gives None and a log line, never a failed build

def _sleeper_week(starters):
    norm = {"teams": [{"rosterId": 1, "teamName": "Mine", "isMine": True, "starters": ["w1"]},
                      {"rosterId": 2, "teamName": "Rival", "isMine": False, "starters": starters}],
            "matchups": {"14": [{"rosterId": 1, "matchupId": 4}, {"rosterId": 2, "matchupId": 4}]}}
    recs = {"Rival": [rec("q1", "QB", 18.0, slot="START"), rec("w2", "WR", 9.0, slot="START"),
                      rec("k1", "K", 8.0, slot="START"), rec("rb1", "RB", 12.0, slot="START")]}
    return norm, recs


def test_opponent_block_builds_the_summary_for_a_sleeper_game():
    norm, recs = _sleeper_week(["q1", "rb1", "w2", "k1"])
    o = bd.opponent_block(SLEEPER, 14, norm, None, 14, SLOTS, recs)
    assert o["name"] == "Rival" and o["currentPoints"] == 47.0 and o["errors"] == []


def test_opponent_starter_with_no_record_gives_none_not_a_crash(capsys):
    norm, recs = _sleeper_week(["q1", "ghost", "w2", "k1"])   # a starter id that has no player record
    with pytest.raises(KeyError):
        bd.opponent_summary("Rival", 14, SLOTS, bd._sleeper_current(SLOTS, ["q1", "ghost", "w2", "k1"]), recs["Rival"])
    assert bd.opponent_block(SLEEPER, 14, norm, None, 14, SLOTS, recs) is None
    assert "opponent skipped, KeyError" in capsys.readouterr().err


def test_opponent_block_survives_a_malformed_schedule(capsys):
    rosters = {"teams": [{"teamId": 14, "name": "Mine"}], "schedule": [{"week": 14}]}   # row with no team ids
    assert bd.opponent_block(ESPN, 14, None, rosters, 14, SLOTS, {}) is None
    assert "opponent skipped" in capsys.readouterr().err


# ---- real cached data (week 14)

@pytest.fixture(scope="module")
def built_w14(tmp_path_factory):
    out = tmp_path_factory.mktemp("opp")
    res = bd.build(SEASON, WEEK, out_dir=out, save_idmap=False, now=NOW, recommended_root=out / "rec")
    return out, res


@needs_raw
def test_hwh_opponent_is_green_room_and_best_matches_the_standings_projection(built_w14):
    res = built_w14[1]
    o = res["leagues"]["hwh"]["opponent"]
    assert o["name"] == "Green room special ", "name kept exactly as the standings use it"
    mine = next(g for g in res["leagues"]["hwh"]["standings"]["myGames"] if g["week"] == WEEK)
    assert mine["opp"] == o["name"]
    assert abs(o["bestPoints"] - mine["oppMean"]) <= 0.5
    assert o["gain"] == round(o["bestPoints"] - o["currentPoints"], 1) and o["gain"] >= 0


@needs_raw
def test_espn_opponent_is_found_and_every_league_carries_the_key(built_w14):
    res = built_w14[1]
    assert res["leagues"]["fantasizing"]["opponent"]["name"] == "QWOP"
    for k, o in res["leagues"].items():
        assert "opponent" in o, k
        assert set(o["opponent"]) >= {"name", "week", "currentPoints", "bestPoints", "gain", "slots", "moves", "errors", "better", "bench"}, k


@needs_raw
def test_no_game_means_no_opponent():
    raw = bd.load_raw(SEASON, WEEK)
    rosters = json.loads(ROSTERS_FILE.read_text())
    assert bd.find_opponent(SLEEPER, 15, raw["leagues"]["hwh"], None, 14) is None, "no week 15 matchups in the cache"
    assert bd.find_opponent(ESPN, 15, None, rosters, 14) is None, "no week 15 rows in the roster file"


@needs_raw
def test_trade_file_and_your_lineup_are_identical_with_and_without_the_opponent(built_w14, tmp_path, monkeypatch):
    out_on, _ = built_w14
    monkeypatch.setattr(bd, "find_opponent", lambda *a, **k: None)
    out_off = tmp_path / "off"
    res_off = bd.build(SEASON, WEEK, out_dir=out_off, save_idmap=False, now=NOW, recommended_root=tmp_path / "rec")
    assert all(o["opponent"] is None for o in res_off["leagues"].values())
    for k in res_off["leagues"]:
        trade_on = json.loads((out_on / f"trade-{k}.json").read_text())
        trade_off = json.loads((out_off / f"trade-{k}.json").read_text())
        trade_on.pop("generatedAt"), trade_off.pop("generatedAt")
        assert trade_on == trade_off, k
        on = json.loads((out_on / f"{k}.json").read_text())
        off = json.loads((out_off / f"{k}.json").read_text())
        for field in ("lineup", "roster", "standings", "waivers"):
            assert on[field] == off[field], (k, field)


@needs_raw
def test_build_publishes_every_league_when_the_opponent_path_fails(tmp_path, monkeypatch, capsys):
    def boom(*a, **k):
        raise KeyError("ghost")
    monkeypatch.setattr(bd, "opponent_summary", boom)
    res = bd.build(SEASON, WEEK, out_dir=tmp_path / "out", save_idmap=False, now=NOW, recommended_root=tmp_path / "rec")
    assert set(res["leagues"]) == {"hwh", "chicago-dynasty", "fantasizing"}
    assert all(o["opponent"] is None for o in res["leagues"].values())
    assert all(json.loads((tmp_path / "out" / f"{k}.json").read_text())["opponent"] is None for k in res["leagues"])
    assert capsys.readouterr().err.count("opponent skipped, KeyError") == 3


@needs_raw
def test_espn_division_count_without_members_flags_only_sound_clinches(tmp_path):
    """The live ESPN pull now carries a division count but no members. Seeds and odds ignore divisions there,
    so standings.divisions stays 0 (the page would otherwise say division winners take the top seeds), the
    seed order is unchanged, and nobody is marked eliminated."""
    rosters = json.loads(ROSTERS_FILE.read_text())
    base = bd.build(SEASON, WEEK, out_dir=tmp_path / "a", save_idmap=False, now=NOW, recommended_root=tmp_path / "ra")
    rosters["settings"]["divisions"] = 2
    path = tmp_path / "rosters.json"
    path.write_text(json.dumps(rosters))
    res = bd.build(SEASON, WEEK, out_dir=tmp_path / "b", rosters_path=path, save_idmap=False, now=NOW, recommended_root=tmp_path / "rb")
    st, st0 = res["leagues"]["fantasizing"]["standings"], base["leagues"]["fantasizing"]["standings"]
    assert st["divisions"] == 0
    assert [t["name"] for t in st["teams"]] == [t["name"] for t in st0["teams"]]
    assert all(t["clinch"] in (None, "clinched") for t in st["teams"])
    assert all(t["byeStatus"] is None for t in st["teams"])   # no members and no playoff elimination, so no bye claim
