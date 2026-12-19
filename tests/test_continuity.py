from auteur import continuity


def _scene(proj, n, text):
    return proj.put("scene", {"id": f"scene_{n:03d}", "order": n, "title": f"S{n}", "text": text})


def test_years_ago_conflict_majority(proj):
    # The pattern found in a real 108-minute AI film: "16 years ago" said nine times, "12 years ago" once.
    for i in range(1, 6):
        _scene(proj, i, "TALU: It happened sixteen years ago, when the king fell.\nMARA: 16 years ago. I remember.")
    _scene(proj, 6, "TALU: Twelve years ago the king fell and nobody came.")
    rep = continuity.check(proj)
    conflicts = [i for i in rep["issues"] if i["kind"] == "number_conflict"]
    assert conflicts, rep["issues"]
    assert any("12" in i["message"] and "16" in i["message"] for i in conflicts)
    assert rep["counts"]["error"] >= 1


def test_no_conflict_when_consistent(proj):
    _scene(proj, 1, "It happened sixteen years ago.")
    _scene(proj, 2, "Sixteen years ago, yes.")
    rep = continuity.check(proj)
    assert not [i for i in rep["issues"] if i["kind"] == "number_conflict"]


def test_name_drift(proj):
    proj.put("character", {"id": "char_talu", "name": "Talu"})
    text = "Talu walks in. Then Talu sits. Later Taru speaks to Talu. Talu nods. And Tallu leaves."
    _scene(proj, 1, text)
    rep = continuity.check(proj)
    drift = [i for i in rep["issues"] if i["kind"] == "name_drift"]
    msg = " ".join(i["message"] for i in drift)
    assert "Taru" in msg or "Tallu" in msg, rep["issues"]


def test_bad_shot_reference(proj):
    _scene(proj, 1, "Nothing.")
    proj.put("shot", {"id": "shot_001_a_01", "scene": "scene_001", "characters": ["char_ghost"]})
    rep = continuity.check(proj)
    assert any(i["kind"] == "bad_ref" for i in rep["issues"])
