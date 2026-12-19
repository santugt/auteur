"""Small shared helpers: YAML I/O, hashing, ids, ffmpeg, JSON extraction."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import yaml


class AuteurError(RuntimeError):
    """An error meant to be shown to the user as-is."""


# ---------- YAML / JSON ----------

class _Dumper(yaml.SafeDumper):
    pass


def _str_presenter(dumper, data):
    style = "|" if "\n" in data else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


_Dumper.add_representer(str, _str_presenter)


def read_yaml(path: str | Path, default: Any = None) -> Any:
    p = Path(path)
    if not p.exists():
        return default
    with p.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return default if data is None else data


def write_yaml(path: str | Path, data: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        yaml.dump(data, f, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)
    os.replace(tmp, p)


def extract_json(text: str) -> Any:
    """Pull the first JSON object/array out of an LLM reply (handles ```json fences and chatter)."""
    if text is None:
        raise AuteurError("empty model reply")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if not starts:
        raise AuteurError(f"no JSON found in model reply: {text[:200]!r}")
    start = min(starts)
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return json.loads(text[start : i + 1])
    raise AuteurError(f"unterminated JSON in model reply: {text[:200]!r}")


# ---------- ids / hashing ----------

def slugify(name: str, prefix: str = "") -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "item"
    if s[0].isdigit() and not prefix:
        s = "x" + s
    return f"{prefix}{s}"[:64]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def stable_hash(obj: Any) -> str:
    return sha256_bytes(json.dumps(obj, sort_keys=True, default=str, ensure_ascii=False).encode())[:16]


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------- ffmpeg ----------

def ffmpeg_bin() -> str:
    b = os.environ.get("AUTEUR_FFMPEG") or shutil.which("ffmpeg")
    if not b:
        raise AuteurError("ffmpeg not found on PATH (install it, or set AUTEUR_FFMPEG)")
    return b


def ffprobe_bin() -> str:
    b = os.environ.get("AUTEUR_FFPROBE") or shutil.which("ffprobe")
    if not b:
        raise AuteurError("ffprobe not found on PATH")
    return b


def run(cmd: list[str], timeout: int = 1800) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "")[-1500:]
        raise AuteurError(f"command failed ({cmd[0]}): {tail}")
    return proc


def ffmpeg(*args: str, timeout: int = 1800) -> None:
    run([ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args], timeout=timeout)


def probe(path: str | Path) -> dict:
    out = run([ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    return json.loads(out.stdout)


def media_duration(path: str | Path) -> float:
    info = probe(path)
    try:
        return float(info["format"]["duration"])
    except (KeyError, ValueError):
        return 0.0


def has_audio(path: str | Path) -> bool:
    return any(s.get("codec_type") == "audio" for s in probe(path).get("streams", []))


def env_expand(value: Any) -> Any:
    """Expand ${VAR} / ${VAR:-default} in strings, recursively. Secrets live in env, never in files."""
    if isinstance(value, str):
        def rep(m):
            name, _, default = m.group(1).partition(":-")
            return os.environ.get(name, default)
        return re.sub(r"\$\{([^}]+)\}", rep, value)
    if isinstance(value, dict):
        return {k: env_expand(v) for k, v in value.items()}
    if isinstance(value, list):
        return [env_expand(v) for v in value]
    return value
