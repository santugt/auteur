from auteur import lint, prompts
from auteur.providers import Capabilities


def _setup(proj):
    film = proj.film
    film["style_lock"] = "35mm film, cold blue night, practical lamp light"
    proj.save_film(film)
    proj.put("character", {"id": "char_mara", "name": "Mara", "description": "lantern keeper, 34",
                           "voice": {"bible": "female, mid-30s, low warm alto"}})
    proj.put("location", {"id": "loc_tower", "name": "Lamp room", "lighting": "single lamp"})
    proj.put("scene", {"id": "scene_001", "order": 1, "title": "Lamp", "location": "loc_tower"})


def test_long_line_is_error(proj):
    _setup(proj)
    shot = proj.put("shot", {"id": "shot_001_a_01", "scene": "scene_001", "duration": 3, "characters": ["char_mara"],
                             "location": "loc_tower", "action": "Mara turns toward the lamp.",
                             "dialogue": [{"speaker": "char_mara", "line": " ".join(["word"] * 30)}]})
    rules = {i["rule"] for i in lint.lint_shot(proj, shot, Capabilities(modes=["text", "first_frame"]))}
    assert "L10-too-long" in rules


def test_unsupported_mode_is_error(proj):
    _setup(proj)
    shot = proj.put("shot", {"id": "shot_001_a_01", "scene": "scene_001", "mode": "first_last",
                             "location": "loc_tower", "action": "The lamp flickers."})
    rules = {i["rule"] for i in lint.lint_shot(proj, shot, Capabilities(modes=["text"]))}
    assert "L14-mode" in rules


def test_narration_on_face_with_native_audio(proj):
    _setup(proj)
    film = proj.film
    film["audio"]["use_native_audio"] = True
    proj.save_film(film)
    shot = proj.put("shot", {"id": "shot_001_a_01", "scene": "scene_001", "characters": ["char_mara"],
                             "location": "loc_tower", "action": "Mara looks out.", "narration": "She waited."})
    rules = {i["rule"] for i in lint.lint_shot(proj, shot, Capabilities(modes=["text"], native_audio=True))}
    assert "L07-narration-face" in rules


def test_prompt_has_style_lock_and_character(proj):
    _setup(proj)
    shot = proj.put("shot", {"id": "shot_001_a_01", "scene": "scene_001", "characters": ["char_mara"],
                             "location": "loc_tower", "action": "Mara lifts the lamp glass."})
    comp = prompts.compile_shot(proj, shot, Capabilities(modes=["text", "first_frame"]))
    assert "35mm film" in comp["video"] and "Mara" in comp["video"]
    assert "35mm film" in comp["keyframe"]


def test_prompt_respects_char_limit(proj):
    _setup(proj)
    shot = proj.put("shot", {"id": "shot_001_a_01", "scene": "scene_001", "characters": ["char_mara"],
                             "location": "loc_tower", "action": "Mara lifts the lamp glass. " * 20})
    comp = prompts.compile_shot(proj, shot, Capabilities(modes=["text"], prompt_char_limit=400))
    assert len(comp["video"]) <= 400
