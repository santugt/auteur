"""Lint before spend. Text is free, images are cheap, video costs money per second, so catch
mistakes in the cheapest place. Each rule comes from a real failure observed in production
(ai-video-low-reroll's model failure table, keyframe-video-skill's verified notes, FrameBridge).
"""
from __future__ import annotations

import re

from .project import Project
from .prompts import compile_shot, reference_images
from .providers.base import Capabilities

WPS = 2.6  # comfortable spoken words per second


def _txt(shot: dict) -> str:
    beats = " ".join(b.get("do", "") for b in shot.get("beats") or [])
    return " ".join([shot.get("action") or "", beats, shot.get("composition") or ""])


def _issue(rule, sev, msg, fix=""):
    return {"rule": rule, "severity": sev, "message": msg, "fix": fix}


def lint_shot(proj: Project, shot: dict, caps: Capabilities, prev: dict | None = None,
              seen_locations: set | None = None) -> list[dict]:
    film = proj.film
    chars = proj.characters()
    t = _txt(shot)
    tl = t.lower()
    out: list[dict] = []
    n_chars = len(shot.get("characters") or [])

    if n_chars >= 2 and re.search(r"\b(together|simultaneously|at once|in unison|all of them|everyone)\b", tl):
        out.append(_issue("L01-unison", "warn", "Several people acting at once: models make them move in lockstep.",
                          "Stagger it: 'A reacts first; a second later B; C last'. Pose them differently in the first frame."))
    neg = re.findall(r"\b(no|not|never|without|don't|doesn't|nothing)\b [a-z]+", tl)
    if neg:
        out.append(_issue("L02-negative", "warn", f"Negative phrasing ({', '.join(neg[:3])}) is often ignored by video models.",
                          "Say what IS there: 'only the two people from the first frame' instead of 'no one else'."))
    sentences = [s for s in re.split(r"[.;]|\bthen\b", shot.get("action") or "") if s.strip()]
    if len(sentences) > 3 or len(shot.get("beats") or []) > max(2, int(float(shot.get("duration") or 5) / 1.2)):
        out.append(_issue("L03-overloaded", "warn", "Too much happens in one shot; the result gets messy.",
                          "Keep one or two main actions per shot; split the rest into another shot."))
    if re.search(r"\b(pulls out|takes out|produces|appears|materiali[sz]es|suddenly holds|reveals a)\b", tl):
        out.append(_issue("L04-appearing", "warn", "An object appears mid-shot: models make it pop in from nowhere.",
                          "Put the object in the first frame, then describe how it moves."))
    if re.search(r"\b(left|right)\b", tl) and not re.search(r"\b(frame|screen) (left|right)|(left|right) (of|side of) (the )?(frame|screen)", tl):
        out.append(_issue("L05-direction", "info", "'left/right' without 'frame' is ambiguous (actor's or camera's?).",
                          "Write 'frame left' / 'frame right'."))
    if re.search(r"\b(some|several|many|a few|a group of|a crowd of|lots of)\b", tl):
        out.append(_issue("L06-count", "info", "Vague counts drift (objects multiply or vanish).",
                          "Give exact numbers: 'exactly three lanterns'."))
    if re.search(r"\b(cartoon (cloud|sun|moon)|smiling (sun|moon|cloud)|talking (tree|cloud))\b", tl):
        out.append(_issue("L20-faces", "warn", "Nature described as cartoon grows eyes and mouths.",
                          "Describe texture only: 'soft grey cumulus with cotton-like shading'."))
    if re.search(r"\b(sign (reads|says)|written|caption|the letter says|text on|banner reading)\b", tl):
        out.append(_issue("L18-text", "warn", "Readable text in frame is garbled by most models.",
                          "Avoid it, or add the text later as an overlay in assembly."))
    if re.search(r"\b(types|writes|ties|threads|knits|plays the piano|shuffles cards|pours)\b", tl):
        out.append(_issue("L19-hands", "info", "Fine hand work is a known weak spot.",
                          "Frame it wide, cut away, or keep hands out of frame."))
    if (shot.get("movement") in (None, "", "static")) and not (shot.get("beats") or shot.get("action")):
        out.append(_issue("L21-static", "warn", "Nothing moves: the shot will look like a still image.",
                          "Add one moving element (wind, breath, a turn of the head) or a motivated camera move."))
    if prev and prev.get("scene") == shot.get("scene") and prev.get("framing") == shot.get("framing") \
            and prev.get("angle") == shot.get("angle"):
        out.append(_issue("L22-same-angle", "info", "Same framing and angle as the previous shot (jump cut).",
                          "Change shot size or angle every shot."))
    if seen_locations is not None and shot.get("location") and shot["location"] not in seen_locations:
        if shot.get("framing") in ("close", "extreme_close", "medium_close", "insert"):
            out.append(_issue("L23-no-establish", "info", "First shot in this location is a close-up: no geography.",
                              "Open the location with a wide shot and set camera_parent of closer shots to it."))
        seen_locations.add(shot["location"])

    # dialogue / voice
    dl = shot.get("dialogue") or []
    on_screen = set(shot.get("characters") or [])
    if len([d for d in dl if d.get("line")]) > 1:
        out.append(_issue("L09-multi-line", "warn", "More than one line of dialogue in one shot.",
                          "One line per shot; cut to the other speaker (shot / reverse shot)."))
    for d in dl:
        line = d.get("line") or ""
        words = len(line.split())
        if words / WPS > float(shot.get("duration") or 5) - 0.6:
            out.append(_issue("L10-too-long", "error",
                              f"Line needs ~{words / WPS:.1f}s but the shot is {shot.get('duration')}s.",
                              "Lengthen the shot, shorten the line, or split it."))
        if re.search(r"\([^)]*\)|\[[^\]]*\]", line):
            out.append(_issue("L17-tone-tag", "warn", "Tone tags in the line drift the voice and can be burned into captions.",
                              "Remove per-line tone tags; keep the voice bible fixed."))
        spk = d.get("speaker")
        if d.get("on_screen", True) and spk and spk not in on_screen:
            out.append(_issue("L08-speaker-offscreen", "warn", f"Speaker {spk} is not in the shot's characters.",
                              "Add them to characters, or set on_screen: false (it then goes to TTS)."))
        if spk in chars and not (chars[spk].get("voice") or {}).get("bible"):
            out.append(_issue("L25-voice-bible", "warn", f"{chars[spk]['name']} speaks but has no voice bible.",
                              "Add voice.bible (age, sex, timbre, pitch, rate, accent, delivery) so the voice stays put."))
    if shot.get("narration") and n_chars and film.get("audio", {}).get("use_native_audio"):
        out.append(_issue("L07-narration-face", "error",
                          "Narration with a face on screen: the model will make someone lip-sync it.",
                          "Narration goes to TTS in assembly (keep native audio off for this shot), or show the narrator."))

    # provider capability checks
    cs = compile_shot(proj, shot, caps)
    refs = reference_images(proj, shot)
    if shot.get("mode") not in (None, "auto") and shot["mode"] not in (caps.modes or []):
        out.append(_issue("L14-mode", "error", f"Video model does not support mode '{shot['mode']}' (has {caps.modes}).",
                          "Set mode: auto, or pick another video profile."))
    if caps.prompt_char_limit and len(cs["video_full"]) > caps.prompt_char_limit:
        out.append(_issue("L11-prompt-limit", "warn",
                          f"Prompt is {len(cs['video_full'])} chars; model limit {caps.prompt_char_limit} (silent truncation).",
                          "The short variant will be used; check it with `auteur prompt <shot>`."))
    if n_chars and not any((chars.get(c) or {}).get("refs") for c in shot.get("characters") or []):
        out.append(_issue("L12-no-sheet", "warn", "Characters on screen have no approved character sheet.",
                          "Run `auteur sheets` and approve a sheet per character before keyframes."))
    needed = n_chars + (1 if shot.get("location") else 0)
    if cs["mode"] == "reference" and caps.max_refs and needed > caps.max_refs:
        out.append(_issue("L13-ref-limit", "warn", f"Shot needs {needed} references; model takes {caps.max_refs}.",
                          "Use first-frame mode with a composed keyframe instead (it carries every identity)."))
    if caps.durations and float(shot.get("duration") or 5) not in [float(d) for d in caps.durations]:
        out.append(_issue("L15-duration", "info",
                          f"{shot.get('duration')}s is not offered; will render {cs['duration']}s and trim in assembly.", ""))
    return out


def lint_film(proj: Project) -> list[dict]:
    film = proj.film
    out = []
    if not film.get("style_lock"):
        out.append(_issue("F01-style-lock", "warn", "film.yaml has no style_lock: shots will drift in look.",
                          "Write one sentence that fixes the look (medium, lens, light, grain) and keep it."))
    if not film.get("palette"):
        out.append(_issue("F02-palette", "info", "No palette: decide colours before the first image.", ""))
    return out


def lint_cuts(proj: Project, caps: Capabilities) -> dict[str, list[dict]]:
    """Rules about how consecutive shots connect in space (needs scene.staging)."""
    from . import staging
    from .story import TRAVEL, kind_of, text_of
    out: dict[str, list[dict]] = {}
    prev, prev_geo = None, None
    for sh in proj.list("shot"):
        items = []
        geo = staging.describe(proj, sh)
        if prev is not None and prev.get("scene") == sh.get("scene") and geo and prev_geo:
            link = (sh.get("link") or {}).get("type")
            if geo["side"] and prev_geo["side"] and geo["side"] != prev_geo["side"] \
                    and not geo["on_axis"] and not prev_geo["on_axis"] and link != "cross_axis":
                items.append(_issue("L26-axis-jump", "error",
                                    f"Camera jumps the line of action from the {prev_geo['side']} side to the "
                                    f"{geo['side']} side: left and right flip for the audience.",
                                    "Keep the camera on the established side, or pass through an on-axis shot, "
                                    "or set link.type: cross_axis on a shot where the camera visibly moves across."))
            for k, f in geo["frame"].items():
                pf = prev_geo["frame"].get(k)
                if not pf or k not in (sh.get("characters") or []) or k not in (prev.get("characters") or []):
                    continue
                sides = {f["where"], pf["where"]}
                if sides == {"frame left", "frame right"}:
                    items.append(_issue("L27-side-swap", "warn", f"{k} is {pf['where']} in the previous shot and "
                                        f"{f['where']} here.", "Keep each character on their side of frame across the cut."))
        if TRAVEL.search(text_of(sh)) and sh.get("mode") in ("first_frame", "auto") and "first_last" in caps.modes \
                and not sh.get("endframe"):
            items.append(_issue("L28-travel-no-end", "warn",
                                "Travel shot with only a start frame: video models tend to keep the subject in place.",
                                "Use mode first_last with an end frame where the subject has really moved "
                                "(auteur keyframes --end), or keep the shot to 2-3 s."))
        if kind_of(sh) == "action" and sh.get("movement") == "static" and sh.get("framing") in ("medium_close", "close"):
            items.append(_issue("L29-static-action-close", "info",
                                "Close, locked-off action: often reads as posing.",
                                "Add handheld or a short push, or widen so the action has room to move."))
        out[sh["id"]] = items
        prev, prev_geo = sh, geo
    return out


def lint_all(proj: Project, caps: Capabilities) -> dict:
    from .story import check_story
    res = {"film": lint_film(proj), "shots": {}}
    story = check_story(proj)
    res["film"] += [i for i in story["issues"] if not i.get("shot")]
    prev, seen = None, set()
    cuts = lint_cuts(proj, caps)
    for sh in proj.list("shot"):
        res["shots"][sh["id"]] = lint_shot(proj, sh, caps, prev, seen) + cuts.get(sh["id"], []) + \
            [{k: v for k, v in i.items() if k != "shot"} for i in story["issues"] if i.get("shot") == sh["id"]]
        prev = sh
    res["counts"] = {sev: sum(1 for v in res["shots"].values() for i in v if i["severity"] == sev)
                     + sum(1 for i in res["film"] if i["severity"] == sev) for sev in ("error", "warn", "info")}
    return res
