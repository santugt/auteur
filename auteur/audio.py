"""Voices: one LOCKED voice per character, for the whole film.

- character.voice.ids[<tts profile>] pins the voice id (ElevenLabs/OpenAI/MiniMax ...)
- character.voice.bible is sent where the TTS supports instructions and is used in native-audio prompts
- dialogue that the video model already speaks (native audio) is skipped here
- narration always goes to TTS (never to a model with a face on screen)
- optional lip-sync pass on on-screen lines (film.providers.lipsync)
"""
from __future__ import annotations

from . import cost
from .generate import _store_take
from .project import Project
from .providers import Registry
from .util import AuteurError, stable_hash


def _native_handles(proj: Project, reg: Registry, shot: dict, d: dict) -> bool:
    film = proj.film
    vid = reg.for_role(film, "video")
    return bool(film.get("audio", {}).get("use_native_audio") and vid and vid.caps.native_audio
                and d.get("on_screen", True) and shot.get("selected_take"))


def voice_lines(proj: Project, reg: Registry, shot_ids: list[str] | None = None, force: bool = False) -> dict:
    film = proj.film
    tts = reg.for_role(film, "tts")
    if tts is None:
        raise AuteurError("no tts provider set (film.yaml providers.tts)")
    chars = proj.characters()
    out = {}
    for sh in proj.list("shot"):
        if shot_ids and sh["id"] not in shot_ids:
            continue
        lines = [(i, d) for i, d in enumerate(sh.get("dialogue") or []) if d.get("line")]
        if sh.get("narration"):
            lines.append((len(lines), {"speaker": film.get("narrator"), "line": sh["narration"], "on_screen": False,
                                       "narration": True}))
        for idx, d in lines:
            if _native_handles(proj, reg, sh, d) and not d.get("narration"):
                continue
            c = chars.get(d.get("speaker") or "", {})
            v = c.get("voice") or {}
            voice_id = (v.get("ids") or {}).get(tts.profile) or (v.get("ids") or {}).get("default")
            rh = stable_hash({"p": tts.profile, "m": tts.model, "t": d["line"], "v": voice_id, "b": v.get("bible", "")})
            hit = None if force else proj.find_take(rh)
            if not hit:
                expected = cost.ensure_budget(proj, tts, "tts", len(d["line"]))
                media = tts.tts(d["line"], voice_id, v.get("bible", ""))
                hit = _store_take(proj, sh["id"], "audio", media, tts, "tts", d["line"], rh, expected,
                                  role=f"line:{idx}", meta={"speaker": d.get("speaker"), "on_screen": d.get("on_screen", True)})
            out.setdefault(sh["id"], []).append(hit["id"])
    proj.log("voice", shots=len(out))
    return out


def lipsync(proj: Project, reg: Registry, shot_ids: list[str] | None = None) -> dict:
    film = proj.film
    lip = reg.for_role(film, "lipsync")
    if lip is None:
        raise AuteurError("no lipsync provider set (film.providers.lipsync)")
    out = {}
    for sh in proj.list("shot"):
        if shot_ids and sh["id"] not in shot_ids or not sh.get("selected_take"):
            continue
        lines = [t for t in proj.takes_for(sh["id"], "audio") if (t.get("meta") or {}).get("on_screen")]
        if not lines:
            continue
        vt = proj.get("take", sh["selected_take"])
        rh = stable_hash({"lip": lip.profile, "v": vt["request_hash"], "a": [t["request_hash"] for t in lines]})
        hit = proj.find_take(rh)
        if not hit:
            cost.ensure_budget(proj, lip, "lipsync", 1)
            media = lip.lipsync(proj.path(vt["object"]), proj.path(lines[0]["object"]))
            hit = _store_take(proj, sh["id"], "video", media, lip, "lipsync", "lipsync", rh, 0.0, role="lipsync",
                              meta={"source_take": vt["id"], "lipsynced": True})
            hit["qc"] = vt.get("qc", {})
            proj.put("take", hit)
        sh["selected_take"] = hit["id"]
        proj.put("shot", sh)
        out[sh["id"]] = hit["id"]
    return out
