"""Cost estimates and the budget guard (the 'wallet gate').

Every paid call goes through ensure_budget(): it refuses when the film's budget_usd would be
exceeded, or when the stage's approval is missing. Approval does not widen: approving keyframes
does not approve video.
"""
from __future__ import annotations

from .project import Project
from .providers import Registry
from .util import AuteurError

GATES = {"image": "keyframes", "video": "video", "tts": "voice", "lipsync": "voice"}


def _speech_chars(shot: dict) -> int:
    return sum(len(d.get("line") or "") for d in shot.get("dialogue") or []) + len(shot.get("narration") or "")


def estimate(proj: Project, reg: Registry, candidates: int = 3, takes: int = 1) -> dict:
    film = proj.film
    rows, totals = [], {"image": 0.0, "video": 0.0, "tts": 0.0}
    unknown = set()
    vid = reg.for_role(film, "video")
    img = reg.for_role(film, "image")
    tts = reg.for_role(film, "tts")
    for sh in proj.list("shot"):
        dur = vid.caps.nearest_duration(float(sh.get("duration") or 5)) if vid else float(sh.get("duration") or 5)
        need_end = (sh.get("mode") == "first_last")
        n_img = 0 if sh.get("keyframe") else candidates * (2 if need_end else 1)
        c_img = n_img * (img.caps.price_per_image if img else 0)
        c_vid = (dur * vid.caps.price_per_second * takes) if (vid and not sh.get("selected_take")) else 0.0
        c_tts = (_speech_chars(sh) / 1000 * tts.caps.price_per_1k_chars) if tts else 0.0
        for role, p, c in (("image", img, n_img), ("video", vid, 1), ("tts", tts, _speech_chars(sh))):
            if p and c and not getattr(p.caps, {"image": "price_per_image", "video": "price_per_second",
                                                 "tts": "price_per_1k_chars"}[role]) and p.type_name != "mock":
                unknown.add(f"{role}:{p.profile}")
        totals["image"] += c_img
        totals["video"] += c_vid
        totals["tts"] += c_tts
        rows.append({"shot": sh["id"], "seconds": dur, "images": n_img, "image_usd": round(c_img, 3),
                     "video_usd": round(c_vid, 3), "tts_usd": round(c_tts, 4)})
    total = round(sum(totals.values()), 2)
    return {"rows": rows, "totals": {k: round(v, 2) for k, v in totals.items()}, "total_usd": total,
            "spent_usd": proj.spent_usd(), "budget_usd": film["budget_usd"],
            "remaining_usd": round(film["budget_usd"] - proj.spent_usd(), 2),
            "unknown_prices": sorted(unknown),
            "note": "Unknown prices count as $0: set capabilities.price_* in the provider profile."
                    if unknown else ""}


def unit_cost(provider, role: str, units: float) -> float:
    c = provider.caps
    return {"image": c.price_per_image * units, "video": c.price_per_second * units,
            "tts": c.price_per_1k_chars * units / 1000}.get(role, 0.0)


def ensure_budget(proj: Project, provider, role: str, units: float, force: bool = False) -> float:
    """Raise unless this call is approved and fits the budget. Returns the expected cost."""
    cost = unit_cost(provider, role, units)
    if provider.type_name == "mock":
        return 0.0
    gate = GATES.get(role)
    if gate and not force and not proj.is_approved(gate):
        raise AuteurError(f"stage '{gate}' is not approved. Review `auteur estimate`, then `auteur approve {gate}`.")
    film = proj.film
    spent = proj.spent_usd()
    limit = (proj.approvals().get(gate) or {}).get("limit_usd") if gate else None
    if spent + cost > film["budget_usd"]:
        raise AuteurError(f"budget: ${spent:.2f} spent + ${cost:.2f} > budget ${film['budget_usd']:.2f}. "
                          "Raise budget_usd in film.yaml if you mean it.")
    if limit is not None:
        stage_spent = sum(float(r.get("cost_usd") or 0) for r in proj.ledger()
                          if r.get("event") == "generate" and GATES.get(r.get("role")) == gate)
        if stage_spent + cost > float(limit):
            raise AuteurError(f"stage '{gate}' limit ${limit} reached (spent ${stage_spent:.2f}); re-approve with a new limit.")
    return cost
