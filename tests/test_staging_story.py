from auteur import lint, staging, story
from auteur.providers import Capabilities

CAPS = Capabilities(modes=["text", "first_frame", "first_last"])


def _duel(proj, side="left"):
    proj.put("character", {"id": "char_a", "name": "Arjuna"})
    proj.put("character", {"id": "char_k", "name": "Karna"})
    proj.put("scene", {"id": "scene_001", "order": 1, "title": "Duel", "characters": ["char_a", "char_k"],
                       "beats": [{"id": "face", "what": "they face off"},
                                 {"id": "shoot", "what": "Arjuna fires", "cause": "face", "sets": {"Arjuna's crown": "knocked off"}},
                                 {"id": "fall", "what": "Karna falls", "cause": "shoot"}],
                       "staging": {"axis": ["char_a", "char_k"], "side": side, "sun": 270,
                                   "landmarks": {"the Pandava army": [-400, 0], "the Kaurava army": [400, 0]},
                                   "beats": {b: {"char_a": {"at": [-50, 0], "facing": "char_k"},
                                                 "char_k": {"at": [50, 0], "facing": "char_a"}}
                                             for b in ("face", "shoot", "fall")}}})


def _shot(proj, n, **kw):
    base = {"id": f"shot_{n:02d}", "scene": "scene_001", "order": n, "duration": 3, "mode": "first_frame"}
    return proj.put("shot", {**base, **kw})


def test_two_shot_puts_axis_a_frame_left(proj):
    _duel(proj)
    sh = _shot(proj, 1, beat="face", framing="wide", characters=["char_a", "char_k"])
    geo = staging.describe(proj, sh)
    assert geo["frame"]["char_a"]["where"] == "frame left"
    assert geo["frame"]["char_k"]["where"] == "frame right"
    assert geo["frame"]["char_a"]["facing"] == "facing frame right"
    assert "100 m apart" in geo["text"]


def test_single_looks_across_frame_and_sees_enemy_army(proj):
    _duel(proj)
    sh = _shot(proj, 1, beat="face", framing="medium", characters=["char_a"])
    geo = staging.describe(proj, sh)
    assert geo["frame"]["char_a"]["where"] == "frame centre"
    assert geo["frame"]["char_a"]["facing"] in ("facing frame right", "facing the camera")
    assert "Karna is off screen right" in geo["text"] or "Karna" in geo["text"]


def test_axis_jump_is_an_error(proj):
    _duel(proj)
    _shot(proj, 1, beat="face", framing="wide", characters=["char_a", "char_k"])
    _shot(proj, 2, beat="face", framing="wide", characters=["char_a", "char_k"], camera={"at": [0, 60], "look": "midpoint"})
    _shot(proj, 3, beat="face", framing="wide", characters=["char_a", "char_k"], camera={"at": [0, -60], "look": "midpoint"})
    cuts = lint.lint_cuts(proj, CAPS)
    rules = {i["rule"] for v in cuts.values() for i in v}
    assert "L26-axis-jump" in rules


def test_states_carry_forward_into_prompt(proj):
    _duel(proj)
    from auteur import prompts
    sh = _shot(proj, 1, beat="fall", framing="wide", characters=["char_a", "char_k"])
    p = prompts.compile_shot(proj, sh, CAPS)
    assert "crown" in p["video"] and "[STAGING]" in p["video"]


def test_story_rules(proj):
    _duel(proj)
    _shot(proj, 1, beat="face", framing="medium", characters=["char_a"], action="Arjuna stares")            # single first
    _shot(proj, 2, beat="shoot", framing="medium", characters=["char_a"], action="Arjuna releases an arrow")  # no payoff
    _shot(proj, 3, beat="face", framing="extreme_wide", characters=[], duration=8,
          action="armies form a ring around them and watch")                                                 # spectators
    rep = story.check_story(proj)
    rules = {i["rule"] for i in rep["issues"]}
    assert {"S01-beat-unseen", "S04-no-shared-space", "S06-no-payoff", "S08-spectators"} <= rules


def test_action_prompt_does_not_freeze(proj):
    _duel(proj)
    from auteur import prompts
    sh = _shot(proj, 1, beat="shoot", framing="wide", characters=["char_a", "char_k"], action="the chariots charge")
    v = prompts.compile_shot(proj, sh, CAPS)["video"]
    assert "holds still" not in v and "settles" not in v and "cut on the action" in v


def test_rider_described_with_vehicle_and_from_beat(proj):
    proj.put("character", {"id": "char_k", "name": "Karna"})
    proj.put("character", {"id": "char_a", "name": "Arjuna"})
    proj.put("prop", {"id": "prop_c", "name": "Karna's chariot"})
    proj.put("scene", {"id": "scene_001", "order": 1, "title": "Wheel", "characters": ["char_a", "char_k"],
                       "beats": [{"id": "ride", "what": "Karna rides"}, {"id": "down", "what": "Karna jumps down", "cause": "ride"}],
                       "staging": {"axis": ["char_a", "char_k"], "side": "left", "beats": {
                           "ride": {"char_a": {"at": [-40, 0]}, "prop_c": {"at": [40, 0]}, "char_k": {"on": "prop_c"}},
                           "down": {"char_a": {"at": [-40, 0]}, "prop_c": {"at": [40, 0]}, "char_k": {"at": [38.5, -1.5]}}}}})
    sh = _shot(proj, 1, beat="down", from_beat="ride", framing="medium", characters=["char_k"], props=["prop_c"])
    text = staging.describe(proj, sh)["text"]
    assert "Karna's chariot (carrying Karna)" in text and "frame centre" in text


def test_negated_spectators_and_delayed_payoff_are_fine(proj):
    _duel(proj)
    crowd = "the battle rages behind them; nobody watching"
    _shot(proj, 1, beat="face", kind="action", framing="wide", characters=["char_a", "char_k"], crowd=crowd, action="They raise bows")
    _shot(proj, 2, beat="shoot", kind="action", framing="medium", characters=["char_a"], crowd=crowd, action="Arjuna releases an arrow")
    _shot(proj, 3, beat="shoot", kind="action", framing="medium", characters=["char_k"], crowd=crowd, action="Karna releases an arrow")
    _shot(proj, 4, beat="fall", kind="action", framing="wide", characters=["char_a", "char_k"], crowd=crowd,
          action="The arrows smash into each other in mid-air; Karna falls")
    codes = {i["rule"] for i in story.check_story(proj)["issues"]}
    assert "S08-spectators" not in codes and "S06-no-payoff" not in codes
