"""Generation: character sheets, location plates, keyframes (N candidates + vision judge),
end frames, and video takes. Every output is an immutable Take; identical requests are served
from cache (free re-runs); every paid call passes the budget guard and is logged.
"""
from __future__ import annotations
from PIL import Image

import random
from pathlib import Path

from . import cost, prompts, qc
from .project import Project
from .providers import ImageRequest, Registry, VideoRequest
from .util import AuteurError, extract_json, now_iso, sha256_file, stable_hash


def _store_take(proj: Project, shot_id: str, kind: str, media, provider, mode: str, prompt: str,
                request_hash: str, cost_usd: float, seed=None, role: str = "", meta: dict | None = None) -> dict:
    rel = proj.store_bytes(media.data, media.ext)
    take = proj.put("take", {"id": proj.new_id("take", f"{shot_id}_{kind}_{request_hash[:6]}"),
                             "shot": shot_id, "kind": kind, "object": rel, "provider": provider.profile,
                             "model": provider.model, "mode": mode, "request_hash": request_hash,
                             "prompt": prompt, "seed": seed, "cost_usd": round(cost_usd, 4),
                             "created": now_iso(), "role": role, "meta": {**(media.meta or {}), **(meta or {})}})
    proj.log("generate", role={"image": "image", "video": "video", "audio": "tts"}.get(kind, kind),
             shot=shot_id, take=take["id"], provider=provider.profile, model=provider.model, cost_usd=cost_usd)
    return take


def judge(proj: Project, reg: Registry, candidates: list[Path], target: str, refs: list[Path]) -> tuple[int, str]:
    """ViMax-style best-image selection: a vision model compares candidates against the references."""
    if len(candidates) == 1:
        return 0, "single candidate"
    vlm = reg.for_role(proj.film, "vlm")
    if vlm is None:
        return 0, "no vlm configured: first candidate"
    prompt = (f"TARGET: {target}\n\nThe first {len(refs)} image(s) are approved REFERENCES (identity, costume, set). "
              f"The next {len(candidates)} images are CANDIDATES numbered 0..{len(candidates) - 1}. "
              "Pick the candidate most consistent with the references AND the target: same face, hair, costume, "
              "marks, set and palette; correct number of people; no extra limbs, no text, clean composition. "
              'JSON: {"best": <index>, "scores": [<0-10 per candidate>], "reason": ""}')
    try:
        out = vlm.complete(prompt, system="TASK: judge\nYou are a meticulous continuity supervisor.",
                           images=list(refs) + list(candidates), json_mode=True)
        data = extract_json(out)
        best = int(data.get("best", 0))
        if not 0 <= best < len(candidates):
            best = 0
        return best, str(data.get("reason", ""))
    except Exception as e:   # a judge failure must never lose generated images
        return 0, f"judge failed ({e}); first candidate kept"


def _gen_images(proj, reg, shot_id, prompt, refs, n, role, aspect, force=False) -> list[dict]:
    img = reg.for_role(proj.film, "image")
    if img is None:
        raise AuteurError("no image provider set (film.yaml providers.image)")
    req_hash = stable_hash({"p": img.profile, "m": img.model, "prompt": prompt, "aspect": aspect, "n": n,
                            "refs": [sha256_file(r) for r in refs], "role": role})
    cached = [t for t in proj.takes_for(shot_id, "image") if t["request_hash"] == req_hash and proj.path(t["object"]).exists()]
    if cached and not force:
        return cached
    expected = cost.ensure_budget(proj, img, "image", n)
    media = img.image(ImageRequest(prompt=prompt, aspect=aspect, refs=refs, n=n, seed=random.randint(1, 2**31 - 1)))
    per = expected / max(1, len(media))
    return [_store_take(proj, shot_id, "image", m, img, "image", prompt, req_hash, per, role=role) for m in media]


# ---------------- bible sheets ----------------

def character_sheet_prompt(proj: Project, char: dict, stage: dict) -> str:
    film = proj.film
    return (f"Character reference sheet for a film. Style: {film['style_lock'] or 'cinematic, photographic'}. "
            f"{char['name']}: {char.get('description', '')}. Age {stage.get('age', '')}. Look: {stage.get('look', '')}. "
            f"Wardrobe: {stage.get('wardrobe', '')}. Distinctive marks: {stage.get('marks', '')}. "
            "Layout: full-body front view, three-quarter view, side profile, back view, plus three head close-ups "
            "(neutral, happy, angry). Same person, same clothes in every view. Plain light-grey background, even "
            "soft light, no text, no labels, no watermark.")


def location_plate_prompt(proj: Project, loc: dict) -> str:
    film = proj.film
    return (f"Establishing wide shot of a film location, no people. Style: {film['style_lock'] or 'cinematic'}. "
            f"{loc['name']}: {loc.get('description', '')}. Lighting: {loc.get('lighting', '')}. "
            f"Time of day: {loc.get('time_of_day', '')}. Palette: {film['palette']}. Aspect {film['aspect']}. "
            "Clear readable geography, room for actors to stand, no text, no watermark.")


def make_sheets(proj: Project, reg: Registry, kind: str = "all", ids: list[str] | None = None,
                candidates: int = 3, force: bool = False) -> dict:
    """Generate candidates; the judge picks one; it becomes the approved ref unless one exists."""
    out = {}
    if kind in ("all", "character"):
        for c in proj.list("character"):
            if ids and c["id"] not in ids:
                continue
            if c.get("refs") and not force:
                continue
            for st in c.get("stages") or [{"id": "default"}]:
                pr = character_sheet_prompt(proj, c, st)
                takes = _gen_images(proj, reg, c["id"], pr, [], candidates, f"sheet:{st.get('id')}", "16:9", force)
                best, why = judge(proj, reg, [proj.path(t["object"]) for t in takes], pr, [])
                ref = takes[best]["object"]
                entry = ref if st.get("id") in (None, "default") else {"path": ref, "stage": st.get("id")}
                c["refs"] = [r for r in c.get("refs") or [] if not (isinstance(r, dict) and r.get("stage") == st.get("id"))]
                c["refs"].insert(0, entry)
                out[f"{c['id']}:{st.get('id')}"] = {"ref": ref, "candidates": [t["id"] for t in takes], "why": why}
            proj.put("character", c)
    if kind in ("all", "location"):
        for loc in proj.list("location"):
            if ids and loc["id"] not in ids:
                continue
            if loc.get("refs") and not force:
                continue
            pr = location_plate_prompt(proj, loc)
            takes = _gen_images(proj, reg, loc["id"], pr, [], candidates, "plate", proj.film["aspect"], force)
            best, why = judge(proj, reg, [proj.path(t["object"]) for t in takes], pr, [])
            loc["refs"] = [takes[best]["object"]] + [r for r in loc.get("refs") or [] if r != takes[best]["object"]]
            proj.put("location", loc)
            out[loc["id"]] = {"ref": loc["refs"][0], "candidates": [t["id"] for t in takes], "why": why}
    return out


def pick_ref(proj: Project, kind: str, entity_id: str, take_id: str, stage: str | None = None) -> None:
    """Human override: make a specific candidate the approved reference."""
    t = proj.get("take", take_id)
    e = proj.get(kind, entity_id)
    entry = t["object"] if not stage or stage == "default" else {"path": t["object"], "stage": stage}
    e["refs"] = [entry] + [r for r in e.get("refs") or [] if r != t["object"]]
    proj.put(kind, e)


# ---------------- keyframes ----------------

def make_keyframes(proj: Project, reg: Registry, shot_ids: list[str] | None = None, candidates: int = 3,
                   end_frames: bool = False, force: bool = False) -> dict:
    out = {}
    vid = reg.for_role(proj.film, "video")
    for sh in proj.list("shot"):
        if shot_ids and sh["id"] not in shot_ids:
            continue
        refs = prompts.reference_images(proj, sh)
        if not sh.get("keyframe") or force:
            pr = prompts.keyframe_prompt(proj, sh)
            takes = _gen_images(proj, reg, sh["id"], pr, refs, candidates, "keyframe", proj.film["aspect"], force)
            best, why = judge(proj, reg, [proj.path(t["object"]) for t in takes], pr, refs)
            sh["keyframe"] = takes[best]["object"]
            out[sh["id"]] = {"keyframe": sh["keyframe"], "why": why, "candidates": [t["id"] for t in takes]}
        want_end = end_frames or sh.get("mode") == "first_last"
        if want_end and vid and "first_last" in vid.caps.modes and (not sh.get("endframe") or force):
            pr = prompts.keyframe_prompt(proj, sh, end=True)
            end_refs = [proj.path(sh["keyframe"])] + refs      # end frame is generated FROM the start frame
            takes = _gen_images(proj, reg, sh["id"], pr, end_refs, candidates, "endframe", proj.film["aspect"], force)
            best, why = judge(proj, reg, [proj.path(t["object"]) for t in takes], pr, end_refs)
            sh["endframe"] = takes[best]["object"]
            out.setdefault(sh["id"], {})["endframe"] = sh["endframe"]
        if sh.get("status") in ("planned", "linted"):
            sh["status"] = "keyframed"
        proj.put("shot", sh)
    return out


def set_frame(proj: Project, shot_id: str, take_id: str, end: bool = False) -> None:
    sh = proj.get("shot", shot_id)
    sh["endframe" if end else "keyframe"] = proj.get("take", take_id)["object"]
    proj.put("shot", sh)


# ---------------- video ----------------

def render(proj: Project, reg: Registry, shot_ids: list[str] | None = None, takes: int = 1, final: bool = False,
           force: bool = False, seed: int | None = None) -> dict:
    film = proj.film
    vid = reg.for_role(film, "video")
    if vid is None:
        raise AuteurError("no video provider set (film.yaml providers.video)")
    res = film["final_resolution"] if final else film["draft_resolution"]
    out = {}
    for sh in proj.list("shot"):
        if shot_ids and sh["id"] not in shot_ids:
            continue
        cs = prompts.compile_shot(proj, sh, vid.caps)
        mode = cs["mode"]
        first = proj.path(sh["keyframe"]) if mode in ("first_frame", "first_last") and sh.get("keyframe") else None
        if mode in ("first_frame", "first_last") and not first:
            raise AuteurError(f"{sh['id']}: mode {mode} needs a keyframe; run `auteur keyframes {sh['id']}`")
        last = proj.path(sh["endframe"]) if mode == "first_last" and sh.get("endframe") else None
        refs = [Path(r) for r in cs["refs"]] if mode == "reference" else []
        made = []
        for k in range(max(1, takes)):
            s = seed if seed is not None else (None if k == 0 else random.randint(1, 2**31 - 1))
            req = VideoRequest(prompt=cs["video"], duration=cs["duration"], aspect=film["aspect"], resolution=res,
                               mode=mode, first_frame=first, last_frame=last, refs=refs, seed=s,
                               negative=cs["negative"])
            rh = stable_hash({"p": vid.profile, "m": vid.model, "prompt": req.prompt, "mode": mode, "dur": req.duration,
                              "aspect": req.aspect, "res": res, "seed": s,
                              "first": sha256_file(first) if first else None, "last": sha256_file(last) if last else None,
                              "refs": [sha256_file(r) for r in refs]})
            hit = None if force else proj.find_take(rh)
            if hit:
                made.append(hit)
                continue
            expected = cost.ensure_budget(proj, vid, "video", req.duration)
            media = vid.video(req)
            take = _store_take(proj, sh["id"], "video", media, vid, mode, req.prompt, rh, expected, seed=s, role="video")
            take["qc"] = qc.check_take(proj, take, sh)
            proj.put("take", take)
            made.append(take)
        best = qc.best_take(made)
        if best and (not sh.get("selected_take") or force):
            sh["selected_take"] = best["id"]
        sh["status"] = "rendered"
        proj.put("shot", sh)
        out[sh["id"]] = {"takes": [t["id"] for t in made], "selected": sh.get("selected_take"),
                         "qc": {t["id"]: t.get("qc", {}).get("verdict") for t in made}}
    return out


def flip_frame(proj: Project, shot_id: str, end: bool = False) -> str:
    """Mirror a shot's keyframe (or end frame) left-right. Image models have a strong bias (archers aim
    frame right); mirroring fixes screen direction without paying for new candidates. Do not use on
    frames with readable text or a lopsided costume detail that must stay on one side."""
    import io
    from PIL import ImageOps
    sh = proj.get("shot", shot_id)
    key = "endframe" if end else "keyframe"
    if not sh.get(key):
        raise ValueError(f"{shot_id} has no {key}")
    im = ImageOps.mirror(Image.open(proj.path(sh[key])).convert("RGB"))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    sh[key] = proj.store_bytes(buf.getvalue(), "png")
    sh["notes"] = ((sh.get("notes") or "") + f" [{key} mirrored]").strip()
    proj.put("shot", sh)
    proj.log("flip", shot=shot_id, frame=key)
    return sh[key]
