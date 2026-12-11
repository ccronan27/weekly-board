"""Matchup view: the opponent's side this week (site/app.js, docs/STATES.md S5). Node runs the code, as tests/test_site_lineup.py does.

renderMatchup builds DOM nodes, so the node run gets a small stand-in for document that keeps text and class names.
"""
import json
import shutil
import subprocess

import pytest

from pipeline.common import ROOT

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="needs node")
APP = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "site" / "style.css").read_text(encoding="utf-8")
STATES = (ROOT / "docs" / "STATES.md").read_text(encoding="utf-8")

# A tiny stand-in for the DOM: elements keep their text, class name and children.
FAKE_DOM = """
class FakeNode {
  constructor(tag) { this.tag = tag; this.children = []; this.className = ""; this.textContent = ""; this.style = {}; this.attrs = {}; }
  appendChild(c) { this.children.push(c); return c; }
  append(...xs) { xs.forEach(x => this.children.push(x)); }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener() {}
}
globalThis.document = {
  createElement(tag) { return new FakeNode(tag); },
  createTextNode(t) { const n = new FakeNode("#text"); n.textContent = t; return n; },
};
function texts(n) { return [n.textContent].concat(n.children.map(texts)).flat().filter(Boolean); }
function classes(n) { return [n.className].concat(n.children.map(classes)).flat(); }
function heads(n) { return [n.tag === "h2" ? n.textContent : null].concat(n.children.map(heads)).flat().filter(Boolean); }
"""


def _node(js: str, prelude: str = ""):
    assert APP.endswith("\nmain();\n")
    src = APP[: -len("main();\n")] + FAKE_DOM + prelude + js
    out = subprocess.run([NODE, "-e", src], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _p(name, pos="WR", points=8.0, eligible=True, flags=None, slot=None):
    p = {"name": name, "pos": pos, "team": "DET", "id": name, "points": points, "eligible": eligible,
         "flags": flags or [], "floor": 3.0, "ceiling": 13.0, "game": {"opp": "CHI", "home": True}, "locked": False}
    if slot:
        p["slot"] = slot
    return p


OPP = """
const opp = {
  name: "Green room special", week: 14, currentPoints: 128.4, bestPoints: 133.2, gain: 4.8,
  slots: [
    {slot: "QB", current: %(qb)s, recommended: %(qb)s, changed: false},
    {slot: "RB", current: %(rb)s, recommended: %(rb_rec)s, changed: true},
    {slot: "WR", current: %(wr)s, recommended: %(wr_rec)s, changed: true},
    {slot: "FLEX", current: null, recommended: %(flex_rec)s, changed: true},
  ],
  errors: [
    {kind: "out", slot: "RB", player: %(rb)s, fix: %(rb_rec)s, gain: 12},
    {kind: "empty", slot: "FLEX", player: null, fix: null, gain: 0},
  ],
  moves: [
    {in: %(ladd)s, out: %(tucker)s, slot: "WR", gain: 3.9},
    {in: %(x)s, out: %(y)s, slot: "TE", gain: 1.2},
    {in: %(z)s, out: %(w)s, slot: "RB", gain: 5},
  ],
  bench: [%(b1)s, %(b2)s, %(b3)s],
};
""" % {
    "qb": json.dumps(_p("Drew Lock", "QB", 14.0)),
    "rb": json.dumps(_p("Jordan Hart", "RB", 0, False, ["OUT"])),
    "rb_rec": json.dumps(_p("Sam Bell", "RB", 12.0)),
    "wr": json.dumps(_p("Tre Tucker", "WR", 6.1)),
    "wr_rec": json.dumps(_p("Ladd McConkey", "WR", 10.0)),
    "flex_rec": json.dumps(_p("Dameon Pierce", "RB", 7.0)),
    "ladd": json.dumps(_p("Ladd McConkey", "WR", 10.0)),
    "tucker": json.dumps(_p("Tre Tucker", "WR", 6.1)),
    "x": json.dumps(_p("Xavier Gip", "TE", 4.0)),
    "y": json.dumps(_p("Yanni Hale", "TE", 2.8)),
    "z": json.dumps(_p("Zeke Vale", "RB", 9.0)),
    "w": json.dumps(_p("Wes Dunn", "RB", 4.0)),
    "b1": json.dumps(_p("Bench One", "WR", 5.0)),
    "b2": json.dumps(_p("Bench Two", "TE", 3.0, True, ["BYE"])),
    "b3": json.dumps(_p("Bench Three", "QB", 2.0)),
}


@needs_node
def test_matchup_view_exists_only_when_the_build_has_an_opponent():
    got = _node("""
const base = {league: {key: "x"}};
const with_ = Object.assign({opponent: {name: "A"}}, base);
const without = Object.assign({opponent: null}, base);
console.log(JSON.stringify({
  withOpp: viewsFor(with_).map(v => v[0]),
  nullOpp: viewsFor(without).map(v => v[0]),
  order: VIEWS.map(v => v[0]),
}));""")
    assert got["withOpp"] == ["lineup", "matchup"]
    assert got["nullOpp"] == ["lineup"]
    assert got["order"] == ["lineup", "matchup", "waivers", "trade", "standings", "shotguns"]


@needs_node
def test_resolve_view_and_hash_fall_back_to_lineup_without_an_opponent():
    got = _node("""
const leagues = [
  {league: {key: "a"}, opponent: {name: "Them"}},
  {league: {key: "b"}, opponent: null},
];
console.log(JSON.stringify({
  noOpp: resolveView({league: {key: "b"}, opponent: null}, "matchup"),
  withOpp: resolveView({opponent: {name: "Them"}}, "matchup"),
  hashNoOpp: routeFromHash("#b/matchup", leagues),
  hashWithOpp: routeFromHash("#a/matchup", leagues),
  hashback: hashFor(leagues[0], "matchup"),
}));""")
    assert got["noOpp"] == "lineup"
    assert got["withOpp"] == "matchup"
    assert got["hashNoOpp"] == {"league": 1, "view": "lineup"}
    assert got["hashWithOpp"] == {"league": 0, "view": "matchup"}
    assert got["hashback"] == "#a/matchup"


@needs_node
def test_mistake_words_and_gain_sentence():
    got = _node("""
console.log(JSON.stringify({
  out: missWord({flags: ["OUT"], eligible: false}),
  bye: missWord({flags: ["BYE"], eligible: false}),
  ir: missWord({flags: ["IR"], eligible: false}),
  fallback: missWord({flags: ["QUESTIONABLE"], eligible: false}),
  leaving: opponentGainText({gain: 4.8}),
  set: opponentGainText({gain: 0.04}),
  setZero: opponentGainText({gain: 0}),
  nothing: opponentGainText({gain: null}),
}));""")
    assert got["out"] == "out"
    assert got["bye"] == "on bye"
    assert got["ir"] == "on IR"
    assert got["fallback"] == "ineligible"
    assert got["leaving"] == "They are leaving 4.8 points on the bench."
    assert got["set"] == "Their lineup is set right." and got["setZero"] == "Their lineup is set right."
    assert got["nothing"] == "Their lineup is set right."


@needs_node
def test_better_options_need_two_points_and_skip_slots_with_a_mistake():
    got = _node(OPP + """
console.log(JSON.stringify({
  better: opponentBetter(opp).map(m => m.slot + ":" + m.gain),
  lines: opponentBetter(opp).map(opponentMoveLine),
  fixLine: opponentFix(opp.errors[0]),
  noFix: opponentFix(opp.errors[1]),
  emptyTitle: opponentMistake(opp.errors[1]),
  outTitle: opponentMistake(opp.errors[0]),
}));""")
    # The TE move is 1.2, under the cutoff. The RB move is 5 but RB already has a mistake.
    assert got["better"] == ["WR:3.9"]
    assert got["lines"] == ["They could start Ladd McConkey over Tre Tucker at WR, +3.9"]
    assert got["fixLine"] == "Best fix: start Sam Bell, +12.0"
    assert got["noFix"] == "No eligible fix left."
    assert got["emptyTitle"] == "Their FLEX slot is empty."
    assert got["outTitle"] == "Starting Jordan Hart, who is out."


@needs_node
def test_render_matchup_copy_mistakes_and_lineup():
    got = _node(OPP + """
const out = renderMatchup({league: {key: "x", name: "X"}, week: 14, opponent: opp}, {});
const t = texts(out);
const c = classes(out).join(" ");
console.log(JSON.stringify({text: t, classes: c, heads: heads(out)}));""")
    t = got["text"]
    assert got["heads"] == ["Their mistakes", "Better options for them", "Their lineup", "Their bench"]
    for line in [
        "Week 14 vs Green room special", "As set", "128.4", "Best possible", "133.2",
        "They are leaving 4.8 points on the bench.", "They can still change it until each game kicks off.",
        "Their mistakes", "Starting Jordan Hart, who is out.", "Best fix: start Sam Bell, +12.0",
        "Their FLEX slot is empty.", "No eligible fix left.", "Better options for them",
        "They could start Ladd McConkey over Tre Tucker at WR, +3.9", "Their lineup", "Better: Sam Bell, 12.0",
        "Empty slot", "Their bench", "Bench One", "Show 1 out, on bye or on IR",
    ]:
        assert line in t, line
    # Filtered out: the 1.2 move, and the 5 point RB move in a slot that already has a mistake
    assert not any("over Xavier Gip" in x or "over Zeke Vale" in x for x in t)
    assert "No clear mistakes." not in t
    # Flag yellow is the to-do color. This view never uses the moves card, so it cannot show it.
    assert "has-moves" not in got["classes"] and "moves" not in got["classes"].split()
    assert "alert injury" in got["classes"]   # the Lineup injury box, with the bad edge


@needs_node
def test_clean_matchup_says_so_and_a_set_lineup_reads_set():
    got = _node("""
const opp = {name: "Green room special", week: 14, currentPoints: 140, bestPoints: 140, gain: 0,
  slots: [], errors: [], moves: [{in: {name: "A"}, out: {name: "B"}, slot: "WR", gain: 1.5}], bench: []};
const out = renderMatchup({league: {key: "x"}, opponent: opp}, {});
console.log(JSON.stringify({text: texts(out), heads: heads(out)}));""")
    t = got["text"]
    assert "No clear mistakes." in t
    assert "Their lineup is set right." in t
    assert "Nobody on the bench." in t
    assert not any(x.startswith("They could start A over B") for x in t)
    # neither: no mistakes or better options heading, and the line sits in the summary after the gain sentence
    assert got["heads"] == ["Their lineup", "Their bench"]
    assert t.index("Their lineup is set right.") < t.index("No clear mistakes.") < t.index("They can still change it until each game kicks off.")


@needs_node
def test_matchup_errors_only_has_mistakes_and_no_better_heading():
    got = _node(OPP + """
const e = Object.assign({}, opp, {better: []});
const out = renderMatchup({league: {key: "x"}, opponent: e}, {});
console.log(JSON.stringify({text: texts(out), heads: heads(out)}));""")
    assert got["heads"] == ["Their mistakes", "Their lineup", "Their bench"]
    assert "Starting Jordan Hart, who is out." in got["text"]
    assert "Better options for them" not in got["text"]
    assert not any(x.startswith("They could") for x in got["text"])
    assert "No clear mistakes." not in got["text"]


@needs_node
def test_matchup_better_only_has_its_own_heading_and_third_person_lines():
    got = _node(OPP + """
const b = Object.assign({}, opp, {errors: [], better: [
  {in: {name: "Justin Herbert"}, out: {name: "Matthew Stafford"}, slot: "QB", gain: 2.2},
  {in: {name: "Sam Bell"}, out: null, slot: "FLEX", gain: 3.0},
  {in: {name: "Tee Higgins"}, out: null, slot: "WR", gain: 4.0,
   shift: [{player: {name: "Rhamondre Stevenson"}, slot: "RB"}]},
]});
const out = renderMatchup({league: {key: "x"}, opponent: b}, {});
console.log(JSON.stringify({text: texts(out), heads: heads(out)}));""")
    assert got["heads"] == ["Better options for them", "Their lineup", "Their bench"]
    t = got["text"]
    assert "They could start Justin Herbert over Matthew Stafford at QB, +2.2" in t
    assert "They could start Sam Bell at FLEX, +3.0" in t
    assert "They could move Rhamondre Stevenson to RB and start Tee Higgins, +4.0" in t
    assert "Their mistakes" not in t and "No clear mistakes." not in t
    assert "Better options" not in t, "the small label is gone, the heading says it"
    assert not any(x.startswith("Start ") for x in t)


@needs_node
def test_matchup_removal_line_in_third_person():
    got = _node(OPP + """
console.log(JSON.stringify(opponentMoveLine({in: null, out: {name: "Zeke Vale"}, slot: "RB", gain: 2.5})));""")
    assert got == "They could remove Zeke Vale from RB. No eligible replacement. +2.5"


def test_matchup_copy_has_no_em_dashes_or_semicolons():
    start = APP.index("// ---------------------------------------------------------------- Matchup: the opponent's side this week")
    end = APP.index("// ---------------------------------------------------------------- views and routing")
    section = APP[start:end]
    assert "—" not in section and "–" not in section
    import re
    for lit in re.findall(r'"(?:[^"\\\n]|\\.)*"', section):
        assert ";" not in lit, lit


def test_matchup_is_wired_into_the_registry_and_the_view_switch():
    assert '["matchup", "Matchup", function (league) { return !!league.opponent; }],' in APP
    assert 'view === "matchup" ? renderMatchup(lg, meta)' in APP
    assert "Lineup always, Matchup when `opponent` is set, Waivers when `waivers` is set," in STATES


def test_matchup_css_sits_before_standings_and_uses_no_flag_color():
    assert CSS.count("Matchup: their side this week") == 1
    assert CSS.index("Matchup: their side this week") < CSS.index("Standings and Shotguns")
    block = CSS[CSS.index("Matchup: their side this week"):CSS.index("Standings and Shotguns")]
    assert "--flag" not in block and "has-moves" not in block


@needs_node
def test_better_options_prefer_the_builds_list_left_after_the_mistakes():
    got = _node(OPP + """
const withBetter = Object.assign({}, opp, {better: [
  {in: {name: "Ladd McConkey"}, out: {name: "Tre Tucker"}, slot: "WR", gain: 3.9},
  {in: {name: "Pat Freiermuth"}, out: null, slot: "FLEX", gain: 7.1},
  {in: {name: "Sam Roush"}, out: {name: "Juwan Johnson"}, slot: "TE", gain: 1.5},
]});
console.log(JSON.stringify(opponentBetter(withBetter).map(m => m.slot + ":" + m.gain)));""")
    # the build already took the mistakes out of this list, so FLEX stays even though a FLEX mistake exists
    assert got == ["WR:3.9", "FLEX:7.1"]


@needs_node
def test_fix_line_names_the_starter_who_changes_slots():
    got = _node(OPP + """
console.log(JSON.stringify([
  opponentFix({fix: {name: "Pat Freiermuth"}, gain: 7.1, shift: [{player: {name: "Rhamondre Stevenson"}, slot: "RB"}]}),
  opponentFix({fix: {name: "Tee Higgins"}, gain: 14.1, shift: []}),
  opponentFix({fix: {name: "Tee Higgins"}, gain: 14.1}),
]));""")
    assert got == ["Best fix: move Rhamondre Stevenson to RB and start Pat Freiermuth, +7.1",
                   "Best fix: start Tee Higgins, +14.1", "Best fix: start Tee Higgins, +14.1"]
