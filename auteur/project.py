"""Project on disk: plain YAML entities + content-addressed object store + cost ledger + gates.

layout:
    film.yaml
    bible/characters/*.yaml  bible/locations/*.yaml  bible/props/*.yaml
    script/source.md  script/treatment.md  script/scenes/*.yaml
    shots/*.yaml      takes/*.yaml
    approvals.yaml    ledger.jsonl   timeline.yaml
    .auteur/objects/ab/abcdef....png     (immutable media, git-ignored)
    renders/                              (cuts, git-ignored)
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Iterable

from . import schema
from .util import AuteurError, now_iso, read_yaml, sha256_bytes, sha256_file, slugify, write_yaml

DIRS = {
    "character": "bible/characters",
    "location": "bible/locations",
    "prop": "bible/props",
    "scene": "script/scenes",
    "shot": "shots",
    "take": "takes",
}
PREFIX = {"character": "char_", "location": "loc_", "prop": "prop_", "scene": "scene_", "shot": "shot_", "take": "take_"}

GITIGNORE = ".auteur/\nrenders/\n*.tmp\n.env\n"


class Project:
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if not (self.root / "film.yaml").exists():
            raise AuteurError(f"not an Auteur project (no film.yaml): {self.root}")

    # ----- creation -----
    @classmethod
    def init(cls, root: str | Path, title: str = "Untitled", **film) -> "Project":
        root = Path(root)
        if (root / "film.yaml").exists():
            raise AuteurError(f"project already exists: {root}")
        root.mkdir(parents=True, exist_ok=True)
        for d in list(DIRS.values()) + [".auteur/objects", "renders", "script"]:
            (root / d).mkdir(parents=True, exist_ok=True)
        data = schema.normalize("film", {"title": title, **film})
        write_yaml(root / "film.yaml", data)
        (root / ".gitignore").write_text(GITIGNORE)
        write_yaml(root / "approvals.yaml", {})
        return cls(root)

    # ----- film -----
    @property
    def film(self) -> dict:
        return schema.normalize("film", read_yaml(self.root / "film.yaml", {}))

    def save_film(self, film: dict) -> None:
        write_yaml(self.root / "film.yaml", schema.normalize("film", film))

    # ----- entities -----
    def _dir(self, kind: str) -> Path:
        return self.root / DIRS[kind]

    def new_id(self, kind: str, name: str) -> str:
        base = slugify(name, PREFIX[kind])
        cand, n = base, 2
        while (self._dir(kind) / f"{cand}.yaml").exists():
            cand, n = f"{base}_{n}", n + 1
        return cand

    def get(self, kind: str, id_: str) -> dict:
        p = self._dir(kind) / f"{id_}.yaml"
        if not p.exists():
            raise AuteurError(f"{kind} not found: {id_}")
        return schema.normalize(kind, read_yaml(p, {}))

    def exists(self, kind: str, id_: str | None) -> bool:
        return bool(id_) and (self._dir(kind) / f"{id_}.yaml").exists()

    def put(self, kind: str, data: dict) -> dict:
        data = schema.normalize(kind, data)
        if not data.get("id"):
            data["id"] = self.new_id(kind, data.get("name") or data.get("title") or kind)
        write_yaml(self._dir(kind) / f"{data['id']}.yaml", data)
        return data

    def delete(self, kind: str, id_: str) -> None:
        p = self._dir(kind) / f"{id_}.yaml"
        if p.exists():
            p.unlink()

    def list(self, kind: str) -> list[dict]:
        d = self._dir(kind)
        items = [schema.normalize(kind, read_yaml(p, {})) for p in sorted(d.glob("*.yaml"))]
        if kind in ("scene", "shot"):
            scene_order = {s["id"]: s.get("order", 0) for s in self.list("scene")} if kind == "shot" else {}
            items.sort(key=lambda x: (scene_order.get(x.get("scene"), 0), x.get("order", 0), x["id"]))
        return items

    def characters(self) -> dict[str, dict]:
        return {c["id"]: c for c in self.list("character")}

    def locations(self) -> dict[str, dict]:
        return {c["id"]: c for c in self.list("location")}

    def props(self) -> dict[str, dict]:
        return {c["id"]: c for c in self.list("prop")}

    # ----- text docs -----
    def read_text(self, rel: str) -> str:
        p = self.root / rel
        return p.read_text(encoding="utf-8") if p.exists() else ""

    def write_text(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    # ----- object store (immutable, content addressed) -----
    def store_bytes(self, data: bytes, ext: str) -> str:
        h = sha256_bytes(data)
        rel = f".auteur/objects/{h[:2]}/{h}.{ext.lstrip('.')}"
        p = self.root / rel
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        return rel

    def store_file(self, src: str | Path, move: bool = False) -> str:
        src = Path(src)
        h = sha256_file(src)
        rel = f".auteur/objects/{h[:2]}/{h}{src.suffix.lower()}"
        p = self.root / rel
        if not p.exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            (shutil.move if move else shutil.copyfile)(str(src), str(p))
        elif move:
            src.unlink(missing_ok=True)
        return rel

    def path(self, rel: str | None) -> Path | None:
        if not rel:
            return None
        p = Path(rel)
        return p if p.is_absolute() else self.root / p

    def tmp_dir(self) -> Path:
        d = self.root / ".auteur" / "tmp"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ----- takes -----
    def find_take(self, request_hash: str) -> dict | None:
        for t in self.list("take"):
            if t.get("request_hash") == request_hash and t.get("status") == "ready" and self.path(t["object"]).exists():
                return t
        return None

    def takes_for(self, shot_id: str, kind: str | None = None) -> list[dict]:
        return [t for t in self.list("take") if t["shot"] == shot_id and (kind is None or t["kind"] == kind)]

    # ----- ledger (append only) -----
    def log(self, event: str, **fields) -> None:
        rec = {"ts": now_iso(), "event": event, **fields}
        with (self.root / "ledger.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def ledger(self) -> Iterable[dict]:
        p = self.root / "ledger.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

    def spent_usd(self) -> float:
        return round(sum(float(r.get("cost_usd") or 0) for r in self.ledger() if r.get("event") == "generate"), 4)

    # ----- gates (approval does not widen) -----
    def approvals(self) -> dict:
        return read_yaml(self.root / "approvals.yaml", {}) or {}

    def approve(self, gate: str, note: str = "", limit_usd: float | None = None) -> None:
        a = self.approvals()
        a[gate] = {"at": now_iso(), "note": note, "limit_usd": limit_usd}
        write_yaml(self.root / "approvals.yaml", a)
        self.log("approve", gate=gate, note=note, limit_usd=limit_usd)

    def revoke(self, gate: str) -> None:
        a = self.approvals()
        a.pop(gate, None)
        write_yaml(self.root / "approvals.yaml", a)

    def is_approved(self, gate: str) -> bool:
        return gate in self.approvals()
