"""Generic HTTP template provider: connect ANY model API with YAML only, no code.

Works for synchronous and async (submit + poll) APIs, for every role. Placeholders in the
templates: {{prompt}} {{system}} {{negative}} {{duration}} {{aspect}} {{resolution}} {{seed}} {{mode}}
{{first_frame_data_url}} {{first_frame_b64}} {{last_frame_data_url}} {{last_frame_b64}}
{{refs_data_urls}} (JSON list) {{text}} {{voice}} {{voice_bible}} {{id}} (job id, in poll urls).

Example - Kling official API (async):
    kling_direct:
      type: http
      roles: [video]
      headers: {Authorization: "Bearer ${KLING_TOKEN}"}
      submit:
        url: https://api-singapore.klingai.com/v1/videos/image2video
        body: {model_name: kling-v2-1, image: "{{first_frame_b64}}", image_tail: "{{last_frame_b64}}",
               prompt: "{{prompt}}", duration: "{{duration}}", mode: pro}
        id_path: data.task_id
      poll:
        url: https://api-singapore.klingai.com/v1/videos/image2video/{{id}}
        status_path: data.task_status
        done: [succeed]
        failed: [failed]
        every: 8
      result_path: data.task_result.videos.0.url
"""
from __future__ import annotations

import json
from pathlib import Path

from .base import (Capabilities, ImageRequest, Media, Provider, VideoRequest, b64, data_url, fetch_media,
                   http_bytes, http_json, json_path, poll)
from ..util import AuteurError


def _render(tmpl, values: dict):
    if isinstance(tmpl, str):
        for k, v in values.items():
            token = "{{" + k + "}}"
            if tmpl == token:
                return v
            if token in tmpl:
                tmpl = tmpl.replace(token, "" if v is None else (json.dumps(v) if isinstance(v, (list, dict)) else str(v)))
        return tmpl
    if isinstance(tmpl, dict):
        out = {k: _render(v, values) for k, v in tmpl.items()}
        return {k: v for k, v in out.items() if v not in (None, "")}  # drop unset optional fields
    if isinstance(tmpl, list):
        return [_render(v, values) for v in tmpl]
    return tmpl


class HttpTemplateProvider(Provider):
    type_name = "http"
    default_caps = Capabilities(modes=["text", "first_frame"])

    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.roles = tuple(config.get("roles", ["video"]))

    def _call(self, values: dict, default_ext: str) -> Media | str:
        headers = self.config.get("headers", {})
        sub = self.config.get("submit") or {}
        if not sub.get("url"):
            raise AuteurError(f"http profile {self.profile} needs submit.url")
        method = sub.get("method", "POST")
        body = _render(sub.get("body"), values) if sub.get("body") is not None else None
        url = _render(sub["url"], values)
        if sub.get("binary"):  # e.g. TTS endpoints that return audio bytes directly
            return Media(http_bytes(url, headers, self.timeout, method, body), sub.get("ext", default_ext))
        res = http_json(method, url, body, headers, timeout=self.timeout)
        pol = self.config.get("poll")
        if pol:
            job_id = json_path(res, sub.get("id_path", "id"))
            if not job_id:
                raise AuteurError(f"no job id at {sub.get('id_path', 'id')}: {str(res)[:300]}")
            purl = _render(pol["url"], {**values, "id": job_id})

            def check():
                s = http_json(pol.get("method", "GET"), purl, headers=headers)
                st = json_path(s, pol.get("status_path", "status"))
                if st in pol.get("failed", ["failed", "error", "FAILED"]):
                    raise AuteurError(f"job {job_id} failed: {str(s)[:300]}")
                return s if st in pol.get("done", ["succeeded", "completed", "success", "COMPLETED"]) else None

            res = poll(check, every=float(pol.get("every", 5)), timeout=self.timeout, what=f"{self.profile} job")
        if self.config.get("text_path"):
            return str(json_path(res, self.config["text_path"]) or "")
        out = json_path(res, self.config.get("result_path", "url"))
        if isinstance(out, list):
            out = out[0]
        if not isinstance(out, str):
            raise AuteurError(f"no result at {self.config.get('result_path')}: {str(res)[:300]}")
        if self.config.get("result_is_base64"):
            import base64
            return Media(base64.b64decode(out), self.config.get("result_ext", default_ext))
        return fetch_media(out, headers if self.config.get("auth_download") else None, default_ext)

    def complete(self, prompt, system="", images=None, json_mode=False, max_tokens=16000):
        r = self._call({"prompt": prompt, "system": system, "images_data_urls": [data_url(Path(p)) for p in images or []]},
                       "txt")
        return r if isinstance(r, str) else r.data.decode("utf-8", "replace")

    def video(self, req: VideoRequest):
        return self._call(self._vals(req), "mp4")

    def image(self, req: ImageRequest):
        return [self._call({**self._vals(req), "n": req.n}, "png") for _ in range(1 if self.config.get("batch") else max(1, req.n))]

    def tts(self, text, voice, voice_bible=""):
        return self._call({"text": text, "voice": voice, "voice_bible": voice_bible}, "mp3")

    def lipsync(self, video, audio):
        return self._call({"video_data_url": data_url(video), "audio_data_url": data_url(audio)}, "mp4")

    @staticmethod
    def _vals(req) -> dict:
        first = getattr(req, "first_frame", None)
        last = getattr(req, "last_frame", None)
        return {"prompt": req.prompt, "negative": getattr(req, "negative", ""),
                "duration": int(getattr(req, "duration", 5)), "aspect": req.aspect,
                "resolution": getattr(req, "resolution", ""), "seed": req.seed, "mode": getattr(req, "mode", ""),
                "first_frame_data_url": data_url(first) if first else None,
                "first_frame_b64": b64(first) if first else None,
                "last_frame_data_url": data_url(last) if last else None,
                "last_frame_b64": b64(last) if last else None,
                "refs_data_urls": [data_url(p) for p in (req.refs or [])] or None}
