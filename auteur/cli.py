"""auteur: command line. Every command maps 1:1 to an MCP tool (auteur/mcp_server.py)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, analyze, assemble, audio, continuity, cost, generate, lint, pipeline, prompts, staging, story, writer
from .project import Project
from .providers import Registry
from .util import AuteurError, read_yaml
from .vision import transition_risk


def find_project(start: str | None) -> Project:
    p = Path(start or ".").resolve()
    for d in [p, *p.parents]:
        if (d / "film.yaml").exists():
            return Project(d)
    raise AuteurError("no Auteur project here (film.yaml not found). Create one: auteur init <dir>")


def out(data, as_json=False):
    if as_json or not isinstance(data, (str, list)):
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    elif isinstance(data, list):
        print("\n".join(map(str, data)))
    else:
        print(data)


def _print_issues(items, prefix=""):
    icon = {"error": "✖", "warn": "!", "info": "·"}
    for i in items:
        print(f"{prefix}{icon.get(i['severity'], '-')} [{i.get('rule') or i.get('kind')}] {i['message']}")
        if i.get("fix"):
            print(f"{prefix}    fix: {i['fix']}")
        if i.get("quote"):
            print(f"{prefix}    \"…{i['quote']}…\"")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="auteur", description="Model-agnostic AI film studio")
    ap.add_argument("-C", "--project", help="project directory (default: search upward from cwd)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--version", action="version", version=f"auteur {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="create a project")
    s.add_argument("dir")
    s.add_argument("--title", default="Untitled")
    s.add_argument("--aspect", default="16:9")
    s.add_argument("--providers", default="mock", help="profile used for every role to start with (default mock)")

    s = sub.add_parser("providers", help="list / test provider profiles")
    s.add_argument("action", choices=["list", "test", "show"], nargs="?", default="list")
    s.add_argument("profile", nargs="?")

    s = sub.add_parser("use", help="assign a provider profile to a role")
    s.add_argument("role", choices=["llm", "vlm", "image", "video", "tts", "lipsync"])
    s.add_argument("profile")

    s = sub.add_parser("write", help="writers' room stages")
    s.add_argument("stage", choices=["treatment", "bible", "scenes", "staging", "shots", "import"])
    s.add_argument("arg", nargs="?", help="idea text (treatment), scene id (shots), file (import)")
    s.add_argument("--replace", action="store_true")

    s = sub.add_parser("check", help="continuity check (facts, numbers, names, references)")
    s.add_argument("--llm", action="store_true", help="also extract facts with the LLM")
    s.add_argument("--text", help="extra text file to include (e.g. a transcript)")

    s = sub.add_parser("story", help="story and cutting logic: beats shown, cause before effect, payoffs (free)")
    s.add_argument("--json", action="store_true")
    sub.add_parser("sense", help="LLM watches the shot list as a first-time viewer: confusing or comic moments")
    s = sub.add_parser("review", help="vision model reviews the storyboard (keyframes) or the rendered cut")
    s.add_argument("--cut", action="store_true", help="review rendered takes (first/mid/last frames) instead")
    s = sub.add_parser("stage", help="show a shot's staging: camera, who is frame left/right, distances")
    s.add_argument("shot")

    s = sub.add_parser("prompt", help="show compiled prompts for a shot")
    s.add_argument("shot")

    s = sub.add_parser("lint", help="pre-spend lint of every shot")
    s.add_argument("shots", nargs="*")

    sub.add_parser("estimate", help="cost estimate vs budget")

    s = sub.add_parser("approve", help="open a gate: plan | keyframes | video | voice")
    s.add_argument("gate", choices=["plan", "keyframes", "video", "voice"])
    s.add_argument("--limit", type=float, help="max USD for this stage")
    s.add_argument("--note", default="")
    s = sub.add_parser("revoke", help="close a gate")
    s.add_argument("gate")

    s = sub.add_parser("sheets", help="character sheets + location plates")
    s.add_argument("ids", nargs="*")
    s.add_argument("--kind", choices=["all", "character", "location"], default="all")
    s.add_argument("--candidates", type=int, default=3)
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("flip", help="mirror a shot's keyframe left-right (fix screen direction for free)")
    s.add_argument("shot")
    s.add_argument("--end", action="store_true", help="mirror the end frame instead")

    s = sub.add_parser("pick", help="choose a candidate take as reference / keyframe")
    s.add_argument("target", help="char_x | loc_x | shot_x")
    s.add_argument("take")
    s.add_argument("--end", action="store_true", help="(shots) set as end frame")
    s.add_argument("--stage")

    s = sub.add_parser("keyframes", help="generate keyframes (N candidates + judge)")
    s.add_argument("shots", nargs="*")
    s.add_argument("--candidates", type=int, default=3)
    s.add_argument("--end", action="store_true", help="also end frames (first+last mode)")
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("risk", help="transition risk between first and last frame")
    s.add_argument("shots", nargs="*")

    s = sub.add_parser("render", help="generate video takes")
    s.add_argument("shots", nargs="*")
    s.add_argument("--takes", type=int, default=1)
    s.add_argument("--final", action="store_true", help="final resolution instead of draft")
    s.add_argument("--force", action="store_true")
    s.add_argument("--seed", type=int)

    s = sub.add_parser("qc", help="(re)run QC on takes")
    s.add_argument("shots", nargs="*")
    s.add_argument("--recheck", action="store_true")

    s = sub.add_parser("select", help="select the take used in the cut")
    s.add_argument("shot")
    s.add_argument("take")

    s = sub.add_parser("voice", help="TTS for dialogue/narration with locked voices")
    s.add_argument("shots", nargs="*")
    s.add_argument("--lipsync", action="store_true")
    s.add_argument("--force", action="store_true")

    s = sub.add_parser("assemble", help="build the cut (mp4 + srt + edl)")
    s.add_argument("--name", default="cut")
    s.add_argument("--final", action="store_true")
    s.add_argument("--burn-subs", action="store_true")
    s.add_argument("--music")

    s = sub.add_parser("analyze", help="reverse-engineer a reference video into shots")
    s.add_argument("video")
    s.add_argument("--no-describe", action="store_true")
    s.add_argument("--no-shots", action="store_true")

    s = sub.add_parser("import-videomd", help="import shots from a rea-video VIDEO.md / JSON")
    s.add_argument("file")

    sub.add_parser("status", help="board: where every shot stands + next actions")

    s = sub.add_parser("run", help="advance through all stages, stopping at gates")
    s.add_argument("idea", nargs="?")
    s.add_argument("--until", default="assemble")
    s.add_argument("--candidates", type=int, default=2)
    s.add_argument("--yes", action="store_true", help="auto-approve gates (within budget_usd)")

    s = sub.add_parser("studio", help="local web studio")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--host", default="127.0.0.1")

    sub.add_parser("mcp", help="run the MCP server (stdio) for Claude / any MCP client")

    a = ap.parse_args(argv)
    try:
        return _dispatch(a)
    except AuteurError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


def _dispatch(a):
    if a.cmd == "init":
        roles = {r: a.providers for r in ("llm", "vlm", "image", "video", "tts")}
        p = Project.init(a.dir, a.title, aspect=a.aspect, providers={**roles, "lipsync": None})
        print(f"created {p.root}\nnext: cd {a.dir} && auteur run \"<your idea>\"  (mock providers: free, offline)")
        return 0
    if a.cmd == "mcp":
        from .mcp_server import main as mcp_main
        return mcp_main(a.project)
    if a.cmd == "studio":
        from .studio.server import serve
        return serve(find_project(a.project), a.host, a.port)

    proj = find_project(a.project)
    reg = Registry(proj.root)
    film = proj.film

    if a.cmd == "providers":
        if a.action == "list":
            for name, cfg in sorted(reg.profiles.items()):
                used = [r for r, v in film["providers"].items() if v == name]
                print(f"{name:20s} {cfg.get('type', '?'):11s} {cfg.get('model', ''):45s} {'<- ' + ','.join(used) if used else ''}")
        elif a.action == "show":
            out(reg.get(a.profile).describe())
        else:
            names = [a.profile] if a.profile else sorted({v for v in film["providers"].values() if v})
            for n in names:
                try:
                    print(f"{n}: {reg.get(n).test()}")
                except Exception as e:
                    print(f"{n}: FAILED {e}")
        return 0
    if a.cmd == "use":
        reg.get(a.profile)
        film["providers"][a.role] = a.profile
        proj.save_film(film)
        print(f"{a.role} -> {a.profile}")
        return 0
    if a.cmd == "write":
        if a.stage == "treatment":
            if not a.arg:
                raise AuteurError('give the idea: auteur write treatment "a lighthouse keeper..."')
            out(writer.write_treatment(proj, reg, a.arg))
        elif a.stage == "bible":
            out(writer.build_bible(proj, reg))
        elif a.stage == "scenes":
            out(writer.write_scenes(proj, reg))
        elif a.stage == "import":
            out(writer.import_screenplay(proj, Path(a.arg).read_text(encoding="utf-8")))
        elif a.stage == "staging":
            ids = [a.arg] if a.arg else [s["id"] for s in proj.list("scene")]
            out({sid: writer.plan_staging(proj, reg, sid, replace=a.replace) for sid in ids}, True)
        elif a.stage == "shots":
            ids = [a.arg] if a.arg else [s["id"] for s in proj.list("scene")]
            out({sid: writer.plan_shots(proj, reg, sid, replace=a.replace) for sid in ids})
        return 0
    if a.cmd == "story":
        rep = story.check_story(proj)
        if a.json:
            out(rep, True)
        else:
            _print_issues(rep["issues"])
            print(f"\n{rep['counts']}")
        return 1 if rep["counts"]["error"] else 0
    if a.cmd in ("sense", "review"):
        rep = story.sense_check(proj, reg) if a.cmd == "sense" else story.review(proj, reg, cut=a.cut)
        print(f"score {rep.get('score')}/5: {rep.get('summary', '')}")
        for i in rep.get("issues") or []:
            print(f"  [{i.get('severity', '?')}] {i.get('shot', '')}: {i.get('problem', '')}\n      fix: {i.get('fix', '')}")
        if rep.get("sheet"):
            print(f"sheet: {rep['sheet']}")
        return 0
    if a.cmd == "stage":
        geo = staging.describe(proj, proj.get("shot", a.shot))
        out(geo or "no staging for this shot's scene (add scene.staging; see auteur/staging.py)", True)
        return 0
    if a.cmd == "check":
        extra = Path(a.text).read_text(encoding="utf-8") if a.text else None
        rep = continuity.check(proj, reg, use_llm=a.llm, extra_text=extra)
        if a.json:
            out(rep, True)
        else:
            _print_issues(rep["issues"])
            print(f"\n{rep['counts']}")
        return 1 if rep["counts"]["error"] else 0
    if a.cmd == "prompt":
        vid = reg.for_role(film, "video")
        out(prompts.compile_shot(proj, proj.get("shot", a.shot), vid.caps), True)
        return 0
    if a.cmd == "lint":
        vid = reg.for_role(film, "video")
        res = lint.lint_all(proj, vid.caps)
        if a.json:
            out(res, True)
        else:
            _print_issues(res["film"])
            for sid, items in res["shots"].items():
                if a.shots and sid not in a.shots:
                    continue
                if items:
                    print(sid)
                    _print_issues(items, "  ")
            print(f"\n{res['counts']}")
        return 1 if res["counts"]["error"] else 0
    if a.cmd == "estimate":
        est = cost.estimate(proj, reg)
        if a.json:
            out(est, True)
        else:
            print(f"images ${est['totals']['image']}  video ${est['totals']['video']}  voice ${est['totals']['tts']}")
            print(f"TOTAL ${est['total_usd']}   spent ${est['spent_usd']}   budget ${est['budget_usd']}   "
                  f"remaining ${est['remaining_usd']}")
            if est["note"]:
                print(est["note"], est["unknown_prices"])
        return 0
    if a.cmd == "approve":
        proj.approve(a.gate, a.note, a.limit)
        print(f"approved {a.gate}" + (f" (limit ${a.limit})" if a.limit else ""))
        return 0
    if a.cmd == "revoke":
        proj.revoke(a.gate)
        print(f"revoked {a.gate}")
        return 0
    if a.cmd == "sheets":
        out(generate.make_sheets(proj, reg, a.kind, a.ids or None, a.candidates, a.force), True)
        return 0
    if a.cmd == "flip":
        print(generate.flip_frame(proj, a.shot, a.end))
        return 0
    if a.cmd == "pick":
        if a.target.startswith("shot_"):
            generate.set_frame(proj, a.target, a.take, a.end)
        else:
            kind = "character" if a.target.startswith("char_") else "location" if a.target.startswith("loc_") else "prop"
            generate.pick_ref(proj, kind, a.target, a.take, a.stage)
        print("ok")
        return 0
    if a.cmd == "keyframes":
        out(generate.make_keyframes(proj, reg, a.shots or None, a.candidates, a.end, a.force), True)
        return 0
    if a.cmd == "risk":
        res = {}
        for sh in proj.list("shot"):
            if (a.shots and sh["id"] not in a.shots) or not (sh.get("keyframe") and sh.get("endframe")):
                continue
            res[sh["id"]] = transition_risk(proj.path(sh["keyframe"]), proj.path(sh["endframe"]))
        out(res or "no shot has both a keyframe and an end frame (auteur keyframes --end)", True)
        return 0
    if a.cmd == "render":
        out(generate.render(proj, reg, a.shots or None, a.takes, a.final, a.force, a.seed), True)
        return 0
    if a.cmd == "qc":
        from .qc import qc_all
        out(qc_all(proj, a.shots or None, a.recheck), True)
        return 0
    if a.cmd == "select":
        sh = proj.get("shot", a.shot)
        if proj.get("take", a.take)["shot"] != a.shot:
            raise AuteurError("that take belongs to another shot")
        sh["selected_take"] = a.take
        proj.put("shot", sh)
        print("ok")
        return 0
    if a.cmd == "voice":
        res = audio.voice_lines(proj, reg, a.shots or None, a.force)
        if a.lipsync:
            res = {"voice": res, "lipsync": audio.lipsync(proj, reg, a.shots or None)}
        out(res, True)
        return 0
    if a.cmd == "assemble":
        out(assemble.assemble(proj, a.name, a.final, a.burn_subs, a.music), True)
        return 0
    if a.cmd == "analyze":
        rep = analyze.analyze_video(proj, a.video, not a.no_describe, reg, make_shots=not a.no_shots)
        out({k: v for k, v in rep.items() if k != "shots"} | {"shots": len(rep["shots"])}, True)
        return 0
    if a.cmd == "import-videomd":
        out(analyze.import_videomd(proj, a.file))
        return 0
    if a.cmd == "status":
        st = pipeline.status(proj)
        if a.json:
            out(st, True)
            return 0
        print(f"{st['title']}: {st['scenes']} scenes, {st['shots']} shots ({st['seconds']}s), "
              f"{st['characters_with_sheet']}/{st['characters']} character sheets, "
              f"spent ${st['spent_usd']} of ${st['budget_usd']}, gates: {', '.join(st['approvals']) or 'none'}")
        for r in st["rows"]:
            print(f"  {r['shot']:28s} {str(r['dur']) + 's':6s} {r['status']:10s} kf:{'✓' if r['keyframe'] else '·'} "
                  f"end:{'✓' if r['endframe'] else '·'} takes:{r['video_takes']} audio:{r['audio']} qc:{r['qc'] or '-'}")
        print("next:\n  " + "\n  ".join(st["next"]))
        return 0
    if a.cmd == "run":
        res = pipeline.run(proj, reg, a.idea, a.until, a.candidates, a.yes)
        return 0 if res["stopped"] in (None,) else 3
    raise AuteurError(f"unknown command {a.cmd}")


if __name__ == "__main__":
    sys.exit(main())
