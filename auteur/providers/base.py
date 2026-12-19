"""Provider layer: one interface per role, many adapters, capability-aware.

Roles: llm, vlm (an llm that sees images), image, video, tts, lipsync.
Every adapter declares Capabilities so the pipeline can route a shot to the right mode
(text / first_frame / first_last / reference) and warn before money is spent.
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import random
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..util import AuteurError

ROLES = ("llm", "vlm", "image", "video", "tts", "lipsync")


@dataclass
class Capabilities:
    # video / image modes: text, first_frame, first_last, reference
    modes: list[str] = field(default_factory=lambda: ["text"])
    max_refs: int = 0                         # reference images accepted together
    durations: list[float] = field(default_factory=lambda: [5.0])
    resolutions: list[str] = field(default_factory=lambda: ["720p", "1080p"])
    aspects: list[str] = field(default_factory=lambda: ["16:9", "9:16", "1:1"])
    native_audio: bool = False                # model returns its own soundtrack / speech
    audio_reference: bool = False             # accepts a voice sample
    prompt_char_limit: int | None = None      # vendors truncate silently: we warn instead
    vision: bool = False                      # llm can read images
    # pricing, USD (0 = unknown/free; estimate shows "unknown")
    price_per_second: float = 0.0             # video
    price_per_image: float = 0.0              # image
    price_per_1k_chars: float = 0.0           # tts
    price_in_per_mtok: float = 0.0            # llm
    price_out_per_mtok: float = 0.0           # llm

    @classmethod
    def from_dict(cls, d: dict | None, base: "Capabilities | None" = None) -> "Capabilities":
        c = Capabilities(**{**(base.__dict__ if base else {})})
        for k, v in (d or {}).items():
            if hasattr(c, k):
                setattr(c, k, v)
        return c

    def nearest_duration(self, want: float) -> float:
        if not self.durations:
            return want
        return min(self.durations, key=lambda d: (abs(d - want), -d))


@dataclass
class VideoRequest:
    prompt: str
    duration: float = 5.0
    aspect: str = "16:9"
    resolution: str = "720p"
    mode: str = "text"
    first_frame: Path | None = None
    last_frame: Path | None = None
    refs: list[Path] = field(default_factory=list)
    audio_ref: Path | None = None
    seed: int | None = None
    negative: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class ImageRequest:
    prompt: str
    aspect: str = "16:9"
    refs: list[Path] = field(default_factory=list)
    n: int = 1
    seed: int | None = None
    size: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class Media:
    data: bytes
    ext: str
    meta: dict = field(default_factory=dict)


class Provider:
    """Base adapter. Subclasses implement the methods for the roles they support."""

    type_name = "base"
    roles: tuple[str, ...] = ()
    default_caps = Capabilities()

    def __init__(self, profile: str, config: dict):
        self.profile = profile
        self.config = config
        self.model = config.get("model", "")
        self.caps = Capabilities.from_dict(config.get("capabilities"), self.default_caps)
        self.timeout = int(config.get("timeout", 900))

    # --- roles ---
    def complete(self, prompt: str, system: str = "", images: list[Path] | None = None,
                 json_mode: bool = False, max_tokens: int = 16000) -> str:
        raise AuteurError(f"{self.type_name} does not support llm")

    def image(self, req: ImageRequest) -> list[Media]:
        raise AuteurError(f"{self.type_name} does not support image")

    def video(self, req: VideoRequest) -> Media:
        raise AuteurError(f"{self.type_name} does not support video")

    def tts(self, text: str, voice: str | None, voice_bible: str = "") -> Media:
        raise AuteurError(f"{self.type_name} does not support tts")

    def lipsync(self, video: Path, audio: Path) -> Media:
        raise AuteurError(f"{self.type_name} does not support lipsync")

    def test(self) -> str:
        return "configured (no live test implemented)"

    def describe(self) -> dict:
        return {"profile": self.profile, "type": self.type_name, "model": self.model,
                "roles": list(self.roles), "capabilities": self.caps.__dict__}


# ---------------- HTTP helpers (stdlib only) ----------------

def http_json(method: str, url: str, body: Any = None, headers: dict | None = None,
              timeout: int = 120, retries: int = 3) -> Any:
    data = None
    hdrs = {"Accept": "application/json", **(headers or {})}
    if body is not None:
        data = json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    raw = _request(method, url, data, hdrs, timeout, retries)
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        raise AuteurError(f"non-JSON response from {url}: {raw[:300]!r}")


def http_bytes(url: str, headers: dict | None = None, timeout: int = 600, method: str = "GET",
               body: Any = None) -> bytes:
    data = json.dumps(body).encode() if body is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    return _request(method, url, data, hdrs, timeout, 3)


def http_multipart(url: str, fields: dict, files: dict, headers: dict | None = None,
                   timeout: int = 300) -> Any:
    """files: name -> Path or list[Path]."""
    boundary = uuid.uuid4().hex
    parts: list[bytes] = []
    for k, v in fields.items():
        if v is None:
            continue
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    for k, paths in files.items():
        for p in paths if isinstance(paths, list) else [paths]:
            p = Path(p)
            mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{p.name}"\r\n'
                         f"Content-Type: {mime}\r\n\r\n".encode() + p.read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    hdrs = {"Content-Type": f"multipart/form-data; boundary={boundary}", **(headers or {})}
    raw = _request("POST", url, b"".join(parts), hdrs, timeout, 2)
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return raw


def _request(method, url, data, headers, timeout, retries) -> bytes:
    last = None
    # Rate limits (429) on shared quotas (Vertex AI, fal, ...) clear in tens of seconds to minutes:
    # retry them patiently with jittered backoff, separately from the short budget for other errors.
    rate_retries = int(os.environ.get("AUTEUR_RATE_RETRIES", "8"))
    attempt = rate_hits = 0
    while True:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            body = e.read()[:2000].decode("utf-8", "replace")
            if e.code == 429 and rate_hits < rate_retries:
                rate_hits += 1
                ra = e.headers.get("retry-after")
                wait = float(ra) if ra and ra.replace(".", "", 1).isdigit() else min(60, 5 * 2 ** (rate_hits - 1))
                time.sleep(wait * random.uniform(0.8, 1.2))
                last = e
                continue
            if e.code in (500, 502, 503, 504) and attempt < retries:
                attempt += 1
                time.sleep(min(float(e.headers.get("retry-after") or 2 ** attempt), 60))
                last = e
                continue
            raise AuteurError(f"HTTP {e.code} from {_safe(url)}: {body}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
            if attempt < retries:
                attempt += 1
                time.sleep(2 ** attempt)
                continue
            break
    raise AuteurError(f"request to {_safe(url)} failed: {last}")


def _safe(url: str) -> str:
    """Never echo query-string secrets (?key=...) into logs or errors."""
    return url.split("?")[0]


def poll(fn, every: float = 5.0, timeout: float = 1800.0, what: str = "job"):
    """Call fn() until it returns a non-None value."""
    t0 = time.time()
    while True:
        out = fn()
        if out is not None:
            return out
        if time.time() - t0 > timeout:
            raise AuteurError(f"{what} timed out after {int(timeout)}s")
        time.sleep(every)


def data_url(path: Path) -> str:
    mime = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
    return f"data:{mime};base64," + base64.b64encode(Path(path).read_bytes()).decode()


def b64(path: Path) -> str:
    return base64.b64encode(Path(path).read_bytes()).decode()


def mime_of(path: Path) -> str:
    return mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def ext_from_url(url: str, default: str) -> str:
    tail = url.split("?")[0].rsplit(".", 1)
    return tail[1].lower() if len(tail) == 2 and len(tail[1]) <= 4 else default


def json_path(obj: Any, path: str) -> Any:
    """Tiny JSON path: 'a.b[0].c' or 'a.b.0.c'."""
    cur = obj
    if not path:
        return cur
    for part in path.replace("[", ".").replace("]", "").split("."):
        if part == "":
            continue
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
        if cur is None:
            return None
    return cur


def fetch_media(url_or_data: str, headers: dict | None = None, default_ext: str = "mp4") -> Media:
    if url_or_data.startswith("data:"):
        head, _, payload = url_or_data.partition(",")
        mime = head[5:].split(";")[0]
        ext = (mimetypes.guess_extension(mime) or f".{default_ext}").lstrip(".")
        return Media(base64.b64decode(payload), ext)
    return Media(http_bytes(url_or_data, headers=headers), ext_from_url(url_or_data, default_ext),
                 {"source_url": _safe(url_or_data)})
