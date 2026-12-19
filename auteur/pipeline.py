"""The director's board: where every shot stands, what to do next, and `run` that advances
stage by stage and STOPS at every gate (approval does not widen).

Stage order (cheapest first): write -> check -> shots -> lint -> estimate/approve -> sheets
-> keyframes -> render -> qc -> voice -> assemble
"""
from __future__ import annotations

from . import assemble, audio, continuity, cost, generate, lint, story, writer
from .project import Project
from .providers import Registry
from .util import AuteurError


def status(proj: Project) -> dict:
    shots = proj.list("shot")
    takes = proj.list("take")
    by_shot = {}
    for t in takes:
        by_shot.setdefault(t["shot"], []).append(t)
    rows = []
    for s in shots:
        ts = by_shot.get(s["id"], [])
        sel = next((t for t in ts if t["id"] == s.get("selected_take")), None)
        rows.append({"shot": s["id"], "scene": s["scene"], "dur": s.get("duration"), "status": s.get("status"),
                     "keyframe": bool(s.get("keyframe")), "endframe": bool(s.get("endframe")),
                     "video_takes": sum(1 for t in ts if t["kind"] == "video"),
                     "audio": sum(1 for t in ts if t["kind"] == "audio"),
                     "qc": (sel or {}).get("qc", {}).get("verdict") if sel else None})
    chars = proj.list("character")
    return {"title": proj.film["title"], "scenes": len(proj.list("scene")), "shots": len(shots),
            "characters": len(chars), "characters_with_sheet": sum(1 for c in chars if c.get("refs")),
            "locations": len(proj.list("location")),
            "seconds": round(sum(float(s.get("duration") or 0) for s in shots), 1),
            "spent_usd": proj.spent_usd(), "budget_usd": proj.film["budget_usd"],
            "approvals": sorted(proj.approvals()), "rows": rows, "next": next_actions(proj)}


def next_actions(proj: Project) -> list[str]:
    film = proj.film
    if not proj.read_text("script/treatment.md") and not proj.list("scene"):
        return ["auteur write treatment \"<your idea>\"   (or: auteur write import screenplay.txt)"]
    if not proj.list("character") and not proj.list("scene"):
        return ["auteur write bible"]
    if not proj.list("scene"):
        return ["auteur write scenes"]
    shots = proj.list("shot")
    if not shots:
        return ["auteur check   (continuity)", "auteur write shots"]
    acts = []
    if not film.get("style_lock"):
        acts.append("set style_lock in film.yaml (one sentence that fixes the look)")
    if not proj.is_approved("plan"):
        acts += ["auteur lint", "auteur estimate", "auteur approve plan"]
        return acts
    if any(not c.get("refs") for c in proj.list("character")) or any(not l.get("refs") for l in proj.list("location")):
        return acts + (["auteur approve keyframes --limit <usd>"] if not proj.is_approved("keyframes") else []) + ["auteur sheets"]
    if any(not s.get("keyframe") for s in shots):
        return acts + (["auteur approve keyframes --limit <usd>"] if not proj.is_approved("keyframes") else []) + ["auteur keyframes"]
    if any(not s.get("selected_take") for s in shots) and not (proj.root / "analysis" / "storyboard_review.json").exists():
        acts.append("auteur review   (vision check of the storyboard before paying for video)")
    if any(not s.get("selected_take") for s in shots):
        return acts + (["auteur approve video --limit <usd>"] if not proj.is_approved("video") else []) + ["auteur render"]
    bad = [s["id"] for s in shots if (proj.get("take", s["selected_take"]).get("qc") or {}).get("verdict") == "fail"]
    if bad:
        acts.append(f"auteur render {' '.join(bad[:5])} --takes 2   (QC failed: fix prompt/keyframe first)")
    native = bool(film.get("audio", {}).get("use_native_audio"))
    has_lines = any(d.get("line") and not (native and d.get("on_screen", True))
                    for s in shots for d in s.get("dialogue") or []) or any(s.get("narration") for s in shots)
    if has_lines and not any(t["kind"] == "audio" for t in proj.list("take")):
        return acts + (["auteur approve voice"] if not proj.is_approved("voice") else []) + ["auteur voice"]
    return acts + ["auteur assemble"]


def run(proj: Project, reg: Registry, idea: str | None = None, until: str = "assemble", candidates: int = 2,
        auto_approve: bool = False, log=print) -> dict:
    """Advance through the stages. Stops at any unapproved gate unless auto_approve (only sensible with mock
    or when the user explicitly asked for an unattended run within budget_usd)."""
    order = ["treatment", "bible", "scenes", "check", "shots", "lint", "sheets", "keyframes", "review", "render", "voice",
             "assemble"]
    if until not in order:
        raise AuteurError(f"until must be one of {order}")
    stop = order.index(until)
    done = []

    def gate(name):
        if proj.is_approved(name):
            return True
        if auto_approve:
            proj.approve(name, note="auto-approved by `run --yes`")
            return True
        est = cost.estimate(proj, reg, candidates=candidates)
        log(f"STOP at gate '{name}': estimated total ${est['total_usd']} (budget ${est['budget_usd']}). "
            f"Review, then `auteur approve {name}` and run again.")
        return False

    for i, stage in enumerate(order[: stop + 1]):
        if stage == "treatment" and not proj.read_text("script/treatment.md") and not proj.list("scene"):
            if not idea and not proj.read_text("script/source.md"):
                raise AuteurError("give an idea: auteur run \"<idea>\"")
            writer.write_treatment(proj, reg, idea or proj.read_text("script/source.md"))
        elif stage == "bible" and not proj.list("character"):
            writer.build_bible(proj, reg)
        elif stage == "scenes" and not proj.list("scene"):
            writer.write_scenes(proj, reg)
        elif stage == "check":
            rep = continuity.check(proj, reg)
            if rep["counts"]["error"]:
                log(f"continuity: {rep['counts']['error']} error(s) - see `auteur check` (continuing)")
        elif stage == "shots":
            for sc in proj.list("scene"):
                if not sc.get("beats"):
                    writer.plan_staging(proj, reg, sc["id"])   # story logic + blocking before shots
                writer.plan_shots(proj, reg, sc["id"])
        elif stage == "lint":
            vid = reg.for_role(proj.film, "video")
            res = lint.lint_all(proj, vid.caps)
            if res["counts"]["error"]:
                log(f"lint: {res['counts']['error']} error(s) - fix with `auteur lint` before spending")
                if not auto_approve:
                    return {"stopped": "lint", "done": done}
            if not gate("plan"):
                return {"stopped": "plan", "done": done}
        elif stage == "sheets":
            if not gate("keyframes"):
                return {"stopped": "keyframes", "done": done}
            generate.make_sheets(proj, reg, candidates=candidates)
        elif stage == "keyframes":
            generate.make_keyframes(proj, reg, candidates=candidates)
        elif stage == "review":
            if reg.for_role(proj.film, "vlm") or reg.for_role(proj.film, "llm"):
                try:
                    rv = story.review(proj, reg)
                except AuteurError as e:
                    log(f"storyboard review skipped: {e}")
                else:
                    log(f"storyboard review: {rv.get('score')}/5 - {rv.get('summary', '')}")
                    sc = rv.get("score")
                    if isinstance(sc, (int, float)) and sc < 3 and not auto_approve:
                        log("STOP: the storyboard does not read yet. Fix the shots in analysis/storyboard_review.json, "
                            "re-make those keyframes, then run again.")
                        return {"stopped": "review", "done": done}
        elif stage == "render":
            if not gate("video"):
                return {"stopped": "video", "done": done}
            generate.render(proj, reg)
        elif stage == "voice":
            native = bool(proj.film.get("audio", {}).get("use_native_audio"))
            has_lines = any(d.get("line") and not (native and d.get("on_screen", True))
                            for s in proj.list("shot") for d in s.get("dialogue") or [])
            if has_lines and reg.for_role(proj.film, "tts"):
                if not gate("voice"):
                    return {"stopped": "voice", "done": done}
                audio.voice_lines(proj, reg)
        elif stage == "assemble":
            out = assemble.assemble(proj)
            log(f"cut: {out['video']} ({out['duration']}s, {out['shots']} shots)")
        done.append(stage)
        log(f"done: {stage}")
    return {"stopped": None, "done": done}
