"""Pixel analysis without a GPU: dHash, sharpness, exposure, colour temperature, saliency,
transition risk (FrameBridge's 6 weighted dimensions), keyframe extraction and scene-cut
detection (framewise's dHash + Laplacian + scene diff).
"""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from .util import ffmpeg


def load(path, size=(160, 90), mode="RGB") -> np.ndarray:
    im = Image.open(path).convert(mode).resize(size, Image.BILINEAR)
    return np.asarray(im, dtype=np.float32)


def gray(path, size=(160, 90)) -> np.ndarray:
    return load(path, size, "L")


def dhash(path) -> int:
    g = gray(path, (9, 8))
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def sharpness(path) -> float:
    g = gray(path, (320, 180))
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return float(lap.var())


def exposure(path) -> dict:
    rgb = load(path)
    lum = rgb.mean()
    temp = float(rgb[..., 0].mean() - rgb[..., 2].mean())     # >0 warm, <0 cool
    sat = float((rgb.max(axis=2) - rgb.min(axis=2)).mean())
    return {"luma": float(lum), "temp": temp, "sat": sat}


def _edges(g: np.ndarray) -> np.ndarray:
    gx = np.abs(np.diff(g, axis=1))[:-1, :]
    gy = np.abs(np.diff(g, axis=0))[:, :-1]
    return gx + gy


def saliency(path) -> dict:
    """Edge-energy centroid and spread: a cheap stand-in for 'where the subject is and how big'."""
    e = _edges(gray(path))
    h, w = e.shape
    total = e.sum() + 1e-6
    ys, xs = np.mgrid[0:h, 0:w]
    cx, cy = float((e * xs).sum() / total / w), float((e * ys).sum() / total / h)
    thr = np.quantile(e, 0.8)
    mask = e >= thr
    area = float(mask.mean())
    return {"cx": cx, "cy": cy, "area": area}


def _ramp(x, lo, hi):
    return float(np.clip((x - lo) / (hi - lo), 0, 1))


WEIGHTS = {"subject_displacement": 0.22, "subject_scale": 0.11, "composition": 0.16,
           "lighting": 0.17, "colour": 0.14, "scene_structure": 0.20}


def transition_risk(first, last) -> dict:
    """0-100 risk that a video model morphs badly between two keyframes (FrameBridge weights)."""
    s1, s2 = saliency(first), saliency(last)
    e1, e2 = exposure(first), exposure(last)
    g1, g2 = gray(first), gray(last)
    disp = float(np.hypot(s1["cx"] - s2["cx"], s1["cy"] - s2["cy"])) * 100
    scale = abs(np.log((s1["area"] + 1e-3) / (s2["area"] + 1e-3)))
    ed1, ed2 = _edges(g1), _edges(g2)
    corr = float(np.corrcoef(ed1.flatten(), ed2.flatten())[0, 1]) if ed1.std() > 0 and ed2.std() > 0 else 0.0
    q1 = [g1[:45, :80].mean(), g1[:45, 80:].mean(), g1[45:, :80].mean(), g1[45:, 80:].mean()]
    q2 = [g2[:45, :80].mean(), g2[:45, 80:].mean(), g2[45:, :80].mean(), g2[45:, 80:].mean()]
    comp = float(np.mean(np.abs(np.array(q1) - np.array(q2))))
    dims = {
        "subject_displacement": _ramp(disp, 1.5, 42) * 100,
        "subject_scale": _ramp(scale, 0.04, 0.62) * 100,
        "composition": _ramp(comp, 5, 58) * 100,
        "lighting": _ramp(abs(e1["luma"] - e2["luma"]), 6, 70) * 100,
        "colour": _ramp(abs(e1["temp"] - e2["temp"]), 4, 50) * 100,
        "scene_structure": _ramp((1 - max(corr, 0)) * 100, 10, 85) * 100,
    }
    score = sum(dims[k] * w for k, w in WEIGHTS.items())
    worst = max(dims, key=dims.get)
    if dims[worst] > 85:                       # one collapsed dimension dominates
        score = max(score, dims[worst] * 0.8)
    level = "low" if score < 30 else "medium" if score < 55 else "high"
    recs = []
    if dims["subject_displacement"] > 60:
        recs.append("Subject travels far between frames: shorten the move or add a midpoint keyframe.")
    if dims["subject_scale"] > 60:
        recs.append("Subject size changes a lot: use a camera move (push in) instead, or split the shot.")
    if dims["lighting"] > 60:
        recs.append("Exposure jumps: match lighting in both keyframes, or motivate it (a lamp turns on).")
    if dims["scene_structure"] > 70:
        recs.append("Backgrounds don't match: the model will morph the set. Regenerate the end frame from the first.")
    if dims["colour"] > 60:
        recs.append("Colour temperature differs: grade both frames to the same palette.")
    return {"score": round(score, 1), "level": level, "dimensions": {k: round(v, 1) for k, v in dims.items()},
            "worst": worst, "recommendations": recs}


# ---------------- video frames ----------------

def sample_frames(video, fps: float = 4.0, size: int = 320) -> tuple[Path, list[Path]]:
    tmp = Path(tempfile.mkdtemp(prefix="auteur_frames_"))
    ffmpeg("-i", str(video), "-vf", f"fps={fps},scale={size}:-2", str(tmp / "f_%05d.png"))
    return tmp, sorted(tmp.glob("f_*.png"))


def scene_cuts(frames: list[Path], fps: float, threshold: float = 32.0) -> list[float]:
    """Timestamps (s) where consecutive frames differ strongly: cuts inside a clip."""
    cuts = []
    prev = None
    for i, f in enumerate(frames):
        g = gray(f, (64, 36))
        if prev is not None:
            d = float(np.abs(g - prev).mean())
            hist_d = float(np.abs(np.histogram(g, 16, (0, 255))[0] - np.histogram(prev, 16, (0, 255))[0]).sum() / g.size * 50)
            if d > threshold or (d > threshold * 0.6 and hist_d > 40):
                cuts.append(round(i / fps, 2))
        prev = g
    return cuts


def extract_keyframes(video, out_dir, fps: float = 2.0, dedupe: int = 10, blur_min: float = 15.0,
                      max_frames: int = 60) -> list[dict]:
    """framewise-style: sample, drop blurry, drop near-duplicates (dHash), keep cuts and first/last."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp, frames = sample_frames(video, fps, 640)
    try:
        cuts = set(scene_cuts(frames, fps))
        kept, hashes = [], []
        for i, f in enumerate(frames):
            t = round(i / fps, 2)
            reason = "first" if i == 0 else "last" if i == len(frames) - 1 else "scene-cut" if t in cuts else "unique"
            sh = sharpness(f)
            if reason == "unique" and sh < blur_min:
                continue
            h = dhash(f)
            if reason == "unique" and any(hamming(h, x) <= dedupe for x in hashes):
                continue
            hashes.append(h)
            dst = out_dir / f"kf_{len(kept):03d}_{t:07.2f}s.png"
            shutil.copyfile(f, dst)
            kept.append({"path": str(dst), "t": t, "reason": reason, "sharpness": round(sh, 1), "dhash": f"{h:016x}"})
            if len(kept) >= max_frames:
                break
        return kept
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def first_last_frame(video, out_dir) -> tuple[Path, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    a, b = out_dir / "first.png", out_dir / "last.png"
    ffmpeg("-i", str(video), "-frames:v", "1", str(a))
    ffmpeg("-sseof", "-0.1", "-i", str(video), "-frames:v", "1", "-update", "1", str(b))
    return a, b


def contact_sheet(paths: list, out, cols: int = 6, thumb: int = 240) -> Path:
    ims = [Image.open(p).convert("RGB") for p in paths]
    if not ims:
        raise ValueError("no frames")
    th = int(thumb * ims[0].height / ims[0].width)
    rows = (len(ims) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb, rows * th), (16, 16, 16))
    for i, im in enumerate(ims):
        sheet.paste(im.resize((thumb, th)), ((i % cols) * thumb, (i // cols) * th))
    sheet.save(out)
    return Path(out)
