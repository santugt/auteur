"""Automatic QC for every video take - detect, don't trust:
 - duration short/long vs request
 - cuts INSIDE the clip (models return 2-3 shots for one request)
 - first frame drifted from the approved keyframe (dHash distance)
 - brightness / colour-temperature drift over the clip (e.g. clips darkening and cooling)
 - frozen clip (no motion)
 - first frame unusually sharp vs the rest (a known artefact: drop it)
Verdict: pass | warn | fail, with fixes in cheapest-first order: trim -> code fix -> re-render.
"""
from __future__ import annotations

import shutil

import numpy as np

from . import vision
from .project import Project
from .story import TRAVEL, kind_of, text_of
from .util import media_duration

# Mean absolute frame difference (0-255 at 64x36, 4 fps). Kurukshetra test: frozen bow draws 1.2-1.9,
# "charges" whose chariot barely moved ~6 (camera motion) -> also check subject travel.
ACTION_MOTION = 4.0


def check_take(proj: Project, take: dict, shot: dict) -> dict:
    path = proj.path(take["object"])
    issues, metrics = [], {}
    try:
        dur = media_duration(path)
    except Exception as e:
        return {"verdict": "fail", "issues": [f"unreadable video: {e}"], "metrics": {}}
    metrics["duration"] = round(dur, 2)
    want = float(shot.get("duration") or 5)
    if dur < want - 0.6:
        issues.append(("warn", f"clip is {dur:.1f}s, shot wants {want:.1f}s", "extend in assembly (hold last frame) or re-render"))
    fps = 4.0
    tmp, frames = vision.sample_frames(path, fps, 320)
    try:
        if not frames:
            return {"verdict": "fail", "issues": ["no frames decoded"], "metrics": metrics}
        cuts = [c for c in vision.scene_cuts(frames, fps) if 0.3 < c < dur - 0.3]
        metrics["internal_cuts"] = cuts
        if cuts:
            issues.append(("fail" if len(cuts) > 1 else "warn",
                           f"model cut inside the clip at {cuts} s",
                           "trim to the longest clean segment; else re-render with the unbroken-take sentence first"))
        if shot.get("keyframe") and proj.path(shot["keyframe"]).exists() and take.get("mode") in ("first_frame", "first_last"):
            d = vision.hamming(vision.dhash(frames[0]), vision.dhash(proj.path(shot["keyframe"])))
            metrics["first_frame_dhash"] = d
            if d > 20:
                issues.append(("warn", f"first frame differs from the keyframe (dHash {d}/64)",
                               "check the provider really used first-frame mode"))
        e0, e1 = vision.exposure(frames[0]), vision.exposure(frames[-1])
        metrics["luma_drift"] = round(e1["luma"] - e0["luma"], 1)
        metrics["temp_drift"] = round(e1["temp"] - e0["temp"], 1)
        if abs(metrics["luma_drift"]) > 25 and not cuts:
            issues.append(("warn", f"brightness drifts {metrics['luma_drift']:+.0f} over the clip",
                           "re-grade the clip to its first frame, or trim the drifted tail"))
        if abs(metrics["temp_drift"]) > 18 and not cuts:
            issues.append(("warn", f"colour temperature drifts {metrics['temp_drift']:+.0f}", "re-grade to the first frame, or trim the tail"))
        if len(frames) >= 3:
            diffs = [float(np.abs(vision.gray(frames[i], (64, 36)) - vision.gray(frames[i + 1], (64, 36))).mean())
                     for i in range(len(frames) - 1)]
            metrics["motion"] = round(float(np.mean(diffs)), 2)
            sal0, sal1 = vision.saliency(frames[0]), vision.saliency(frames[-1])
            metrics["travel"] = round(((sal1["cx"] - sal0["cx"]) ** 2 + (sal1["cy"] - sal0["cy"]) ** 2) ** 0.5, 3)
            kind = kind_of(shot)
            if metrics["motion"] < 0.4:
                issues.append(("warn", "almost no motion: reads as a still", "add a moving element or a camera move"))
            elif kind == "action" and metrics["motion"] < ACTION_MOTION:
                issues.append(("warn", f"action shot barely moves (motion {metrics['motion']} < {ACTION_MOTION}): "
                               "it will read as posing", "re-render shorter, with first_last frames, or a moving camera"))
            if kind == "action" and TRAVEL.search(text_of(shot)) and metrics["travel"] < 0.04 \
                    and shot.get("movement") in ("static", None, ""):
                issues.append(("warn", "travel shot: the subject stays in the same place in frame",
                               "use first_last with an end frame where the subject has moved, or track with the camera"))
            s0, s1 = vision.sharpness(frames[0]), float(np.median([vision.sharpness(f) for f in frames[1:4]]))
            if s1 > 0 and s0 > s1 * 2.5:
                issues.append(("info", "first frame much sharper than the rest", "drop the first frame in assembly"))
                metrics["drop_first_frame"] = True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    sev = [s for s, _, _ in issues]
    verdict = "fail" if "fail" in sev else "warn" if "warn" in sev else "pass"
    return {"verdict": verdict, "metrics": metrics,
            "issues": [{"severity": s, "message": m, "fix": f} for s, m, f in issues]}


RANK = {"pass": 0, "warn": 1, "fail": 2}


def best_take(takes: list[dict]) -> dict | None:
    if not takes:
        return None
    return sorted(takes, key=lambda t: (RANK.get((t.get("qc") or {}).get("verdict", "warn"), 1),
                                         len((t.get("qc") or {}).get("issues", [])),
                                         -(t.get("qc") or {}).get("metrics", {}).get("motion", 0)))[0]


def qc_all(proj: Project, shot_ids: list[str] | None = None, recheck: bool = False) -> dict:
    out = {}
    for sh in proj.list("shot"):
        if shot_ids and sh["id"] not in shot_ids:
            continue
        for t in proj.takes_for(sh["id"], "video"):
            if recheck or not t.get("qc"):
                t["qc"] = check_take(proj, t, sh)
                proj.put("take", t)
            out[t["id"]] = t["qc"]
    return out
