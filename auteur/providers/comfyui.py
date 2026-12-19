"""ComfyUI (local or remote): run ANY workflow - Wan, LTX, Hunyuan, Flux, SDXL, IP-Adapter, PuLID ...

Export the workflow with "Save (API Format)" and put placeholders in its string inputs:
  {{prompt}} {{negative}} {{image}} {{last_image}} {{ref_0}} {{ref_1}} {{seed}} {{width}} {{height}}
  {{frames}} {{fps}} {{duration}}
A value that is exactly "{{seed}}" (etc.) becomes a number. Images are uploaded first.

    wan_local:
      type: comfyui
      base_url: http://127.0.0.1:8188
      workflow: workflows/wan_i2v.json
      capabilities: {modes: [first_frame, first_last], durations: [3, 5]}
"""
from __future__ import annotations

import json
import random
import uuid
from pathlib import Path

from .base import Capabilities, ImageRequest, Media, Provider, VideoRequest, http_bytes, http_json, http_multipart, poll
from ..util import AuteurError

PX = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1024, 1024), "2.39:1": (1344, 560), "4:5": (896, 1120)}


class ComfyUIProvider(Provider):
    type_name = "comfyui"
    roles = ("image", "video")
    default_caps = Capabilities(modes=["text", "first_frame", "first_last", "reference"], max_refs=2,
                                durations=[3.0, 5.0])

    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.base = config.get("base_url", "http://127.0.0.1:8188").rstrip("/")

    def _upload(self, path: Path) -> str:
        r = http_multipart(f"{self.base}/upload/image", {"overwrite": "true"}, {"image": Path(path)})
        return r["name"] if isinstance(r, dict) else Path(path).name

    def _run(self, values: dict, workflow_key: str = "workflow") -> list[Media]:
        wf_path = self.config.get(workflow_key) or self.config.get("workflow")
        if not wf_path:
            raise AuteurError(f"comfyui profile {self.profile} needs a `{workflow_key}` path")
        wf = json.loads(Path(wf_path).read_text())

        def sub(v):
            if isinstance(v, str):
                for k, val in values.items():
                    token = "{{" + k + "}}"
                    if v == token:
                        return val
                    v = v.replace(token, str(val))
                return v
            if isinstance(v, dict):
                return {k: sub(x) for k, x in v.items()}
            if isinstance(v, list):
                return [sub(x) for x in v]
            return v

        wf = sub(wf)
        r = http_json("POST", f"{self.base}/prompt", {"prompt": wf, "client_id": uuid.uuid4().hex}, timeout=60)
        pid = r.get("prompt_id")
        if not pid:
            raise AuteurError(f"ComfyUI rejected the workflow: {str(r)[:400]}")
        hist = poll(lambda: (http_json("GET", f"{self.base}/history/{pid}") or {}).get(pid),
                    every=3, timeout=self.timeout, what="ComfyUI job")
        out = []
        for node in (hist.get("outputs") or {}).values():
            for key in ("videos", "gifs", "images"):
                for f in node.get(key, []):
                    if f.get("type") == "temp" and key == "images" and node.get("videos"):
                        continue
                    q = f"filename={f['filename']}&subfolder={f.get('subfolder', '')}&type={f.get('type', 'output')}"
                    ext = f["filename"].rsplit(".", 1)[-1].lower()
                    out.append(Media(http_bytes(f"{self.base}/view?{q}"), ext))
        if not out:
            raise AuteurError("ComfyUI job finished with no outputs")
        return out

    def _values(self, req, w, h):
        v = {"prompt": req.prompt, "seed": req.seed if req.seed is not None else random.randint(1, 2**31 - 1),
             "width": w, "height": h, "negative": getattr(req, "negative", "")}
        for i, p in enumerate(req.refs or []):
            v[f"ref_{i}"] = self._upload(p)
        return v

    def image(self, req: ImageRequest):
        w, h = PX.get(req.aspect, (1024, 1024))
        res = []
        for i in range(max(1, req.n)):
            v = self._values(req, w, h)
            if req.seed is not None:
                v["seed"] = req.seed + i
            res += [m for m in self._run(v, "image_workflow") if m.ext in ("png", "jpg", "jpeg", "webp")]
        return res

    def video(self, req: VideoRequest):
        w, h = PX.get(req.aspect, (1280, 720))
        fps = int(self.config.get("fps", 16))
        v = self._values(req, w, h)
        v.update({"fps": fps, "frames": int(req.duration * fps) + 1, "duration": req.duration})
        if req.first_frame:
            v["image"] = self._upload(req.first_frame)
        if req.last_frame:
            v["last_image"] = self._upload(req.last_frame)
        vids = [m for m in self._run(v, "video_workflow") if m.ext in ("mp4", "webm", "mov", "gif", "webp")]
        if not vids:
            raise AuteurError("ComfyUI produced no video file")
        return vids[0]

    def test(self):
        r = http_json("GET", f"{self.base}/system_stats", timeout=10)
        return f"ok ({r.get('system', {}).get('os', 'comfyui')})"
