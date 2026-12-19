"""Google Gemini API (generativelanguage.googleapis.com).

Roles: llm/vlm (Gemini), image (Gemini image models, e.g. "Nano Banana" - multi-reference editing),
video (Veo via predictLongRunning: text, first frame, first+last frame, reference images).
"""
from __future__ import annotations

import base64
from pathlib import Path

from ..util import AuteurError
from .base import (Capabilities, ImageRequest, Media, Provider, VideoRequest, b64, http_bytes, http_json,
                   mime_of, poll)

BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(Provider):
    type_name = "gemini"
    roles = ("llm", "vlm", "image", "video")
    default_caps = Capabilities(modes=["text", "first_frame", "first_last", "reference"], max_refs=3,
                                durations=[4.0, 6.0, 8.0], native_audio=True, vision=True)

    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.key = config.get("api_key", "")
        self.base = config.get("base_url", BASE).rstrip("/")

    def _h(self):
        return {"x-goog-api-key": self.key}

    def _generate(self, parts, system="", json_mode=False, image_out=False, max_tokens=None):
        body = {"contents": [{"role": "user", "parts": parts}]}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        cfg = {}
        if max_tokens:
            cfg["maxOutputTokens"] = int(self.config.get("max_tokens", max_tokens))
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        if image_out:
            cfg["responseModalities"] = ["IMAGE", "TEXT"]
        if cfg:
            body["generationConfig"] = cfg
        return http_json("POST", f"{self.base}/models/{self.model}:generateContent", body, self._h(),
                         timeout=self.timeout)

    def complete(self, prompt, system="", images=None, json_mode=False, max_tokens=16000):
        parts = [{"inline_data": {"mime_type": mime_of(Path(p)), "data": b64(Path(p))}} for p in images or []]
        parts.append({"text": prompt})
        r = self._generate(parts, system, json_mode, max_tokens=max_tokens)
        if r.get("candidates") and r["candidates"][0].get("finishReason") == "MAX_TOKENS":
            raise AuteurError(f"{self.model} hit its output limit; raise max_tokens in the profile")
        try:
            return "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError):
            raise AuteurError(f"unexpected Gemini response: {str(r)[:300]}")

    def image(self, req: ImageRequest):
        out = []
        for _ in range(max(1, req.n)):
            parts = [{"inline_data": {"mime_type": mime_of(Path(p)), "data": b64(Path(p))}} for p in req.refs]
            parts.append({"text": f"{req.prompt}\nAspect ratio {req.aspect}."})
            r = self._generate(parts, image_out=True)
            for c in r.get("candidates", []):
                for p in c.get("content", {}).get("parts", []):
                    d = p.get("inline_data") or p.get("inlineData")
                    if d:
                        out.append(Media(base64.b64decode(d["data"]), "png"))
        if not out:
            raise AuteurError(f"no image returned by {self.model}")
        return out

    def video(self, req: VideoRequest):
        inst = {"prompt": req.prompt}
        if req.first_frame:
            inst["image"] = {"bytesBase64Encoded": b64(req.first_frame), "mimeType": mime_of(req.first_frame)}
        if req.last_frame:
            inst["lastFrame"] = {"bytesBase64Encoded": b64(req.last_frame), "mimeType": mime_of(req.last_frame)}
        if req.refs and req.mode == "reference":
            inst["referenceImages"] = [{"image": {"bytesBase64Encoded": b64(p), "mimeType": mime_of(p)},
                                        "referenceType": "asset"} for p in req.refs[: self.caps.max_refs]]
        params = {"aspectRatio": req.aspect if req.aspect in ("16:9", "9:16") else "16:9",
                  "durationSeconds": int(req.duration), "resolution": req.resolution,
                  **self.config.get("extra", {})}
        if req.negative:
            params["negativePrompt"] = req.negative
        op = http_json("POST", f"{self.base}/models/{self.model}:predictLongRunning",
                       {"instances": [inst], "parameters": params}, self._h(), timeout=120)
        name = op.get("name")
        if not name:
            raise AuteurError(f"Veo submit failed: {str(op)[:300]}")

        def check():
            s = http_json("GET", f"{self.base}/{name}", headers=self._h())
            if s.get("error"):
                raise AuteurError(f"Veo error: {s['error']}")
            return s if s.get("done") else None

        s = poll(check, every=10, timeout=self.timeout, what="Veo operation")
        resp = s.get("response", {})
        samples = (resp.get("generateVideoResponse", {}) or {}).get("generatedSamples") or resp.get("generatedVideos") or []
        if not samples:
            raise AuteurError(f"Veo returned no video (possibly filtered): {str(resp)[:300]}")
        uri = samples[0]["video"]["uri"]
        return Media(http_bytes(uri, headers=self._h(), timeout=self.timeout), "mp4", {"operation": name})

    def test(self):
        r = http_json("GET", f"{self.base}/models/{self.model}", headers=self._h(), timeout=30)
        return f"ok ({r.get('displayName', self.model)})"


class VertexProvider(GeminiProvider):
    """Google Vertex AI with an API key (express mode or a project key). Same models as the Gemini API
    (Gemini, Nano Banana images, Veo), billed to your Google Cloud billing account.

    Verified 2026-12-19: text and images on the global endpoint; Veo needs the project + region path,
    polled with :fetchPredictOperation, and returns the mp4 inline (bytesBase64Encoded).

        vertex_veo:
          type: vertex
          model: veo-3.1-fast-generate-001
          api_key: ${VERTEX_API_KEY}
          project: my-gcp-project-id
          location: us-central1
          extra: {generateAudio: false}
    """

    type_name = "vertex"

    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.project = config.get("project", "")
        self.location = config.get("location", "us-central1")
        self.base = config.get("base_url", "https://aiplatform.googleapis.com/v1/publishers/google").rstrip("/")

    def _video_base(self):
        if not self.project:
            raise AuteurError(f"profile '{self.profile}': Veo on Vertex needs `project:` (your Google Cloud project id)")
        loc = self.location
        host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
        return f"https://{host}/v1/projects/{self.project}/locations/{loc}/publishers/google/models/{self.model}"

    def video(self, req: VideoRequest):
        inst = {"prompt": req.prompt}
        if req.first_frame:
            inst["image"] = {"bytesBase64Encoded": b64(req.first_frame), "mimeType": mime_of(req.first_frame)}
        if req.last_frame:
            inst["lastFrame"] = {"bytesBase64Encoded": b64(req.last_frame), "mimeType": mime_of(req.last_frame)}
        if req.refs and req.mode == "reference":
            inst["referenceImages"] = [{"image": {"bytesBase64Encoded": b64(p), "mimeType": mime_of(p)},
                                        "referenceType": "asset"} for p in req.refs[: self.caps.max_refs]]
        params = {"aspectRatio": req.aspect if req.aspect in ("16:9", "9:16") else "16:9",
                  "durationSeconds": int(req.duration), "resolution": req.resolution, "sampleCount": 1,
                  **self.config.get("extra", {})}
        if req.negative:
            params["negativePrompt"] = req.negative
        if req.seed is not None:
            params["seed"] = int(req.seed)
        base = self._video_base()
        op = http_json("POST", f"{base}:predictLongRunning", {"instances": [inst], "parameters": params},
                       self._h(), timeout=120)
        name = op.get("name")
        if not name:
            raise AuteurError(f"Veo submit failed: {str(op)[:300]}")

        def check():
            s = http_json("POST", f"{base}:fetchPredictOperation", {"operationName": name}, self._h(), timeout=120)
            if s.get("error"):
                raise AuteurError(f"Veo error: {s['error']}")
            return s if s.get("done") else None

        s = poll(check, every=10, timeout=self.timeout, what="Veo operation")
        resp = s.get("response", {})
        vids = resp.get("videos") or []
        if not vids:
            raise AuteurError(f"Veo returned no video (filtered: {resp.get('raiMediaFilteredCount')}): {str(resp)[:200]}")
        v = vids[0]
        if v.get("bytesBase64Encoded"):
            return Media(base64.b64decode(v["bytesBase64Encoded"]), "mp4", {"operation": name})
        raise AuteurError(f"Veo wrote to {v.get('gcsUri')}; remove storageUri from `extra` to get bytes back")

    def test(self):
        if "veo" in self.model:
            self._video_base()
            return "configured (Veo is only tested by a real render, which costs money)"
        r = self._generate([{"text": "Reply with OK"}])
        return "ok: " + "".join(p.get("text", "") for p in r["candidates"][0]["content"]["parts"])[:20]
