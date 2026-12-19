"""MCP server: lets Claude (Claude Code, Claude Desktop, any MCP client) direct an Auteur project.

Self-contained stdio JSON-RPC (newline-delimited), so it works with any MCP client and does not
depend on a particular version of the `mcp` SDK.

    claude mcp add auteur -- auteur mcp --project /path/to/film

Gates: the tools never approve spend on their own. `approve` is only exposed when the person who
starts the server sets AUTEUR_MCP_ALLOW_APPROVE=1; otherwise the agent must ask the human to run
`auteur approve <gate>` themselves. Paid stages stop at an unapproved gate exactly as in the CLI.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import traceback
from pathlib import Path

from . import __version__

PROTOCOL = "2025-06-18"


def _s(desc, **props):
    req = [k for k, v in props.items() if not v.pop("optional", False)]
    return {"description": desc, "inputSchema": {"type": "object", "properties": props, "required": req}}


STR = lambda d, opt=False: {"type": "string", "description": d, "optional": opt}  # noqa: E731
INT = lambda d, opt=True: {"type": "integer", "description": d, "optional": opt}  # noqa: E731
BOOL = lambda d: {"type": "boolean", "description": d, "optional": True}  # noqa: E731
LIST = lambda d: {"type": "array", "items": {"type": "string"}, "description": d, "optional": True}  # noqa: E731

TOOLS = {
    "status": _s("Where every shot stands, spend vs budget, approved gates and the next actions."),
    "bible": _s("The story bible as text: style lock, characters (stages, voice), locations, props."),
    "get": _s("Read one entity as YAML-like JSON.", kind=STR("film|character|location|prop|scene|shot|take"),
              id=STR("entity id (omit for film)", True)),
    "put": _s("Create or update an entity (merged over the current one). Use it to edit shots, characters, "
              "the style lock (kind=film) etc.", kind=STR("film|character|location|prop|scene|shot"),
              data={"type": "object", "description": "fields to set; include id to update"}),
    "write": _s("Writing stages: treatment (needs idea), bible, scenes, staging (beats + blocking map, optional scene id), shots (optional scene id), import "
                "(screenplay file path).", stage=STR("treatment|bible|scenes|staging|shots|import"),
                arg=STR("idea / scene id / file path", True), replace=BOOL("replace existing shots")),
    "check": _s("Continuity check: number-fact conflicts, name drift, cast, references.",
                llm=BOOL("also run the LLM fact ledger"), text_file=STR("extra text file to check", True)),
    "lint": _s("Lint every shot (L01-L29, including cut rules: axis jumps, side swaps, travel) plus story rules S01-S08."),
    "story": _s("Story and cutting logic (free): every beat shown, cause before effect, released things land, "
                "opponents seen together before singles, short action, no spectators."),
    "sense": _s("An LLM reads beats + shots with computed staging as a first-time viewer; returns score and issues."),
    "review": _s("A vision model reviews the storyboard (keyframes) or, with cut=true, the rendered takes.",
                 cut=BOOL("review rendered takes instead of keyframes")),
    "stage": _s("Staging of one shot: camera position, who is frame left/right, distances, background, sun.",
                shot=STR("shot id")),
    "flip": _s("Mirror a shot's keyframe (or end frame) left-right to fix screen direction, free.",
               shot=STR("shot id"), end=BOOL("mirror the end frame")),
    "prompt": _s("Compile the exact keyframe and video prompts, mode and reference images for a shot.",
                 shot=STR("shot id")),
    "estimate": _s("Cost estimate per shot and total, spent so far and remaining budget."),
    "sheets": _s("Generate character sheets / location plates (gate: keyframes).", kind=STR("all|characters|locations|props", True),
                 ids=LIST("only these ids"), candidates=INT("candidates per sheet")),
    "pick": _s("Choose a take as a reference (char_/loc_/prop_) or as a shot keyframe (shot_).",
               target=STR("entity or shot id"), take=STR("take id"), end=BOOL("set as end frame"),
               stage=STR("character stage", True)),
    "keyframes": _s("Generate keyframes for shots, N candidates + VLM judge (gate: keyframes).",
                    shots=LIST("shot ids"), candidates=INT("candidates"), end=BOOL("also end frames")),
    "risk": _s("Transition risk between each shot's keyframe and end frame.", shots=LIST("shot ids")),
    "render": _s("Render video takes (gate: video). Draft resolution unless final.", shots=LIST("shot ids"),
                 takes=INT("takes per shot"), final=BOOL("final resolution"), force=BOOL("ignore cache")),
    "qc": _s("Quality-check takes: duration, internal cuts, drift from keyframe, motion.", shots=LIST("shot ids"),
             recheck=BOOL("recheck all")),
    "select": _s("Select the take used in the cut for a shot.", shot=STR("shot id"), take=STR("take id")),
    "voice": _s("Generate dialogue/narration with each character's locked voice (gate: voice).",
                shots=LIST("shot ids"), lipsync=BOOL("also lip-sync close-ups")),
    "assemble": _s("Assemble the cut: conform, mix dialogue + music with ducking, loudnorm, SRT, EDL.",
                   final=BOOL("final resolution"), burn_subs=BOOL("burn subtitles"),
                   music=STR("music file path", True), name=STR("output name", True)),
    "analyze": _s("Analyse a reference video: cuts, keyframes, contact sheet, optional VLM shot descriptions.",
                  video=STR("video file path"), describe=BOOL("describe shots with the VLM"),
                  make_shots=BOOL("create shots from it")),
    "run": _s("Advance the pipeline stage by stage; stops at every unapproved gate.",
              idea=STR("idea (needed if no treatment yet)", True),
              until=STR("treatment|bible|scenes|check|shots|lint|sheets|keyframes|render|voice|assemble", True),
              candidates=INT("keyframe candidates")),
    "providers": _s("List provider profiles and which role uses each."),
    "use": _s("Assign a provider profile to a role.", role=STR("llm|vlm|image|video|tts|lipsync"),
              profile=STR("profile name")),
}
if os.environ.get("AUTEUR_MCP_ALLOW_APPROVE") == "1":
    TOOLS["approve"] = _s("Approve a spending gate (only when the human said so).",
                          gate=STR("plan|keyframes|video|voice"), limit=INT("USD limit for this gate"),
                          note=STR("why", True))


class Session:
    def __init__(self, project: str | None):
        self.project_arg = project

    def ctx(self):
        from .cli import find_project
        from .providers import Registry
        proj = find_project(self.project_arg)
        return proj, Registry(proj.root)

    def call(self, name: str, a: dict):
        from . import analyze, assemble, audio, continuity, cost, generate, lint, pipeline, prompts, writer
        from .qc import qc_all
        from .vision import transition_risk
        proj, reg = self.ctx()
        film = proj.film
        if name == "status":
            return pipeline.status(proj)
        if name == "bible":
            return writer.bible_text(proj)
        if name == "get":
            return film if a["kind"] == "film" else proj.get(a["kind"], a["id"])
        if name == "put":
            data = dict(a["data"])
            if a["kind"] == "film":
                film.update(data)
                proj.save_film(film)
                return film
            if data.get("id"):
                cur = proj.get(a["kind"], data["id"])
                cur.update(data)
                data = cur
            return proj.put(a["kind"], data)
        if name == "write":
            st, arg = a["stage"], a.get("arg")
            if st == "treatment":
                return writer.write_treatment(proj, reg, arg or "")
            if st == "bible":
                return writer.build_bible(proj, reg)
            if st == "scenes":
                return writer.write_scenes(proj, reg)
            if st == "import":
                return writer.import_screenplay(proj, Path(arg).read_text(encoding="utf-8"))
            ids = [arg] if arg else [s["id"] for s in proj.list("scene")]
            if st == "staging":
                return {sid: writer.plan_staging(proj, reg, sid) for sid in ids}
            return {sid: writer.plan_shots(proj, reg, sid, replace=a.get("replace", False)) for sid in ids}
        if name == "check":
            extra = Path(a["text_file"]).read_text(encoding="utf-8") if a.get("text_file") else None
            return continuity.check(proj, reg, use_llm=a.get("llm", False), extra_text=extra)
        if name == "lint":
            return lint.lint_all(proj, reg.for_role(film, "video").caps)
        if name == "story":
            from . import story
            return story.check_story(proj)
        if name in ("sense", "review"):
            from . import story
            return story.sense_check(proj, reg) if name == "sense" else story.review(proj, reg, a.get("cut", False))
        if name == "stage":
            from . import staging
            return staging.describe(proj, proj.get("shot", a["shot"])) or "no staging for this scene"
        if name == "flip":
            return generate.flip_frame(proj, a["shot"], bool(a.get("end")))
        if name == "prompt":
            return prompts.compile_shot(proj, proj.get("shot", a["shot"]), reg.for_role(film, "video").caps)
        if name == "estimate":
            return cost.estimate(proj, reg)
        if name == "sheets":
            return generate.make_sheets(proj, reg, a.get("kind", "all"), a.get("ids"), a.get("candidates", 2))
        if name == "pick":
            t = a["target"]
            if t.startswith("shot_"):
                generate.set_frame(proj, t, a["take"], a.get("end", False))
            else:
                kind = "character" if t.startswith("char_") else "location" if t.startswith("loc_") else "prop"
                generate.pick_ref(proj, kind, t, a["take"], a.get("stage"))
            return "ok"
        if name == "keyframes":
            return generate.make_keyframes(proj, reg, a.get("shots"), a.get("candidates", 3), a.get("end", False))
        if name == "risk":
            return {sh["id"]: transition_risk(proj.path(sh["keyframe"]), proj.path(sh["endframe"]))
                    for sh in proj.list("shot") if sh.get("keyframe") and sh.get("endframe")
                    and (not a.get("shots") or sh["id"] in a["shots"])}
        if name == "render":
            return generate.render(proj, reg, a.get("shots"), a.get("takes", 1), a.get("final", False),
                                   a.get("force", False))
        if name == "qc":
            return qc_all(proj, a.get("shots"), a.get("recheck", False))
        if name == "select":
            sh = proj.get("shot", a["shot"])
            if proj.get("take", a["take"])["shot"] != a["shot"]:
                raise ValueError("that take belongs to another shot")
            sh["selected_take"] = a["take"]
            proj.put("shot", sh)
            return "ok"
        if name == "voice":
            res = audio.voice_lines(proj, reg, a.get("shots"))
            return {"voice": res, "lipsync": audio.lipsync(proj, reg, a.get("shots"))} if a.get("lipsync") else res
        if name == "assemble":
            return assemble.assemble(proj, a.get("name") or "cut", a.get("final", False), a.get("burn_subs", False),
                                     a.get("music"))
        if name == "analyze":
            rep = analyze.analyze_video(proj, a["video"], a.get("describe", True), reg,
                                        make_shots=a.get("make_shots", False))
            return {k: v for k, v in rep.items() if k != "shots"} | {"shots": len(rep["shots"])}
        if name == "run":
            lines = []
            res = pipeline.run(proj, reg, a.get("idea"), a.get("until", "assemble"), a.get("candidates", 2),
                               auto_approve=False, log=lines.append)
            return {"result": res, "log": lines}
        if name == "providers":
            return {n: {"type": c.get("type"), "model": c.get("model"),
                        "roles": [r for r, v in film["providers"].items() if v == n]}
                    for n, c in sorted(reg.profiles.items())}
        if name == "use":
            reg.get(a["profile"])
            film["providers"][a["role"]] = a["profile"]
            proj.save_film(film)
            return f"{a['role']} -> {a['profile']}"
        if name == "approve" and "approve" in TOOLS:
            proj.approve(a["gate"], a.get("note", "approved via MCP"), a.get("limit"))
            return f"approved {a['gate']}"
        raise ValueError(f"unknown tool {name}")


def _tool_list():
    return [{"name": n, "description": t["description"], "inputSchema": t["inputSchema"]} for n, t in TOOLS.items()]


def handle(sess: Session, msg: dict) -> dict | None:
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:  # notification
        return None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": params.get("protocolVersion", PROTOCOL),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "auteur", "version": __version__},
            "instructions": "Auteur directs an AI film project. Start with `status`. Paid stages (sheets, keyframes, "
                            "render, voice) stop at gates the human approves with `auteur approve <gate>`; never "
                            "work around a gate. Fix continuity and lint errors before spending."}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": _tool_list()}}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):  # keep stdout clean for JSON-RPC
                res = sess.call(name, args)
            text = res if isinstance(res, str) else json.dumps(res, indent=1, default=str, ensure_ascii=False)
            if buf.getvalue().strip():
                text = buf.getvalue().strip() + "\n" + text
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}}
        except Exception as e:  # tool errors go back to the model, not as protocol errors
            print(traceback.format_exc(), file=sys.stderr)
            return {"jsonrpc": "2.0", "id": mid,
                    "result": {"isError": True, "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}]}}
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}


def main(project: str | None = None) -> int:
    sess = Session(project)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            out = handle(sess, msg)
        if out is not None:
            sys.stdout.write(json.dumps(out, default=str) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else None))
