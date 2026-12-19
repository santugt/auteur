"""Auteur Studio: a local web board for the project. Standard library only.

    auteur studio            # http://127.0.0.1:8765

Shows the bible, every shot (keyframe, takes, prompt, lint, QC), the budget and the gates. A person can
approve gates, pick takes and start stages (keyframes, render, voice, assemble) from the browser.
Binds to 127.0.0.1 by default. POSTs need the X-Auteur header (blocks cross-site form posts) and
media is only served from inside the project folder.
"""
from __future__ import annotations

import json
import mimetypes
import threading
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from .. import continuity, generate, lint, pipeline, prompts, writer
from ..project import Project
from ..providers import Registry

HERE = Path(__file__).parent
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()  # one paid/heavy job at a time


def board(proj: Project, reg: Registry) -> dict:
    film = proj.film
    vid = reg.for_role(film, "video")
    lint_res = lint.lint_all(proj, vid.caps) if vid else {"shots": {}, "film": [], "counts": {}}
    takes: dict[str, list] = {}
    for t in proj.list("take"):
        takes.setdefault(t["shot"], []).append(
            {k: t.get(k) for k in ("id", "kind", "object", "provider", "model", "mode", "cost_usd", "qc", "created")})
    shots = []
    for s in proj.list("shot"):
        try:
            comp = prompts.compile_shot(proj, s, vid.caps) if vid else {}
        except Exception as e:  # a broken shot must not break the board
            comp = {"error": str(e)}
        shots.append({**s, "takes": takes.get(s["id"], []), "lint": lint_res["shots"].get(s["id"], []),
                      "compiled": comp})

    def refs(e):
        return [r if isinstance(r, str) else r.get("object") or r.get("path") for r in e.get("refs", [])]

    return {
        "film": film, "status": pipeline.status(proj),
        "characters": [{**c, "refs": refs(c), "sheets": [t["object"] for t in takes.get(c["id"], [])]}
                       for c in proj.list("character")],
        "locations": [{**l, "refs": refs(l), "sheets": [t["object"] for t in takes.get(l["id"], [])]}
                      for l in proj.list("location")],
        "scenes": proj.list("scene"), "shots": shots, "film_lint": lint_res["film"],
        "lint_counts": lint_res.get("counts", {}),
        "renders": sorted(p.name for p in (proj.root / "renders").glob("*.mp4")) if (proj.root / "renders").exists() else [],
        "jobs": list(JOBS.values())[-10:],
    }


def start_job(proj: Project, name: str, args: dict) -> dict:
    if not LOCK.acquire(blocking=False):
        raise RuntimeError("another job is running; wait for it to finish")
    job = {"id": uuid.uuid4().hex[:8], "name": name, "state": "running", "log": [], "result": None}
    JOBS[job["id"]] = job

    def work():
        try:
            reg = Registry(proj.root)
            shots = args.get("shots") or None
            if name == "keyframes":
                r = generate.make_keyframes(proj, reg, shots, int(args.get("candidates", 3)), bool(args.get("end")))
            elif name == "sheets":
                r = generate.make_sheets(proj, reg, "all", None, int(args.get("candidates", 2)))
            elif name == "render":
                r = generate.render(proj, reg, shots, int(args.get("takes", 1)), bool(args.get("final")))
            elif name == "voice":
                from ..audio import voice_lines
                r = voice_lines(proj, reg, shots)
            elif name == "assemble":
                from ..assemble import assemble
                r = assemble(proj, "cut", bool(args.get("final")), bool(args.get("burn_subs")))
            elif name == "check":
                r = continuity.check(proj, reg)
            elif name == "run":
                r = pipeline.run(proj, reg, args.get("idea") or None, args.get("until", "assemble"),
                                 log=job["log"].append)
            elif name == "shots":
                r = {s["id"]: writer.plan_shots(proj, reg, s["id"]) for s in proj.list("scene")}
            else:
                raise ValueError(f"unknown job {name}")
            job.update(state="done", result=r)
        except Exception as e:
            job.update(state="error", result=f"{type(e).__name__}: {e}")
            traceback.print_exc()
        finally:
            LOCK.release()

    threading.Thread(target=work, daemon=True).start()
    return job


def make_handler(proj: Project):
    root = proj.root.resolve()

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path in ("/", "/index.html"):
                    return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
                if path == "/api/board":
                    return self._send(200, board(proj, Registry(proj.root)))
                if path == "/api/bible":
                    return self._send(200, {"text": writer.bible_text(proj)})
                if path.startswith("/media/"):
                    f = (root / unquote(path[len("/media/"):])).resolve()
                    if root not in f.parents or not f.is_file():
                        return self._send(404, {"error": "not found"})
                    return self._send(200, f.read_bytes(), mimetypes.guess_type(f.name)[0] or "application/octet-stream")
                return self._send(404, {"error": "not found"})
            except Exception as e:
                return self._send(500, {"error": str(e)})

        def do_POST(self):
            if self.headers.get("X-Auteur") != "1":
                return self._send(403, {"error": "missing X-Auteur header"})
            path = urlparse(self.path).path
            try:
                a = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if path == "/api/approve":
                    proj.approve(a["gate"], a.get("note", "approved in studio"), a.get("limit"))
                elif path == "/api/revoke":
                    proj.revoke(a["gate"])
                elif path == "/api/select":
                    sh = proj.get("shot", a["shot"])
                    if proj.get("take", a["take"])["shot"] != a["shot"]:
                        raise ValueError("that take belongs to another shot")
                    sh["selected_take"] = a["take"]
                    proj.put("shot", sh)
                elif path == "/api/pick":
                    t = a["target"]
                    if t.startswith("shot_"):
                        generate.set_frame(proj, t, a["take"], bool(a.get("end")))
                    else:
                        kind = "character" if t.startswith("char_") else "location" if t.startswith("loc_") else "prop"
                        generate.pick_ref(proj, kind, t, a["take"])
                elif path == "/api/shot":
                    sh = proj.get("shot", a["id"])
                    sh.update({k: v for k, v in a.items() if k != "id"})
                    proj.put("shot", sh)
                elif path == "/api/film":
                    film = proj.film
                    film.update(a)
                    proj.save_film(film)
                elif path == "/api/job":
                    return self._send(200, start_job(proj, a["name"], a.get("args") or {}))
                else:
                    return self._send(404, {"error": "not found"})
                return self._send(200, {"ok": True})
            except Exception as e:
                return self._send(400, {"error": f"{type(e).__name__}: {e}"})

    return H


def serve(proj: Project, host: str = "127.0.0.1", port: int = 8765) -> int:
    srv = ThreadingHTTPServer((host, port), make_handler(proj))
    print(f"Auteur Studio for {proj.film['title']}: http://{host}:{port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
