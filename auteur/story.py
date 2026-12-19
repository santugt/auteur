"""Story logic first: a film has to make sense before it can be directed.

Three layers, cheapest first:
1. Deterministic checks on the scene's beats and the shot list (free, instant):
   every beat is shown, causes come before effects, something released is shown landing,
   two opponents are seen together before they are cut apart, action is cut short.
2. `sense_check`: an LLM reads the beats + every shot WITH its computed staging (who is where, how far)
   and answers as a first-time viewer: what is confusing, unmotivated, or unintentionally comic.
3. `review`: a vision model watches the storyboard (keyframes in order) or the rendered cut (first/mid/last
   frame of each shot) and reports where geography, direction or cause-and-effect break.
"""
from __future__ import annotations

import json
import re
import shutil

from PIL import Image, ImageDraw

from . import staging
from .project import Project
from .util import AuteurError, extract_json, ffmpeg, media_duration

ACTION = re.compile(r"\b(charg\w*|gallop\w*|run\w*|rush\w*|leap\w*|jump\w*|fall\w*|crash\w*|strik\w*|slash\w*|"
                    r"swing\w*|fir(e|es|ed|ing)|shoot\w*|loos\w*|releas\w*|throw\w*|hurl\w*|explod\w*|"
                    r"collid\w*|dodg\w*|duck\w*|stagger\w*|lunge\w*|race\w*|circl\w*|knock\w*|hit\w*)\b", re.I)
RELEASE = re.compile(r"\b(loos(es|ed|ing)|releas\w*|fir(e|es|ed|ing)|shoot\w*|throw(s|ing)?|hurl\w*|launch\w*)\b", re.I)
NEGATED = re.compile(r"\b(no ?one|nobody|none|not|never|without|no)\b( \w+){0,2} (watch\w*|spectator\w*|cheer\w*|audience|onlooker\w*)", re.I)
TRAVEL = re.compile(r"\b(charg\w*|gallop\w*|run\w*|rush\w*|ride\w*|rides|advance\w*|cross\w*|race\w*|flee\w*)\b", re.I)
SPECTATOR = re.compile(r"\b(watch\w*|spectator\w*|audience|onlooker\w*|ring around|form a ring|stand silent|cheer\w*)\b", re.I)


def text_of(shot: dict) -> str:
    return " ".join([shot.get("action") or ""] + [b.get("do", "") for b in shot.get("beats") or []])


def kind_of(shot: dict) -> str:
    if shot.get("kind"):
        return shot["kind"]
    if shot.get("dialogue"):
        return "dialogue"
    t = text_of(shot)
    if ACTION.search(t):
        return "action"
    if shot.get("framing") in ("extreme_wide", "wide") and not shot.get("characters"):
        return "establishing"
    if shot.get("framing") == "insert":
        return "insert"
    return "drama"


def _issue(rule, sev, msg, fix="", shot=None):
    d = {"rule": rule, "severity": sev, "message": msg, "fix": fix}
    if shot:
        d["shot"] = shot
    return d


def check_story(proj: Project) -> dict:
    """Deterministic story and cutting logic, per scene. Returns {"issues": [...], "counts": {...}}."""
    issues = []
    shots_all = proj.list("shot")
    for sc in proj.list("scene"):
        shots = [s for s in shots_all if s.get("scene") == sc["id"]]
        if not shots:
            continue
        beats = sc.get("beats") or []
        ids = [b.get("id") for b in beats]
        first_shot_of = {}
        for i, s in enumerate(shots):
            if s.get("beat") and s["beat"] not in first_shot_of:
                first_shot_of[s["beat"]] = i
        for b in beats:
            if b.get("id") not in first_shot_of:
                issues.append(_issue("S01-beat-unseen", "error", f"{sc['id']}: beat '{b.get('id')}' ({b.get('what', '')}) "
                                     "has no shot: the audience never sees it happen.", "Add a shot with beat: " + str(b.get("id"))))
            c = b.get("cause")
            if c and c in ids and b.get("id") in first_shot_of and c in first_shot_of and first_shot_of[c] > first_shot_of[b["id"]]:
                issues.append(_issue("S02-effect-before-cause", "error",
                                     f"{sc['id']}: '{b['id']}' is shown before its cause '{c}'.", "Reorder the shots."))
        if beats and any(not s.get("beat") for s in shots):
            n = sum(1 for s in shots if not s.get("beat"))
            issues.append(_issue("S03-shot-without-beat", "warn", f"{sc['id']}: {n} shot(s) serve no story beat.",
                                 "Give each shot a beat, or cut it."))
        st = sc.get("staging") or {}
        axis = st.get("axis") or []
        # S04: opponents must be seen together before being cut apart
        if len(axis) == 2:
            both_seen = False
            for s in shots:
                on = set(s.get("characters") or []) | set(s.get("props") or [])
                riders = _riders(st, s.get("beat"))
                on |= {r for r, v in riders.items() if v in on}
                if set(axis) <= on:
                    both_seen = True
                elif on & set(axis) and not both_seen and kind_of(s) != "establishing":
                    issues.append(_issue("S04-no-shared-space", "warn",
                                         f"{s['id']}: we cut to one side of the fight before ever seeing both "
                                         f"{axis[0]} and {axis[1]} in one frame; the audience cannot tell where "
                                         "they are or how far apart.", "Put a wide shot with both sides first.", s["id"]))
                    both_seen = True  # report once
        elif sum(1 for c in sc.get("characters") or []) >= 2 and len(shots) >= 4 and any(
                kind_of(s) == "action" for s in shots):
            issues.append(_issue("S05-no-staging", "warn", f"{sc['id']}: an action scene with no blocking map: "
                                 "distances and left/right will be random from shot to shot.",
                                 "Add scene.staging (axis, positions per beat): see auteur/staging.py."))
        # S06: something released must be seen arriving
        for i, s in enumerate(shots):
            if RELEASE.search(text_of(s)):
                ahead = shots[i + 1:i + 3]          # the payoff may come after a reverse shot of the other archer
                chain = {s["id"]} | {o["id"] for o in ahead}
                linked = any((o.get("link") or {}).get("to") in chain for o in ahead)
                paid = any(re.search(r"\b(hit\w*|strik\w*|land\w*|impact\w*|pierc\w*|knock\w*|flies|flight|"
                                     r"streak\w*|smash\w*)\b", text_of(o), re.I) for o in ahead)
                if not linked and not paid:
                    issues.append(_issue("S06-no-payoff", "warn", f"{s['id']}: something is released but the next shot "
                                         "does not show it flying or landing; the action goes nowhere.",
                                         "Follow with a flight or impact shot (link: {to: this, type: cause}).", s["id"]))
            # S07: long action reads as slow motion
            if kind_of(s) == "action" and float(s.get("duration") or 0) > 4.5:
                issues.append(_issue("S07-long-action", "warn", f"{s['id']}: {s.get('duration')}s of action in one "
                                     "clip; video models slow it down and it reads as floaty.",
                                     "Split into 2-4 s shots cut on the action.", s["id"]))
            # S08: spectators in a fight read as an arena show
            if kind_of(s) in ("action", "establishing") and SPECTATOR.search(NEGATED.sub("", text_of(s) + " " + (s.get("crowd") or ""))):
                issues.append(_issue("S08-spectators", "warn", f"{s['id']}: people watching the fight: it reads as an "
                                     "arena or a show, not a war.", "Keep the background fighting, not watching.", s["id"]))
    counts = {sev: sum(1 for x in issues if x["severity"] == sev) for sev in ("error", "warn", "info")}
    return {"issues": issues, "counts": counts}


def _riders(st: dict, beat: str | None) -> dict:
    b = (st.get("beats") or {}).get(beat) or {}
    return {k: v.get("on") for k, v in b.items() if isinstance(v, dict) and v.get("on")}


def shot_digest(proj: Project, shots: list[dict] | None = None) -> str:
    """The shot list as a viewer would experience it, including computed staging."""
    lines = []
    for s in shots or proj.list("shot"):
        geo = staging.describe(proj, s)
        d = "; ".join(f'{x.get("speaker")}: "{x.get("line")}"' for x in s.get("dialogue") or [])
        lines.append(f"- {s['id']} [{s.get('duration')}s, {s.get('framing')}, {s.get('movement')}, {kind_of(s)}"
                     f"{', beat ' + s['beat'] if s.get('beat') else ''}] {text_of(s)}"
                     + (f" | SAYS {d}" if d else "") + (f" | STAGING {geo['text']}" if geo and geo["text"] else ""))
    return "\n".join(lines)


SENSE_SYSTEM = ("You are a film editor and story supervisor watching a cut for the first time. You judge only whether "
                "the audience will understand it and feel what is intended. Be concrete and brief.")


def sense_check(proj: Project, reg) -> dict:
    """LLM pass: does the sequence make sense to a first-time viewer? Returns issues + score (1-5)."""
    llm = reg.for_role(proj.film, "llm")
    if llm is None:
        raise AuteurError("no llm provider set")
    beats = []
    for sc in proj.list("scene"):
        for b in sc.get("beats") or []:
            beats.append(f"- {sc['id']}.{b.get('id')}: {b.get('what', '')}"
                         + (f" (because of {b['cause']})" if b.get("cause") else ""))
    prompt = (f"FILM: {proj.film['title']}. {proj.film.get('logline', '')}\nINTENDED TONE: {proj.film.get('genre', '')}\n\n"
              "STORY BEATS (what must be understood, in order):\n" + ("\n".join(beats) or "(none given)") +
              "\n\nSHOT LIST AS CUT:\n" + shot_digest(proj) +
              "\n\nAnswer as JSON: {\"score\": 1-5 (5 = clear and gripping), \"summary\": \"...\", \"issues\": "
              "[{\"shot\": id, \"severity\": \"error|warn\", \"problem\": \"...\", \"fix\": \"...\"}]}. Look for: "
              "where the viewer loses track of who is where or how far apart; actions with no visible cause or "
              "no visible result; moments that would read as unintentionally comic or stagey (people watching a "
              "battle, frozen poses, magic that looks silly); shots that do not move the story; wrong tone.")
    out = llm.complete(prompt, system="TASK: review\n" + SENSE_SYSTEM, json_mode=True)
    data = extract_json(out)
    if not isinstance(data, dict):
        raise AuteurError("sense check: model did not return JSON")
    proj.log("sense_check", score=data.get("score"), issues=len(data.get("issues") or []))
    (proj.root / "analysis").mkdir(exist_ok=True)
    (proj.root / "analysis" / "sense_check.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))
    return data


def _frames_for_review(proj: Project, cut: bool) -> list[tuple[str, list]]:
    """[(label, [image paths])] in shot order: keyframes (storyboard) or first/mid/last of selected takes."""
    out = []
    tmp = proj.tmp_dir() / "review"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for s in proj.list("shot"):
        imgs = []
        if cut and s.get("selected_take"):
            v = proj.path(proj.get("take", s["selected_take"])["object"])
            dur = media_duration(v)
            for j, t in enumerate((0.05, dur / 2, max(0, dur - 0.15))):
                p = tmp / f"{s['id']}_{j}.jpg"
                ffmpeg("-ss", f"{t:.2f}", "-i", str(v), "-frames:v", "1", "-vf", "scale=480:-1", str(p))
                imgs.append(p)
        elif s.get("keyframe"):
            imgs.append(proj.path(s["keyframe"]))
        if imgs:
            out.append((s["id"], imgs))
    return out


def storyboard_sheet(proj: Project, cut: bool = False, path=None):
    rows = _frames_for_review(proj, cut)
    if not rows:
        raise AuteurError("nothing to review: make keyframes (storyboard) or render shots (--cut) first")
    per = max(len(r[1]) for r in rows)
    W, H = 360, 203
    cols = 1 if per > 1 else 4
    n = len(rows)
    nrows = n if per > 1 else (n + cols - 1) // cols
    sheet = Image.new("RGB", ((W * per if per > 1 else W * cols), nrows * (H + 20)), (16, 16, 18))
    d = ImageDraw.Draw(sheet)
    for i, (sid, imgs) in enumerate(rows):
        r, c = (i, 0) if per > 1 else divmod(i, cols)
        for j, p in enumerate(imgs):
            im = Image.open(p).convert("RGB")
            im.thumbnail((W, H))
            x = (j if per > 1 else c) * W
            sheet.paste(im, (x, r * (H + 20)))
        d.text(((0 if per > 1 else c * W) + 4, r * (H + 20) + H + 3), f"{i + 1}. {sid}", fill=(230, 230, 225))
    path = path or (proj.root / "analysis" / ("cut_review.jpg" if cut else "storyboard.jpg"))
    path.parent.mkdir(exist_ok=True)
    sheet.save(path, quality=88)
    return path


def review(proj: Project, reg, cut: bool = False) -> dict:
    """Vision pass over the storyboard (default) or the rendered cut (`cut=True`: first/mid/last frames)."""
    vlm = reg.for_role(proj.film, "vlm") or reg.for_role(proj.film, "llm")
    if vlm is None:
        raise AuteurError("no vlm provider set")
    sheet = storyboard_sheet(proj, cut)
    what = ("each row is one shot: its first, middle and last frame" if cut else
            "the storyboard: one keyframe per shot, numbered in cut order")
    prompt = (f"FILM: {proj.film['title']}. {proj.film.get('logline', '')}\nThe image shows {what}.\n\n"
              "SHOT LIST:\n" + shot_digest(proj) +
              "\n\nWatch it as the audience. Answer as JSON: {\"score\": 1-5, \"summary\": \"...\", \"issues\": "
              "[{\"shot\": id, \"severity\": \"error|warn\", \"problem\": \"...\", \"fix\": \"...\"}]}. Check: "
              "does each cut keep the geography (who is left/right, how far apart, same side of the action); "
              "does every action land (release -> flight -> impact); is there real motion where there should be; "
              "is the scale and tone right, or does anything look staged, toy-like or comic; do faces, costumes "
              "and props stay the same.")
    out = vlm.complete(prompt, system="TASK: review\n" + SENSE_SYSTEM, images=[sheet], json_mode=True)
    data = extract_json(out)
    if not isinstance(data, dict):
        raise AuteurError("review: model did not return JSON")
    data["sheet"] = str(sheet.relative_to(proj.root))
    name = "cut_review.json" if cut else "storyboard_review.json"
    (proj.root / "analysis" / name).write_text(json.dumps(data, indent=1, ensure_ascii=False))
    proj.log("review", cut=cut, score=data.get("score"), issues=len(data.get("issues") or []))
    return data
