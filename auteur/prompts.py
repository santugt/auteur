"""Deterministic prompt compiler: bible + shot -> keyframe prompt + 7-part video prompt.

Prompts are COMPILED from the project, never hand-typed, so every shot carries the same
style lock, the same character description and the same voice bible verbatim.

Field lessons baked in (see docs/ANALYSIS.md for sources):
 - "one single unbroken take from one locked camera position" stops in-clip cuts
 - positive constraints beat negatives ("only the people in the first frame" > "no new people")
 - 0-0.2 s frozen on the first frame, last 0.3 s settled on the end frame
 - voice bible repeated verbatim, no per-shot tone tags
 - narration never goes to a model while a face is on screen
"""
from __future__ import annotations

from pathlib import Path

from .project import Project
from .providers.base import Capabilities
from .schema import character_stage
from . import staging as staging_mod
from .story import kind_of

FRAMING = {"extreme_wide": "extreme wide shot", "wide": "wide establishing shot", "full": "full shot",
           "medium": "medium shot", "medium_close": "medium close-up", "close": "close-up",
           "extreme_close": "extreme close-up", "ots": "over-the-shoulder shot", "pov": "point-of-view shot",
           "insert": "insert shot"}
MOVES = {"static": "locked-off camera, no push, no pull, no pan, no cut", "slow_push_in": "slow push in",
         "pull_out": "slow pull out", "pan_left": "slow pan left", "pan_right": "slow pan right",
         "tilt_up": "slow tilt up", "tilt_down": "slow tilt down", "dolly": "smooth dolly move",
         "handheld": "subtle handheld drift", "orbit": "slow partial orbit", "crane": "slow crane rise"}

UNBROKEN = ("One single unbroken take from one camera position; the location, angle and framing stay exactly "
            "as in the first frame from the first frame to the last.")


def _char_block(proj: Project, shot: dict) -> list[str]:
    chars = proj.characters()
    out = []
    for cid in shot.get("characters") or []:
        c = chars.get(cid)
        if not c:
            continue
        st = character_stage(c, (shot.get("stage") or {}).get(cid))
        bits = [b for b in (st.get("age") and f"age {st['age']}", st.get("look"), st.get("wardrobe"),
                            st.get("marks") and f"marks: {st['marks']}") if b]
        out.append(f"{c['name']}: " + "; ".join(bits) if bits else c["name"])
    return out


def _location_line(proj: Project, shot: dict) -> str:
    loc = proj.locations().get(shot.get("location") or "")
    if not loc:
        return ""
    return f"{loc['name']}: {loc['description']}" + (f"; lighting: {loc['lighting']}" if loc.get("lighting") else "")


def resolve_mode(shot: dict, caps: Capabilities, has_refs: bool) -> str:
    want = shot.get("mode") or "auto"
    modes = caps.modes or ["text"]
    if want != "auto":
        return want if want in modes else _fallback(modes, shot, has_refs)
    return _fallback(modes, shot, has_refs)


def _fallback(modes, shot, has_refs):
    if shot.get("endframe") and "first_last" in modes:
        return "first_last"
    if "first_frame" in modes or "first_last" in modes:
        return "first_frame" if "first_frame" in modes else "first_last"
    if has_refs and "reference" in modes:
        return "reference"
    return "text"


def reference_images(proj: Project, shot: dict) -> list[Path]:
    """Character sheets + location plate + props + the parent camera's approved frame (ViMax camera tree)."""
    refs: list[str] = []
    chars, locs, props = proj.characters(), proj.locations(), proj.props()
    for cid in shot.get("characters") or []:
        c = chars.get(cid) or {}
        st_id = (shot.get("stage") or {}).get(cid)
        stage_refs = [r for r in c.get("refs") or [] if isinstance(r, dict) and r.get("stage") == st_id]
        plain = [r if isinstance(r, str) else r.get("path") for r in (stage_refs or c.get("refs") or [])]
        refs += plain[:1]
    loc = locs.get(shot.get("location") or "")
    if loc and loc.get("refs"):
        refs.append(loc["refs"][0])
    for pid in shot.get("props") or []:
        if props.get(pid, {}).get("refs"):
            refs.append(props[pid]["refs"][0])
    if shot.get("camera_parent") and proj.exists("shot", shot["camera_parent"]):
        parent = proj.get("shot", shot["camera_parent"])
        if parent.get("keyframe"):
            refs.append(parent["keyframe"])
    out = []
    for r in refs:
        p = proj.path(r)
        if p and p.exists() and p not in out:
            out.append(p)
    return out


def keyframe_prompt(proj: Project, shot: dict, end: bool = False) -> str:
    film = proj.film
    parts = []
    if film.get("style_lock"):
        parts.append(f"Style: {film['style_lock']}.")
    framing = FRAMING.get(shot.get("framing"), shot.get("framing") or "medium shot")
    parts.append(f"{framing.capitalize()}, {str(shot.get('angle', 'eye_level')).replace('_', ' ')} angle, aspect {film['aspect']}.")
    loc = _location_line(proj, shot)
    if loc:
        parts.append(f"Location: {loc}.")
    chars = _char_block(proj, shot)
    crowd = shot.get("crowd") or ""
    if chars:
        parts.append("Characters (exactly these, exactly this look): " + " | ".join(chars) + ".")
        if crowd:
            parts.append(f"These {len(chars)} are the only named characters; everyone else is background: {crowd}.")
        else:
            parts.append(f"Exactly {len(chars)} {'person' if len(chars) == 1 else 'people'} in frame, each in a different pose.")
    elif crowd:
        parts.append(f"No named characters in frame; background: {crowd}.")
    else:
        parts.append("No people, no hands, no faces.")
    geo = staging_mod.describe(proj, shot)
    if geo and geo["text"]:
        parts.append("Staging (keep exactly): " + geo["text"])
    st = staging_mod.states_until(proj, shot)
    if st:
        parts.append("Current state (already happened): " + "; ".join(st) + ".")
    if shot.get("composition"):
        parts.append(f"Composition: {shot['composition']}.")
    beat = (shot.get("beats") or [{}])[-1 if end else 0].get("do") if shot.get("beats") else shot.get("action")
    if beat:
        parts.append(("Moment (end of shot): " if end else "Moment (start of shot): ") + beat + ".")
    if film.get("palette"):
        parts.append(f"Palette: {film['palette']}.")
    if shot.get("props"):
        props = proj.props()
        parts.append("Props visible: " + ", ".join(props[p]["name"] for p in shot["props"] if p in props) + ".")
    parts.append("Clean frame: no text, no subtitles, no watermark, no logo.")
    return " ".join(parts)


def video_prompt(proj: Project, shot: dict, caps: Capabilities, mode: str, short: bool = False) -> str:
    film = proj.film
    chars = proj.characters()
    dur = caps.nearest_duration(float(shot.get("duration") or 5))
    lines = []
    style = film.get("style_lock") or "cinematic, photographic"
    frames = "first frame and last frame" if mode == "first_last" else "first frame"
    if mode in ("first_frame", "first_last"):
        lines.append(f"[STYLE] {style}. Style, colours and character design stay exactly as in the {frames}.")
    else:
        lines.append(f"[STYLE] {style}.")
    framing = FRAMING.get(shot.get("framing"), shot.get("framing") or "medium shot")
    move = MOVES.get(shot.get("movement"), shot.get("movement") or "static")
    lines.append(f"[CAMERA] {dur:g} seconds, {framing}, {str(shot.get('angle', 'eye_level')).replace('_', ' ')}, {move}. {UNBROKEN}")
    if not short:
        comp = "; ".join(x for x in (shot.get("composition"), film.get("palette") and f"palette {film['palette']}",
                                     _location_line(proj, shot)) if x)
        if comp:
            lines.append(f"[COMPOSITION] {comp}.")
    geo = staging_mod.describe(proj, shot)
    if geo and geo["text"]:
        tail = ("These are the positions in the first frame; people move only as the beats say, and screen "
                "directions never flip." if kind_of(shot) == "action" else
                "Keep these positions, distances and directions for the whole shot.")
        lines.append(f"[STAGING] {geo['text']} {tail}")
    st = staging_mod.states_until(proj, shot)
    if st:
        lines.append("[STATE] Already happened: " + "; ".join(st) + ".")
    cb = _char_block(proj, shot)
    crowd = shot.get("crowd") or ""
    lines.append("[CHARACTERS] " + ((" | ".join(cb) + ".") if cb else ("No named characters." if crowd else "No people, no hands, no faces."))
                 + (f" Background, always in motion: {crowd.rstrip('.')}." if crowd else ""))
    beats = shot.get("beats") or []
    btxt = []
    kind = kind_of(shot)
    action = kind == "action"
    if mode in ("first_frame", "first_last"):
        btxt.append("The clip starts exactly on the first frame." if action else
                    "0-0.2 s: the frame is still, identical to the first frame.")
        if action:
            btxt.append("Motion starts immediately, at full real-world speed, with weight and momentum; "
                        "no slow motion.")
    if beats:
        for b in beats if not short else beats[:3]:
            btxt.append(f"{b.get('t', '')} s: {b.get('do', '')}.")
    elif shot.get("action"):
        btxt.append(shot["action"].rstrip(".") + ".")
    if shot.get("screen_direction"):
        btxt.append(f"Direction in frame: {shot['screen_direction']}.")
    if mode == "first_last":
        btxt.append("The clip ends exactly on the last frame." if action else
                    "Last 0.3 s: everyone holds still; the frame matches the last frame exactly.")
    elif action:
        btxt.append("The action is still moving at the last frame (we cut on the action); nobody stops or poses.")
    elif kind != "establishing":
        btxt.append("Last 0.3 s: everyone settles.")
    lines.append("[BEATS] " + " ".join(btxt))
    use_native = film.get("audio", {}).get("use_native_audio") and caps.native_audio
    spoken = [d for d in shot.get("dialogue") or [] if d.get("on_screen", True) and d.get("line")]
    if use_native and spoken:
        d = spoken[0]
        c = chars.get(d.get("speaker") or "", {})
        name = c.get("name", d.get("speaker") or "the speaker")
        vb = (c.get("voice") or {}).get("bible", "")
        lang = film.get("language", "en")
        lines.append(f'[SOUND] {name} says, in {lang}: "{d["line"]}" Voice: {vb}. Lips match the line exactly. '
                     f"Only {name} speaks; everyone else is silent. {shot.get('sound') or ''} No music.")
    else:
        snd = shot.get("sound") or "quiet room tone"
        lines.append(f"[SOUND] Only {snd}. Nobody speaks. No music, no cheering, no applause.")
    lines.append("[CONSTRAINTS] Only the people and objects in the first frame appear, the whole time; faces, "
                 "bodies and clothes stay the same; one continuous shot; a clean picture with no text, "
                 "subtitles or watermark." if mode != "text" else
                 "[CONSTRAINTS] Faces, bodies and clothes stay the same; one continuous shot; a clean picture "
                 "with no text, subtitles or watermark.")
    return "\n".join(lines)


def compile_shot(proj: Project, shot: dict, caps: Capabilities) -> dict:
    refs = reference_images(proj, shot)
    mode = resolve_mode(shot, caps, bool(refs))
    full = video_prompt(proj, shot, caps, mode)
    short = video_prompt(proj, shot, caps, mode, short=True)
    use = full
    if caps.prompt_char_limit and len(full) > caps.prompt_char_limit:
        use = short if len(short) <= caps.prompt_char_limit else short[: caps.prompt_char_limit]
    return {"mode": mode, "duration": caps.nearest_duration(float(shot.get("duration") or 5)),
            "keyframe": keyframe_prompt(proj, shot), "endframe": keyframe_prompt(proj, shot, end=True),
            "video": use, "video_full": full, "video_short": short, "refs": [str(r) for r in refs],
            "negative": "text, subtitles, watermark, extra limbs, extra people, deformed hands, scene cut"
            + (", background music, musical score, soundtrack, singing, cheering crowd, applause, laughter"
               if caps.native_audio else "")
            + (", people standing still, posing, spectators watching" if kind_of(shot) == "action" else "")}
