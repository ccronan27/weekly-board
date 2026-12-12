"""Lineup view helpers in site/app.js (docs/UX_PLAN.md S2). Node runs the pure functions, the same way tests/test_states.py does."""
import json
import shutil
import subprocess

import pytest

from pipeline.common import ROOT

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="needs node")


def _node(js: str):
    app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
    assert app.endswith("\nmain();\n")
    src = app[: -len("main();\n")] + js
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_css_is_one_block_per_section_with_layout_last():
    css = (ROOT / "site" / "style.css").read_text(encoding="utf-8")
    sections = ["Band: title", "Scoreboard: this week", "Player rows", "Trades", "Standings and Shotguns", "Waivers:", "All view", "Layout\n", "Sticky bar"]
    for s in sections:
        assert css.count("-- " + s) == 1, s
    assert css.index("-- Layout\n") > css.index("-- All view")   # layout overrides come after the pieces they arrange


@needs_node
def test_upside_options_follow_the_slot_rules_and_skip_locked_and_out_players():
    got = _node("""
const slots = [
  {slot: "QB", recommended: {name: "QB1", pos: "QB", ceiling: 20}},
  {slot: "FLEX", recommended: {name: "WR1", pos: "WR", ceiling: 17.6}},
  {slot: "FLEX", recommended: {name: "RB1", pos: "RB", ceiling: 15, locked: true}},
  {slot: "K", recommended: {name: "K1", pos: "K", ceiling: 9}},
];
const bench = [
  {name: "WR bench", pos: "WR", ceiling: 24.1, eligible: true},
  {name: "TE bench", pos: "TE", ceiling: 19, eligible: true},
  {name: "QB bench", pos: "QB", ceiling: 30, eligible: true},
  {name: "RB out", pos: "RB", ceiling: 40, eligible: false},
  {name: "RB locked", pos: "RB", ceiling: 40, eligible: true, locked: true},
  {name: "K bench", pos: "K", ceiling: 9, eligible: true},
  {name: "No range", pos: "WR", eligible: true},
];
console.log(JSON.stringify({
  canFlex: [canFill("FLEX", "RB"), canFill("FLEX", "TE"), canFill("FLEX", "QB"), canFill("FLEX", "K")],
  canSuper: [canFill("SUPER_FLEX", "QB"), canFill("SUPER_FLEX", "DEF")],
  own: [canFill("K", "K"), canFill("QB", "RB")],
  out: upsideOptions(slots, bench).map(o => [o.player.name, o.starter.name, o.slot]),
}));""")
    assert got["canFlex"] == [True, True, False, False]
    assert got["canSuper"] == [True, False]
    assert got["own"] == [True, False]
    # Biggest gap first: QB bench (30 vs 20 at QB), WR bench (24.1 vs 17.6 at FLEX), TE bench (19 vs 17.6 at FLEX).
    # The K bench player ties the K starter, so it is not an upside. The locked RB starter is never replaced.
    # The RB out and RB locked players are not eligible, and "No range" has no ceiling.
    assert got["out"] == [["QB bench", "QB1", "QB"], ["WR bench", "WR1", "FLEX"], ["TE bench", "WR1", "FLEX"]]


@needs_node
def test_upside_options_list_at_most_three_biggest_gaps_first():
    got = _node("""
const slots = [{slot: "FLEX", recommended: {name: "Low", pos: "WR", ceiling: 5}}];
const bench = [1, 2, 3, 4].map(i => ({name: "P" + i, pos: "RB", ceiling: 5 + i, eligible: true}));
console.log(JSON.stringify(upsideOptions(slots, bench).map(o => o.player.name)));""")
    assert got == ["P4", "P3", "P2"]


@needs_node
def test_bench_split_puts_playable_first():
    got = _node("""
const list = [
  {name: "a", eligible: true, flags: []},
  {name: "b", eligible: true, flags: ["QUESTIONABLE"]},
  {name: "c", eligible: false, flags: ["BYE"]},
  {name: "d", eligible: true, flags: ["OUT"]},
  {name: "e", eligible: true, flags: ["IR"], slot: "BN"},
  {name: "f", eligible: true, flags: [], slot: "IR"},
  {name: "g", eligible: false, flags: [], slot: "TAXI"},
];
const s = benchSplit(list);
console.log(JSON.stringify({p: s.playable.map(p => p.name), o: s.out.map(p => p.name)}));""")
    assert got == {"p": ["a", "b"], "o": ["c", "d", "e", "f", "g"]}


@needs_node
def test_close_call_within_two_points_only():
    got = _node("""
const nb = {name: "Tre Tucker", points: 8.3};
const st = (points, extra) => ({recommended: Object.assign({name: "Starter", points, eligible: true}, extra || {}), nextBest: nb});
console.log(JSON.stringify({
  close: closeCallText(st(9.9)),
  edge: closeCallText(st(10.3)),
  far: closeCallText(st(12)),
  under: closeCallText(st(8.0)),
  locked: closeCallText(st(9.9, {locked: true})),
  none: closeCallText({recommended: {name: "x", points: 9, eligible: true}, nextBest: null}),
  out: closeCallText({recommended: {name: "x", points: 9, eligible: false}, nextBest: nb}),
}));""")
    assert got["close"] == "Close call. Next best Tre Tucker, 1.6 behind."
    assert got["edge"] == "Close call. Next best Tre Tucker, 2.0 behind."
    assert got["far"] == "" and got["under"] == "" and got["locked"] == "" and got["none"] == "" and got["out"] == ""


@needs_node
def test_relative_time_for_the_injury_note():
    got = _node("""
const now = Date.parse("2026-11-19T20:00:00Z");
console.log(JSON.stringify([
  relativeAgo("2026-11-19T17:00:00Z", now), relativeAgo("2026-11-17T20:00:00Z", now),
  relativeAgo("2026-11-19T19:30:00Z", now), relativeAgo("2026-11-19T19:59:50Z", now),
  relativeAgo("2026-11-19T21:00:00Z", now), relativeAgo(null, now), relativeAgo("nonsense", now),
]));""")
    assert got == ["updated 3h ago", "updated 2d ago", "updated 30m ago", "updated just now", "updated just now", "", ""]


@needs_node
def test_backup_lines_say_what_to_do_and_when_it_is_late():
    got = _node("""
const kick = "2026-11-22T21:25Z";
console.log(JSON.stringify({
  backup: backupLines({backup: {name: "Tre Tucker", points: 8.3, kickoff: kick}, lateRisk: false}),
  none: backupLines({backup: null, lateRisk: false}),
  late: backupLines({backup: {name: "Josh Cameron", points: 3.1, kickoff: "2026-11-22T18:00Z"}, lateRisk: true}),
  lateNoTime: backupLines({backup: {name: "X", points: null, kickoff: null}, lateRisk: true}),
  old: backupLines({player: "x"}),
}));""")
    # The time comes from the backup kickoff through shortWhen, so check its shape, not the exact characters
    assert len(got["backup"]) == 1 and got["backup"][0]["late"] is False
    assert got["backup"][0]["text"].startswith("If he sits, start Tre Tucker (8.3, ") and got["backup"][0]["text"].endswith(").")
    assert got["none"] == [{"text": "No eligible backup on your bench.", "late": False}]
    assert got["late"][0]["text"].startswith("If he sits, start Josh Cameron (3.1, ")
    assert len(got["late"]) == 2 and got["late"][1]["late"] is True
    # The late line names the backup's kickoff and says when to decide. Without a time it stays plain.
    assert got["late"][1]["text"].startswith("No backup left after ") and got["late"][1]["text"].endswith(". Decide before then.")
    assert got["lateNoTime"][0]["text"] == "If he sits, start X."
    assert got["lateNoTime"][1]["text"] == "No backup left if he is ruled out late."
    assert got["old"] == []


@needs_node
def test_this_week_game_odds_and_colors():
    got = _node("""
const league = {week: 11, standings: {myGames: [
  {week: 10, opp: "Old", winPct: 50, myMean: 1, oppMean: 1},
  {week: 11, opp: "Olav é Trois ", myMean: 124.6, oppMean: 145.8, winPct: 27.7, ifWin: 80.5, ifLose: 47.6},
]}};
const g = thisGame(league);
console.log(JSON.stringify({
  opp: g.opp, none: thisGame({week: 12, standings: league.standings}), noStd: thisGame({week: 11, standings: null}),
  cls: [winClass(60), winClass(59.9), winClass(40), winClass(40.1), winClass(undefined)],
  pct: [pctText(27.7), pctText(80.5), pctText(undefined)],
  odds: oddsText(g), oneSide: oddsText({ifWin: 12.4}), noOdds: oddsText({}),
  clinched: oddsText(g, "clinched"), eliminated: oddsText({}, "eliminated"), either: oddsText({ifWin: 99.8, ifLose: 99.8}),
  noStatus: oddsText(g, null), pcts: [pct(40), pct(5.2), pct(99.8), pct(12.34), pct(0.41), pct(0.001), pct(100), pct(99.96), pct(0), pct(undefined)],
  same: oddsText({ifWin: 100, ifLose: 99.8}), sameLow: oddsText({ifWin: 0.2, ifLose: 0.2}), close: oddsText({ifWin: 81.4, ifLose: 80.6}),
}));""")
    assert got["opp"] == "Olav é Trois "
    assert got["none"] is None and got["noStd"] is None
    assert got["cls"] == ["good", "", "bad", "", ""]
    assert got["pct"] == ["28%", "81%", ""]
    assert got["odds"] == "Playoff odds 80.5% with a win, 47.6% with a loss."
    assert got["oneSide"] == "Playoff odds 12.4% with a win." and got["noOdds"] == ""
    assert got["clinched"] == "Playoff berth clinched." and got["eliminated"] == "Eliminated from playoff contention."
    assert got["either"] == "Your playoff odds are 99.8% either way." and got["noStatus"] == got["odds"]
    # 100 and 0 are not settled here, so they read "over 99.9%" and "under 0.01%"
    assert got["pcts"] == ["40.0%", "5.20%", "99.8%", "12.3%", "0.41%", "under 0.01%", "over 99.9%", "over 99.9%", "under 0.01%", "n/a"]
    # When win and loss format to the same pct string, the odds do not depend on the game
    assert got["same"] == "Playoff odds over 99.9% with a win, 99.8% with a loss."   # 99.8 and 100 differ at 3 figures
    assert got["sameLow"] == "Your playoff odds are 0.2% either way."
    assert got["close"] == "Playoff odds 81.4% with a win, 80.6% with a loss."  # both round to 81 but not at 3 figures


@needs_node
def test_recap_parts_hide_when_null():
    got = _node("""
console.log(JSON.stringify({
  full: recapLines({week: 13, actual: 143.6, optimal: 144.1, recommended: 140.2}),
  same: recapLines({week: 13, actual: 143.6, optimal: 144.1, recommended: 143.6}),
  noOptimal: recapLines({week: 13, actual: 143.6, optimal: null, recommended: 140.2}),
  hindsight: recapLines({week: 10, actual: null, optimal: 157.8, recommended: null}),
  boardOnly: recapLines({week: 10, actual: null, optimal: null, recommended: 150.5}),
  noWeek: recapLines({week: null, actual: 99, optimal: 101, recommended: null}),
  none: recapLines({week: 10, actual: null, optimal: null, recommended: null}),
  nul: recapLines(null),
}));""")
    assert got["full"] == ["Week 13: you scored 143.6 of a possible 144.1.", "The board's lineup would have scored 140.2."]
    assert got["same"] == ["Week 13: you scored 143.6 of a possible 144.1.", "The board's lineup scored the same."]
    assert got["noOptimal"] == ["Week 13: you scored 143.6.", "The board's lineup would have scored 140.2."]
    assert got["hindsight"] == ["Week 10: the best possible lineup scored 157.8."]
    assert got["boardOnly"] == ["Week 10: the board's lineup scored 150.5."]
    assert got["noWeek"] == ["Last week: you scored 99.0 of a possible 101.0."]
    assert got["none"] == [] and got["nul"] == []


@needs_node
def test_scoreboard_gap_and_source_summary_line():
    got = _node("""
const iso = t => new Date(t).toISOString();
const base = Date.parse("2026-12-11T09:07:00Z");
console.log(JSON.stringify({
  down: gapText(124.6, 133.4), up: gapText(145.8, 142.7), even: gapText(120.04, 120.0), evenRound: gapText(120.2, 120.14), tiny: gapText(120.2, 120.0),
  none: gapText(undefined, 3),
  one: freshSourcesLine(1, [iso(base)]),
  same: freshSourcesLine(5, [iso(base), iso(base), iso(base), iso(base), iso(base)]),
  near: freshSourcesLine(5, [iso(base), iso(base + 3000000), iso(base + 600000)]),
  far: freshSourcesLine(5, [iso(base), iso(base + 2 * 3600000), iso(base + 600000)]),
  noTimes: freshSourcesLine(2, [null, "nonsense"]),
  oneNoTime: freshSourcesLine(1, [null]),
}));""")
    assert got["down"] == "Down 8.8" and got["up"] == "Up 3.1"
    assert got["even"] == "Even"
    assert got["evenRound"] == "Up 0.1" and got["tiny"] == "Up 0.2"   # the scores read 120.2 and 120.1, so the gap is 0.1
    assert got["none"] == ""
    assert got["one"].startswith("The source updated Fri\u00a0") and got["one"].endswith(".")
    assert got["same"] == got["one"].replace("The source", "All 5 sources")
    # Within an hour: the earliest time. More than an hour apart: a range.
    assert got["near"] == got["same"]
    assert got["far"].startswith("All 5 sources updated between ") and " and " in got["far"]
    assert got["noTimes"] == "All 2 sources are fresh."
    assert got["oneNoTime"] == "The source is fresh."


def test_status_and_app_link_placement_in_the_source():
    app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
    assert "viewbar.appendChild(app)" not in app
    assert "Moves" not in app.split("\nfunction renderLeague", 1)[1].split("\nfunction ", 1)[0]
    assert "No changes. Your lineup" not in app


@needs_node
def test_scoring_notes_are_reworded_in_plain_words():
    got = _node("""
console.log(JSON.stringify([
  scoringNoteText("ESPN scoring ids with points but no Rotowire equivalent, ignored for Rotowire: [63, 201, 206, 209]"),
  scoringNoteText("D/ST scored with ESPN's default values from config. The sync file does not carry this league's D/ST scoring yet"),
  scoringNoteText("Something else entirely."),
]));""")
    assert got[0] == "ESPN gives points for stats (ids 63, 201, 206, 209) that Rotowire does not have, so Rotowire projections leave them out."
    assert got[1].startswith("Defense scoring uses ESPN's default values.")
    assert got[2] == "Something else entirely."


@needs_node
def test_detail_lines_show_only_what_the_build_has():
    got = _node("""
const now = Date.parse("2026-11-19T20:00:00Z");
const full = {espn: 15.4, rotowire: 16.9, game: {implied: 25.8, spread: -6, oppImplied: 19.8},
  recent: [{week: 6, pts: 30.7}, {week: 7, pts: 22}, {week: 8, pts: null}], injuryNotes: "Spasms", newsUpdated: "2026-11-19T17:00:00Z"};
console.log(JSON.stringify({
  full: detailLines(full, now),
  bare: detailLines({}, now),
  noRecent: detailLines({recent: []}, now),
  noNote: detailLines({injuryNotes: "x"}, now),
}));""")
    assert got["full"] == [
        ["Projections", "ESPN 15.4 · Rotowire 16.9"],
        ["Game", "team total 25.8 · spread -6.0 · opponent total 19.8"],
        ["Recent", "W6 30.7 · W7 22.0"],
        ["Injury note", "Spasms (updated 3h ago)"],
    ]
    assert got["bare"] == []
    assert got["noRecent"] == [["Recent", "No games played yet"]]
    assert got["noNote"] == [["Injury note", "x"]]


@needs_node
def test_axis_is_fixed_zero_to_forty():
    got = _node("""console.log(JSON.stringify([axisPct(0), axisPct(20), axisPct(40), axisPct(55), axisPct(-3), axisPct(undefined)]));""")
    assert got == [0, 50, 100, 100, 0, 0]


@needs_node
def test_short_stamps_keep_weekday_time_and_ampm_on_one_line():
    got = _node("""console.log(JSON.stringify({t: shortWhen("2026-11-22T18:00:00Z"), none: shortWhen(undefined)}));""")
    assert got["t"] == "Sun 12:00 PM", "no-break spaces, so the stamp never splits"
    assert " " not in got["t"] and " " not in got["t"]
    assert got["none"] == ""


# A small DOM stand-in, enough for playerRow and slotGroup to build their trees in node.
DOM_STUB = """
global.document = {
  createTextNode: function (t) { return { nodeType: 3, textContent: t }; },
  createElement: function (tag) {
    return { tagName: tag, className: "", textContent: "", title: "", children: [], attrs: {}, style: {},
      appendChild: function (c) { this.children.push(c); return c; },
      append: function () { Array.prototype.forEach.call(arguments, function (c) { this.children.push(c); }, this); },
      setAttribute: function (k, v) { this.attrs[k] = v; },
      addEventListener: function () {} };
  }
};
function rowOf(w) { return w.className === "pwrap" ? w.children[0] : w; }
const RJ = {name: "RJ Harvey", pos: "RB", team: "DEN", flags: ["QUESTIONABLE"], points: 9.4, floor: 6.1, ceiling: 13.2,
  eligible: true, game: {opp: "LV", home: true, kickoff: "2026-11-22T18:00:00Z"}};
const TUCKER = {name: "Tre Tucker", pos: "WR", team: "LV", points: 8.2, floor: 4, ceiling: 11, eligible: true,
  game: {opp: "DEN", home: false, kickoff: "2026-11-22T18:00:00Z"}};
"""


@needs_node
def test_close_call_sits_in_the_body_column_not_the_numbers():
    got = _node(DOM_STUB + """
const row = rowOf(playerRow(RJ, {chip: "RB", rowCls: "rec", detail: true, close: "Close call. Next best Tre Tucker, 1.2 behind."}));
const body = row.children[1], nums = row.children[2], top = body.children[0];
const kinds = top.children.map(function (c) { return c.nodeType === 3 ? "joiner:" + (c.textContent === "\\u2060") : c.className; });
const plain = rowOf(playerRow(RJ, {chip: "RB", detail: true}));
console.log(JSON.stringify({
  bodyClose: body.children.filter(function (c) { return c.className === "close"; }).map(function (c) { return c.textContent; }),
  numsClose: nums.children.some(function (c) { return c.className === "close"; }),
  kinds: kinds,
  plainClose: plain.children[1].children.some(function (c) { return c.className === "close"; }),
}));""")
    assert got["bodyClose"] == ["Close call. Next best Tre Tucker, 1.2 behind."]
    assert got["numsClose"] is False
    kinds = got["kinds"]
    assert kinds[0] == "name" and kinds[-1] == "caret" and len(kinds) >= 3
    for i in range(1, len(kinds)):
        if not kinds[i].startswith("joiner"):
            assert kinds[i - 1] == "joiner:true", "a badge or the caret never starts a line alone"
    extras = [k for k in kinds[1:] if not k.startswith("joiner")]
    assert kinds.count("joiner:true") == len(extras), "every badge and the caret has a word joiner before it"
    assert got["plainClose"] is False


@needs_node
def test_changed_slot_puts_the_close_call_on_the_recommended_row():
    got = _node(DOM_STUB + """
const wrap = slotGroup({slot: "WR", changed: true, current: TUCKER, recommended: RJ, nextBest: {name: "Tre Tucker", points: 8.2}});
const cur = rowOf(wrap.children[0]), rec = rowOf(wrap.children[1]);
console.log(JSON.stringify({
  rows: wrap.children.length,
  wrapCloseDirect: wrap.children.some(function (c) { return c.className === "close"; }),
  curClose: cur.children[1].children.some(function (c) { return c.className === "close"; }),
  recClose: rec.children[1].children.filter(function (c) { return c.className === "close"; }).length,
}));""")
    assert got == {"rows": 2, "wrapCloseDirect": False, "curClose": False, "recClose": 1}


STATUS_LEAGUE = """
function texts(n, out) {
  out = out || [];
  if (n.className !== undefined && n.textContent) out.push([n.className, n.textContent]);
  (n.children || []).forEach(function (c) { texts(c, out); });
  return out;
}
const SMACK = {id: "k1", name: "Trey Smack", pos: "K", team: "GB", points: 8.3, floor: 1, ceiling: 9, eligible: true,
  game: {opp: "BUF", home: true, kickoff: "2026-12-13T18:00:00Z"}};
function league(moves, game) {
  return {week: 14, league: {name: "Test League", platform: "sleeper", appName: "Sleeper", appUrl: "https://sleeper.com/leagues/1/team"},
    lineup: {slots: [{slot: "K", changed: moves, current: moves ? null : SMACK, recommended: SMACK}],
      moves: moves ? [{in: SMACK, out: null, slot: "K", gain: 8.3}] : [],
      currentPoints: moves ? 100.0 : 108.3, recommendedPoints: 108.3, gain: moves ? 8.3 : 0, alerts: [], watch: []},
    roster: [SMACK], sources: {}, recap: null,
    standings: {teams: [], myGames: game ? [{week: 14, opp: "QWOP", myMean: 108.3, oppMean: 100.1, winPct: 70}] : []}};
}
const META = {generatedAt: new Date().toISOString()};
function status(lg) {
  return texts(renderLeague(lg, META)).filter(function (t) { return /aside|mhead|moves|move|applink/.test(t[0]); });
}
"""


@needs_node
def test_lineup_status_card_with_and_without_moves_and_a_game():
    got = _node(DOM_STUB + STATUS_LEAGUE + """
console.log(JSON.stringify({
  movesNoGame: status(league(true, false)), setNoGame: status(league(false, false)),
  movesGame: status(league(true, true)), setGame: status(league(false, true)),
  card: (function () {
    const found = [];
    (function walk(n) { if (/\\bmoves\\b/.test(n.className || "")) found.push(n.className); (n.children || []).forEach(walk); })(renderLeague(league(true, true), META));
    return found;
  })(),
}));""")
    # With a game, the scoreboard card carries the app link, and the status follows it
    assert got["setGame"] == [["mhead", "Week 14 vs QWOP"], ["applink", "Open in Sleeper"], ["muted aside", "Lineup is set."]]
    assert got["movesGame"] == [["mhead", "Week 14 vs QWOP"], ["applink", "Open in Sleeper"],
                                ["mhead", "Make 1 move, +8.3"], ["move", "Start Trey Smack at K. +8.3"]]
    assert got["card"] == ["card moves has-moves"], "the moves card gets the flag edge"
    # No game: the projection stands in for the scoreboard. It is the recommended total, the number the scoreboard would show
    assert got["setNoGame"] == [["muted aside", "Projected 108.3. Lineup is set."]]
    assert got["movesNoGame"] == [["muted aside", "Projected 108.3 with the moves below."],
                                  ["mhead", "Make 1 move, +8.3"], ["move", "Start Trey Smack at K. +8.3"]]


def test_no_team_and_week_line_on_any_view():
    app = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
    assert '", week " + league.week' not in app   # the header already says the week, and team names show in the views


@needs_node
def test_whole_pct_never_says_certain():
    # A game not yet played is never 100% or 0%: the ends read ">99%" and "<1%"
    got = _node("""
console.log(JSON.stringify({
  edges: [99.4, 99.5, 100, 0.5, 0.6, 0].map(wholePct), nul: wholePct(null), text: pctText(null),
  mid: [27.7, 41, 50.4].map(wholePct),
}));""")
    assert got["edges"] == ["99%", ">99%", ">99%", "<1%", "1%", "<1%"]
    assert got["nul"] == "n/a" and got["text"] == ""
    assert got["mid"] == ["28%", "41%", "50%"]
