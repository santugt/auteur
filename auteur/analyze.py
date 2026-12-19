"""Reverse-engineer a reference video into a shot skeleton you can remake with your own bible.

Cheap first (AKeyS idea): cut detection + keyframes on CPU; only the chosen frames go to a VLM.
Also imports rea-video breakdowns (VIDEO.md shot tables / JSON).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import vision
from .project import Project
from .providers import Registry
from .util import extract_json, media_duration, write_yaml
from .writer import import_videomd_shots


def analyze_video(proj: Project, video: str | Path, describe: bool = True, reg: Registry | None = None,
                  fps: float = 4.0, make_shots: bool = True) -> dict:
    video = Path(video)
    out_dir = proj.root / "analysis" / video.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    dur = media_duration(video)
    tmp, frames = vision.sample_frames(video, fps, 320)
    try:
        cuts = vision.scene_cuts(frames, fps)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    bounds = [0.0] + cuts + [dur]
    shots = []
    for i, (a, b) in enumerate(zip(bounds, bounds[1:])):
        if b - a < 0.25:
            continue
        mid = (a + b) / 2
        frame = out_dir / f"shot_{i:03d}.png"
        from .util import ffmpeg
        ffmpeg("-ss", f"{mid:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=640:-2", str(frame))
        shots.append({"index": i, "start": round(a, 2), "end": round(b, 2), "duration": round(b - a, 2),
                      "frame": str(frame.relative_to(proj.root))})
    if shots:
        vision.contact_sheet([proj.root / s["frame"] for s in shots], out_dir / "contact_sheet.png")
    if describe and reg is not None and shots:
        vlm = reg.for_role(proj.film, "vlm")
        if vlm is not None:
            batch = 8
            for k in range(0, len(shots), batch):
                part = shots[k:k + batch]
                try:
                    txt = vlm.complete(
                        f"These {len(part)} frames are consecutive shots of one video. For each, describe it for "
                        "a remake. JSON: {\"shots\":[{\"description\":\"\",\"framing\":\"wide|medium|close|...\","
                        "\"movement\":\"static|push_in|pan|...\",\"characters\":\"\",\"location\":\"\","
                        "\"made_with\":\"live|ai|3d|code|screen\"}]}",
                        system="TASK: analyze\nYou are a film analyst.",
                        images=[proj.root / s["frame"] for s in part], json_mode=True)
                    for s, d in zip(part, extract_json(txt).get("shots", [])):
                        s.update({k2: v for k2, v in d.items() if k2 in
                                  ("description", "framing", "movement", "characters", "location", "made_with")})
                except Exception as e:
                    for s in part:
                        s.setdefault("description", f"(vlm failed: {e})")
    report = {"video": str(video), "duration": round(dur, 2), "cuts": cuts, "shots": shots,
              "avg_shot_length": round(dur / max(1, len(shots)), 2)}
    write_yaml(out_dir / "analysis.yaml", report)
    if make_shots and shots:
        report["created_shots"] = import_videomd_shots(proj, [{**s, "source": {"video": video.name, "start": s["start"]}}
                                                              for s in shots])
    proj.log("analyze", video=video.name, shots=len(shots))
    return report


def import_videomd(proj: Project, path: str | Path) -> list[str]:
    """Read shot rows from a VIDEO.md / report (markdown table with a time and a description) or a JSON list."""
    text = Path(path).read_text(encoding="utf-8")
    if text.lstrip().startswith(("[", "{")):
        data = json.loads(text)
        shots = data.get("shots", data) if isinstance(data, dict) else data
        return import_videomd_shots(proj, shots)
    shots = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= set("-: "):
            continue
        m = re.search(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*s?", cells[0]) or \
            re.search(r"(\d+(?:\.\d+)?)\s*s?\s*[-–]\s*(\d+(?:\.\d+)?)", " ".join(cells[:2]))
        if not m:
            continue
        a, b = float(m.group(1)), float(m.group(2))
        desc = max(cells[1:], key=len)
        shots.append({"duration": round(b - a, 2), "description": desc, "source": {"start": a}})
    return import_videomd_shots(proj, shots)
