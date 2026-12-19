"""OpenAI-compatible adapter.

One adapter covers: OpenAI, OpenRouter, DeepSeek, Groq, Together, Mistral, xAI, Moonshot/Kimi,
Zhipu/GLM, Qwen (DashScope compatible mode), Volcengine Ark (Doubao/Seedream), local Ollama,
LM Studio, vLLM, llama.cpp server - anything that speaks /chat/completions.

Roles: llm/vlm (chat), image (/images/generations, /images/edits), tts (/audio/speech),
video (/videos, the Sora-style async API).
"""
from __future__ import annotations

import base64
from pathlib import Path

from ..util import AuteurError
from .base import (Capabilities, ImageRequest, Media, Provider, VideoRequest, data_url, fetch_media,
                   http_bytes, http_json, http_multipart, poll)

SIZE_FOR_ASPECT = {"16:9": "1536x1024", "9:16": "1024x1536", "1:1": "1024x1024",
                   "2.39:1": "1536x1024", "4:5": "1024x1536"}
VIDEO_SIZE = {("16:9", "720p"): "1280x720", ("9:16", "720p"): "720x1280",
              ("16:9", "1080p"): "1792x1024", ("9:16", "1080p"): "1024x1792"}


class OpenAICompatProvider(Provider):
    type_name = "openai"
    roles = ("llm", "vlm", "image", "tts", "video")
    default_caps = Capabilities(modes=["text", "first_frame"], max_refs=4, durations=[4.0, 8.0, 12.0],
                                vision=True, native_audio=True)

    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.base = config.get("base_url", "https://api.openai.com/v1").rstrip("/")
        self.key = config.get("api_key", "")

    def _h(self):
        h = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        h.update(self.config.get("headers", {}))
        return h

    # ----- llm / vlm -----
    def complete(self, prompt, system="", images=None, json_mode=False, max_tokens=16000):
        content: list | str = prompt
        if images:
            content = [{"type": "text", "text": prompt}] + [
                {"type": "image_url", "image_url": {"url": data_url(Path(p))}} for p in images]
        messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
        body = {"model": self.model, "messages": messages, **self.config.get("extra", {})}
        tok_field = self.config.get("max_tokens_field", "max_completion_tokens")
        if tok_field:
            body[tok_field] = max_tokens
        if json_mode and self.config.get("json_mode", True):
            body["response_format"] = {"type": "json_object"}
        r = http_json("POST", f"{self.base}/chat/completions", body, self._h(), timeout=self.timeout)
        try:
            msg = r["choices"][0]["message"]
        except (KeyError, IndexError):
            raise AuteurError(f"unexpected chat response: {str(r)[:300]}")
        return msg.get("content") or ""

    # ----- image -----
    def image(self, req: ImageRequest):
        size = req.size or SIZE_FOR_ASPECT.get(req.aspect, "1024x1024")
        if req.refs:
            r = http_multipart(f"{self.base}/images/edits",
                               {"model": self.model, "prompt": req.prompt, "n": req.n, "size": size},
                               {"image[]": [Path(p) for p in req.refs]}, self._h(), timeout=self.timeout)
        else:
            r = http_json("POST", f"{self.base}/images/generations",
                          {"model": self.model, "prompt": req.prompt, "n": req.n, "size": size,
                           **self.config.get("extra", {})}, self._h(), timeout=self.timeout)
        out = []
        for d in (r or {}).get("data", []):
            if d.get("b64_json"):
                out.append(Media(base64.b64decode(d["b64_json"]), "png"))
            elif d.get("url"):
                out.append(fetch_media(d["url"], default_ext="png"))
        if not out:
            raise AuteurError(f"no image in response: {str(r)[:300]}")
        return out

    # ----- tts -----
    def tts(self, text, voice, voice_bible=""):
        body = {"model": self.model, "input": text, "voice": voice or self.config.get("voice", "alloy"),
                "response_format": "mp3"}
        if voice_bible and self.config.get("instructions", True):
            body["instructions"] = voice_bible
        return Media(http_bytes(f"{self.base}/audio/speech", self._h(), self.timeout, "POST", body), "mp3")

    # ----- video (Sora-style /videos) -----
    def video(self, req: VideoRequest):
        size = VIDEO_SIZE.get((req.aspect, req.resolution), "1280x720")
        fields = {"model": self.model, "prompt": req.prompt, "seconds": str(int(req.duration)), "size": size}
        files = {"input_reference": req.first_frame} if req.first_frame else {}
        job = http_multipart(f"{self.base}/videos", fields, files, self._h(), timeout=self.timeout)
        vid = job.get("id") if isinstance(job, dict) else None
        if not vid:
            raise AuteurError(f"video submit failed: {str(job)[:300]}")

        def check():
            s = http_json("GET", f"{self.base}/videos/{vid}", headers=self._h())
            st = s.get("status")
            if st in ("failed", "cancelled"):
                raise AuteurError(f"video {vid} {st}: {s.get('error')}")
            return s if st == "completed" else None

        poll(check, every=10, timeout=self.timeout, what=f"video {vid}")
        return Media(http_bytes(f"{self.base}/videos/{vid}/content", self._h(), self.timeout), "mp4", {"job": vid})

    def test(self):
        r = http_json("GET", f"{self.base}/models", headers=self._h(), timeout=30)
        n = len(r.get("data", [])) if isinstance(r, dict) else 0
        return f"ok ({n} models visible)"
