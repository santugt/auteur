"""Entity shapes. Everything is a plain YAML mapping so people, Claude and git can all edit it.

A Shot holds intent. A Take holds a generated output: immutable, with provenance and cost.
"""
from __future__ import annotations

import copy
from typing import Any

FILM = {
    "title": "Untitled",
    "logline": "",
    "genre": "",
    "language": "en",
    "aspect": "16:9",            # 16:9, 9:16, 2.39:1, 1:1, 4:5
    "fps": 24,
    "target_minutes": 3,
    "style_lock": "",            # one sentence, injected into every image/video prompt verbatim
    "palette": "",               # colour design, decided before the first image
    "structure": "episodic",     # episodic (safest) | continuous (needs bridging)
    "draft_resolution": "720p",
    "final_resolution": "1080p",
    "budget_usd": 25.0,          # hard cap enforced before every paid call
    "providers": {               # role -> profile name in auteur.providers.yaml
        "llm": "mock", "vlm": "mock", "image": "mock", "video": "mock", "tts": "mock", "lipsync": None,
    },
    # native_policy: which clips keep the video model's own sound: all | dialogue_only | none.
    # ambience: a sound-bed file looped under the whole cut (battle, rain, room tone).
    "audio": {"use_native_audio": False, "native_policy": "all", "music": None, "music_db": -14.0,
              "ambience": None, "ambience_db": -20.0, "loudness_lufs": -16.0},
    "subtitles": True,
}

CHARACTER = {
    "id": "",
    "name": "",
    "aliases": [],
    "role": "",
    "description": "",
    # A long work has stages (age/look changes). The first stage is the default.
    "stages": [{"id": "default", "age": "", "look": "", "wardrobe": "", "marks": ""}],
    "voice": {
        "bible": "",             # age, sex, timbre, pitch, rate, accent, delivery: repeated verbatim
        "ids": {},               # tts profile -> voice id (locked)
        "sample": None,          # path to a reference clip (audio-reference models)
    },
    "refs": [],                  # approved character sheet images (object paths)
    "first_scene": None,
}

LOCATION = {
    "id": "", "name": "", "description": "", "lighting": "", "time_of_day": "",
    "refs": [],                  # master plates: wide, reverse, corners
}

PROP = {
    "id": "", "name": "", "description": "",
    "states": [],                # [{"scene": "scene_003", "state": "cracked"}]
    "refs": [],
}

SCENE = {
    "id": "", "order": 0, "title": "", "location": None, "time_of_day": "",
    "characters": [], "summary": "", "text": "",      # screenplay text of the scene
    "facts": [],                 # extracted continuity facts
    # Story logic: the chain of events the audience must understand, in order.
    # [{"id": "release", "what": "Arjuna looses the arrow", "cause": "plea", "sets": {"Karna": "struck"}}]
    "beats": [],
    # Blocking map (see auteur/staging.py): axis, side, sun, landmarks, positions per beat.
    "staging": {},
}

SHOT = {
    "id": "", "scene": None, "order": 0,
    "duration": 5.0,
    "characters": [],            # character ids on screen
    "stage": {},                 # character id -> stage id (look at this point in the story)
    "location": None,
    "props": [],
    "framing": "medium",         # extreme_wide | wide | full | medium | medium_close | close | extreme_close | ots | pov | insert
    "angle": "eye_level",
    "movement": "static",        # static | slow_push_in | pull_out | pan_left | pan_right | tilt_up | tilt_down | dolly | handheld | orbit | crane
    "screen_direction": "",      # e.g. "Ryan enters from frame left, moves right"
    "camera_parent": None,       # ViMax camera tree: shot id whose frame frames this one
    "composition": "",
    "action": "",                # what happens (1-2 main actions)
    "beats": [],                 # [{"t": "0-1.5", "do": "..."}] per-second plan
    "dialogue": [],              # [{"speaker": char_id, "line": "...", "on_screen": true}]
    "narration": None,           # off-screen narration line (goes to TTS, never to a face)
    "sound": "",                 # only sounds whose cause is visible
    "mode": "auto",              # auto | text | first_frame | first_last | reference
    "keyframe": None,            # approved start frame (object path)
    "endframe": None,            # approved end frame (object path)
    "selected_take": None,
    "status": "planned",         # planned | linted | keyframed | rendered | approved
    "notes": "",
    "beat": None,                # scene beat this shot shows (story logic + staging positions)
    "from_beat": None,           # first-frame positions come from this beat (a shot that shows a change happening)
    "kind": None,                # establishing | action | reaction | dialogue | insert | drama (None = infer)
    "camera": {},                # {"at": [x, y] | "behind:char_x" | "auto", "look": char_x | [x, y] | "midpoint"}
    "link": {},                  # {"to": shot id, "type": "cause|match_action|reverse|eyeline|continues"}
    "crowd": "",                 # background people, e.g. "soldiers fighting all around, none watching"
}

TAKE = {
    "id": "", "shot": "", "kind": "video",   # video | image | audio
    "object": "", "provider": "", "model": "", "mode": "",
    "request_hash": "", "prompt": "", "seed": None, "cost_usd": 0.0,
    "created": "", "qc": {}, "status": "ready", "parent": None,
}

KINDS = {"film": FILM, "character": CHARACTER, "location": LOCATION, "prop": PROP,
         "scene": SCENE, "shot": SHOT, "take": TAKE}


def _merge(defaults: Any, data: Any) -> Any:
    if isinstance(defaults, dict) and isinstance(data, dict):
        out = copy.deepcopy(defaults)
        for k, v in data.items():
            out[k] = _merge(defaults.get(k), v) if k in defaults else v
        return out
    return copy.deepcopy(data) if data is not None else copy.deepcopy(defaults)


def normalize(kind: str, data: dict | None) -> dict:
    """Fill defaults so downstream code never KeyErrors; unknown keys are kept (extensions)."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind}")
    return _merge(KINDS[kind], data or {})


def character_stage(char: dict, stage_id: str | None) -> dict:
    stages = char.get("stages") or [{}]
    if stage_id:
        for s in stages:
            if s.get("id") == stage_id:
                return s
    return stages[0]
