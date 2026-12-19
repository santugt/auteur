"""Writers' room: idea -> treatment -> bible -> scenes -> shots, with any LLM.

Each stage writes plain files that a person (or Claude via MCP) can edit before the next stage.
A screenplay you already have can be imported without any LLM (`import_screenplay`).
"""
from __future__ import annotations

import json
import re

from .project import Project
from .providers import Registry
from .util import AuteurError, extract_json

STYLE_RULES = """Rules for writing an AI-producible film (learned from real productions):
- Episodic beats are safest; continuous action across shots is where continuity breaks.
- Every twist: problem -> how the lead solves it -> how others react (reactions staggered, never in unison).
- Hook in the first 3 seconds with motion or contrast, never a static object.
- Keep the speaking cast small and the costumes stable; give each character one distinctive, visible marker.
- Avoid what video models do badly: crowds acting in unison, text on screen, hands manipulating small
  objects, exact counts of many objects, mirrors, fast complex fights in one shot.
- Keep a single bible: every number, age, year, name and date must stay identical everywhere."""


def _llm(reg: Registry, film: dict):
    p = reg.for_role(film, "llm")
    if p is None:
        raise AuteurError("no llm provider set in film.yaml providers.llm")
    return p


def _ask_json(reg, film, task: str, prompt: str, system: str) -> dict:
    out = _llm(reg, film).complete(prompt, system=f"TASK: {task}\n{system}", json_mode=True)
    data = extract_json(out)
    if isinstance(data, list) and task in ("scenes", "shots"):  # some models return the bare list
        data = {task: data}
    if not isinstance(data, dict):
        raise AuteurError(f"{task}: expected a JSON object, got {type(data).__name__}")
    return data


def bible_text(proj: Project) -> str:
    """Compact bible text that is pasted into every downstream prompt (one source of truth)."""
    film = proj.film
    lines = [f"TITLE: {film['title']}", f"LOGLINE: {film['logline']}", f"STYLE LOCK: {film['style_lock']}",
             f"PALETTE: {film['palette']}", "CHARACTERS:"]
    for c in proj.list("character"):
        st = (c.get("stages") or [{}])[0]
        lines.append(f"- {c['id']} = {c['name']} ({', '.join(c.get('aliases') or []) or 'no aliases'}): "
                     f"{c['description']}; look: {st.get('look', '')}; wardrobe: {st.get('wardrobe', '')}; "
                     f"marks: {st.get('marks', '')}")
    lines.append("LOCATIONS:")
    for loc in proj.list("location"):
        lines.append(f"- {loc['id']} = {loc['name']}: {loc['description']}; lighting: {loc['lighting']}")
    lines.append("PROPS:")
    for pr in proj.list("prop"):
        lines.append(f"- {pr['id']} = {pr['name']}: {pr['description']}")
    facts = [f for s in proj.list("scene") for f in s.get("facts", [])]
    if facts:
        lines.append("ESTABLISHED FACTS (never contradict):")
        seen = set()
        for f in facts:
            k = (f.get("subject"), f.get("key"))
            if k in seen:
                continue
            seen.add(k)
            lines.append(f"- {f.get('subject')}: {f.get('key')} = {f.get('value')}")
    return "\n".join(lines)


def write_treatment(proj: Project, reg: Registry, idea: str) -> str:
    film = proj.film
    proj.write_text("script/source.md", idea)
    prompt = (f"IDEA: {idea}\nTITLE: {film['title']}\nGENRE: {film['genre']}\n"
              f"TARGET LENGTH: {film['target_minutes']} minutes\nLANGUAGE: {film['language']}\n\n"
              "Write a treatment in Markdown: premise, characters, then acts as numbered beats. "
              "Be specific and visual.")
    text = _llm(reg, film).complete(prompt, system="TASK: treatment\nYou are a film writer.\n" + STYLE_RULES)
    proj.write_text("script/treatment.md", text)
    proj.log("write", stage="treatment", chars=len(text))
    return text


def _resolve(name: str | None, table: dict[str, dict]) -> str | None:
    if not name:
        return None
    if name in table:
        return name
    n = name.strip().lower()
    for id_, e in table.items():
        names = [e.get("name", "")] + list(e.get("aliases") or [])
        if any(n == x.lower() for x in names if x) or n == id_.split("_", 1)[-1]:
            return id_
    return None


def build_bible(proj: Project, reg: Registry) -> dict:
    film = proj.film
    treatment = proj.read_text("script/treatment.md") or proj.read_text("script/source.md")
    if not treatment:
        raise AuteurError("write a treatment first (auteur write treatment) or put text in script/source.md")
    schema = ('{"characters":[{"name":"","aliases":[],"role":"","description":"",'
              '"stages":[{"id":"default","age":"","look":"","wardrobe":"","marks":""}],'
              '"voice":{"bible":"age, sex, timbre, pitch, rate, accent, delivery"}}],'
              '"locations":[{"name":"","description":"","lighting":"","time_of_day":""}],'
              '"props":[{"name":"","description":""}]}')
    data = _ask_json(reg, film, "bible",
                     f"TREATMENT:\n{treatment}\n\nExtract the production bible as JSON: {schema}\n"
                     "Look descriptions must be concrete and visual (face, hair, build, colours). "
                     "Give each character ONE distinctive visible marker. Voice bible: one line, fixed.",
                     "You are a production designer and casting director.")
    created = {"character": [], "location": [], "prop": []}
    existing = {"character": proj.characters(), "location": proj.locations(), "prop": proj.props()}
    for kind, key in (("character", "characters"), ("location", "locations"), ("prop", "props")):
        for item in data.get(key, []) or []:
            if not item.get("name") or _resolve(item["name"], existing[kind]):
                continue  # merge, never duplicate
            saved = proj.put(kind, item)
            existing[kind][saved["id"]] = saved
            created[kind].append(saved["id"])
    proj.log("write", stage="bible", created=created)
    return created


def write_scenes(proj: Project, reg: Registry) -> list[str]:
    film = proj.film
    treatment = proj.read_text("script/treatment.md") or proj.read_text("script/source.md")
    schema = ('{"scenes":[{"title":"","location":"<location name>","time_of_day":"","characters":["<names>"],'
              '"summary":"","text":"screenplay text with sluglines and NAME: dialogue"}]}')
    data = _ask_json(reg, film, "scenes",
                     f"{bible_text(proj)}\n\nTREATMENT:\n{treatment}\n\nWrite the screenplay as scenes. JSON: {schema}\n"
                     "Dialogue lines formatted as `NAME: line`. Use only the characters and locations above.",
                     "You are a screenwriter.\n" + STYLE_RULES)
    return _save_scenes(proj, data.get("scenes", []))


def _save_scenes(proj: Project, scenes: list[dict]) -> list[str]:
    chars, locs = proj.characters(), proj.locations()
    start = len(proj.list("scene"))
    ids = []
    for i, s in enumerate(scenes):
        sc = {"title": s.get("title") or f"Scene {start + i + 1}", "order": start + i + 1,
              "location": _resolve(s.get("location"), locs), "time_of_day": s.get("time_of_day", ""),
              "characters": [c for c in (_resolve(n, chars) for n in s.get("characters", [])) if c],
              "summary": s.get("summary", ""), "text": s.get("text", "")}
        sc["id"] = proj.new_id("scene", f"{start + i + 1:03d}_{sc['title']}")
        proj.put("scene", sc)
        ids.append(sc["id"])
    proj.log("write", stage="scenes", count=len(ids))
    return ids


def import_screenplay(proj: Project, text: str) -> list[str]:
    """Deterministic import: sluglines (INT./EXT.) split scenes, `NAME:` or a centred CAPS name marks dialogue."""
    blocks = re.split(r"(?m)^(?=(?:INT\.|EXT\.|INT/EXT\.|I/E\.)\s)", text.strip())
    chars = proj.characters()
    scenes = []
    for b in blocks:
        b = b.strip()
        if not b:
            continue
        slug = b.splitlines()[0]
        names = set(re.findall(r"(?m)^\s*([A-Z][A-Z .'-]{1,30}):", b)) | set(re.findall(r"(?m)^\s{10,}([A-Z][A-Z .'-]{1,30})\s*$", b))
        loc = re.sub(r"^(INT\.|EXT\.|INT/EXT\.|I/E\.)\s*", "", slug).split(" - ")[0].strip().title()
        for n in names:
            if not _resolve(n.title(), chars):
                saved = proj.put("character", {"name": n.title()})
                chars[saved["id"]] = saved
        if loc and not _resolve(loc, proj.locations()):
            proj.put("location", {"name": loc})
        tod = slug.split(" - ")[-1].strip().lower() if " - " in slug else ""
        scenes.append({"title": slug.title(), "location": loc, "time_of_day": tod,
                       "characters": [n.title() for n in names], "summary": "", "text": b})
    return _save_scenes(proj, scenes)


def plan_shots(proj: Project, reg: Registry, scene_id: str, replace: bool = False) -> list[str]:
    film = proj.film
    scene = proj.get("scene", scene_id)
    existing = [s for s in proj.list("shot") if s["scene"] == scene_id]
    if existing and not replace:
        return [s["id"] for s in existing]
    for s in existing:
        proj.delete("shot", s["id"])
    schema = ('{"shots":[{"framing":"wide|full|medium|medium_close|close|extreme_close|ots|pov|insert",'
              '"angle":"eye_level|low|high|overhead","movement":"static|slow_push_in|pull_out|pan_left|pan_right|'
              'tilt_up|dolly|orbit|handheld","duration":5,"characters":["<char ids>"],"location":"<loc id>",'
              '"props":["<prop ids>"],"camera_parent":<index of an earlier wider shot of the same space or null>,'
              '"screen_direction":"","composition":"","action":"one or two main actions",'
              '"beats":[{"t":"0-2","do":""}],"dialogue":[{"speaker":"<char id>","line":"","on_screen":true}],'
              '"narration":null,"sound":"only sounds whose cause is visible"}]}')
    prompt = (f"{bible_text(proj)}\n\nSCENE_ID: {scene_id}\nLOCATION_ID: {scene.get('location') or ''}\n"
              f"CHARACTER_IDS: {', '.join(scene.get('characters') or [])}\n\nSCENE TEXT:\n{scene['text']}\n\n"
              f"Break this scene into shots for an AI video model. JSON: {schema}\n"
              "Rules: 3-8 s per shot; change the angle every shot; something always moves; a camera move needs a "
              "reason; one line of dialogue per shot at most; the first shot of a space is a wide establishing "
              "shot (camera_parent null) and closer shots point camera_parent at it; write beats second by second; "
              "say screen directions in frame terms (frame left/right).")
    data = _ask_json(reg, film, "shots", prompt, "You are a director and cinematographer.\n" + STYLE_RULES)
    chars, locs, props = proj.characters(), proj.locations(), proj.props()
    ids: list[str] = []
    for i, sh in enumerate(data.get("shots", [])):
        parent = sh.get("camera_parent")
        shot = {**{k: v for k, v in sh.items() if k != "camera_parent"},
                "scene": scene_id, "order": i + 1,
                "characters": [c for c in (_resolve(x, chars) for x in sh.get("characters", [])) if c],
                "location": _resolve(sh.get("location"), locs) or scene.get("location"),
                "props": [p for p in (_resolve(x, props) for x in sh.get("props", [])) if p],
                "camera_parent": ids[parent] if isinstance(parent, int) and 0 <= parent < len(ids) else None}
        for d in shot.get("dialogue") or []:
            d["speaker"] = _resolve(d.get("speaker"), chars) or d.get("speaker")
        shot["id"] = proj.new_id("shot", f"{scene_id.removeprefix('scene_')}_{i + 1:02d}")
        proj.put("shot", shot)
        ids.append(shot["id"])
    proj.log("write", stage="shots", scene=scene_id, count=len(ids))
    return ids


def import_videomd_shots(proj: Project, shots: list[dict], scene_id: str | None = None) -> list[str]:
    """Create shots from an external breakdown (rea-video VIDEO.md / auteur analyze JSON)."""
    if scene_id is None:
        scene_id = proj.put("scene", {"title": "Imported", "order": len(proj.list("scene")) + 1})["id"]
    ids = []
    for i, s in enumerate(shots):
        shot = {"scene": scene_id, "order": i + 1, "duration": float(s.get("duration", 5)),
                "framing": s.get("framing", "medium"), "movement": s.get("movement", "static"),
                "action": s.get("description") or s.get("action", ""), "notes": json.dumps(s.get("source", {}))}
        shot["id"] = proj.new_id("shot", f"imp_{i + 1:03d}")
        proj.put("shot", shot)
        ids.append(shot["id"])
    return ids
