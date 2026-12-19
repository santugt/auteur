"""Model aggregators: fal.ai and Replicate. Between them: Kling, Seedance, Veo, Hailuo/MiniMax,
Wan, LTX, Hunyuan, Pika, Luma, Flux, Seedream, Nano Banana, Ideogram, Recraft ... hundreds of models.

Each model names its inputs differently, so the profile carries a `params` map from Auteur's
fields to the model's field names, plus fixed `extra` inputs. Example (fal Kling image-to-video):

    kling:
      type: fal
      model: fal-ai/kling-video/v2.1/pro/image-to-video
      api_key: ${FAL_KEY}
      params: {first_frame: image_url, last_frame: tail_image_url, duration: duration}
      duration_as_string: true
      capabilities: {modes: [first_frame, first_last], durations: [5, 10], price_per_second: 0.098}
"""
from __future__ import annotations

from .base import (Capabilities, ImageRequest, Media, Provider, VideoRequest, data_url, fetch_media,
                   http_json, json_path, poll)
from ..util import AuteurError

DEFAULT_VIDEO_PARAMS = {"prompt": "prompt", "first_frame": "image_url", "last_frame": "end_image_url",
                        "refs": "reference_image_urls", "duration": "duration", "aspect": "aspect_ratio",
                        "resolution": "resolution", "seed": "seed", "negative": "negative_prompt",
                        "audio_ref": "audio_url"}
DEFAULT_IMAGE_PARAMS = {"prompt": "prompt", "refs": "image_urls", "aspect": "aspect_ratio",
                        "n": "num_images", "seed": "seed"}


def _build_inputs(cfg: dict, req, defaults: dict, video: bool) -> dict:
    m = {**defaults, **(cfg.get("params") or {})}
    out: dict = {}

    def put(field, value):
        key = m.get(field)
        if key and value not in (None, "", []):
            out[key] = value

    put("prompt", req.prompt)
    put("seed", req.seed)
    put("aspect", req.aspect)
    if video:
        dur = req.duration
        dur = int(dur) if float(dur).is_integer() else dur
        put("duration", str(dur) if cfg.get("duration_as_string") else dur)
        put("resolution", req.resolution)
        put("negative", req.negative)
        put("first_frame", data_url(req.first_frame) if req.first_frame else None)
        put("last_frame", data_url(req.last_frame) if req.last_frame else None)
        put("audio_ref", data_url(req.audio_ref) if req.audio_ref else None)
        if req.refs and req.mode == "reference":
            put("refs", [data_url(p) for p in req.refs])
    else:
        put("n", req.n)
        if req.refs:
            refs = [data_url(p) for p in req.refs]
            put("refs", refs if not cfg.get("single_ref") else refs[0])
    out.update(cfg.get("extra") or {})
    out.update(getattr(req, "extra", None) or {})
    return out


def _find_media_url(result, preferred: str | None, kind: str) -> str | None:
    if preferred:
        v = json_path(result, preferred)
        if isinstance(v, str):
            return v
    for path in ([f"{kind}.url", f"{kind}s.0.url", "video.url", "videos.0.url", "images.0.url", "image.url",
                  "output.0", "output", "url"]):
        v = json_path(result, path)
        if isinstance(v, str) and (v.startswith("http") or v.startswith("data:")):
            return v
    return None


class FalProvider(Provider):
    type_name = "fal"
    roles = ("image", "video")
    default_caps = Capabilities(modes=["text", "first_frame"], max_refs=0, durations=[5.0, 10.0])

    def _h(self):
        return {"Authorization": f"Key {self.config.get('api_key', '')}"}

    def _run(self, inputs: dict) -> dict:
        base = self.config.get("base_url", "https://queue.fal.run").rstrip("/")
        sub = http_json("POST", f"{base}/{self.model}", inputs, self._h(), timeout=120)
        status_url, response_url = sub.get("status_url"), sub.get("response_url")
        if not status_url:
            raise AuteurError(f"fal submit failed: {str(sub)[:300]}")

        def check():
            s = http_json("GET", status_url, headers=self._h())
            st = s.get("status")
            if st in ("ERROR", "FAILED"):
                raise AuteurError(f"fal job failed: {str(s)[:300]}")
            return s if st == "COMPLETED" else None

        poll(check, every=5, timeout=self.timeout, what=f"fal {self.model}")
        return http_json("GET", response_url, headers=self._h())

    def video(self, req: VideoRequest):
        res = self._run(_build_inputs(self.config, req, DEFAULT_VIDEO_PARAMS, True))
        url = _find_media_url(res, self.config.get("result_path"), "video")
        if not url:
            raise AuteurError(f"no video url in fal result: {str(res)[:300]}")
        return fetch_media(url, default_ext="mp4")

    def image(self, req: ImageRequest):
        res = self._run(_build_inputs(self.config, req, DEFAULT_IMAGE_PARAMS, False))
        urls = [i.get("url") for i in res.get("images", []) if isinstance(i, dict)] or \
               [_find_media_url(res, self.config.get("result_path"), "image")]
        urls = [u for u in urls if u]
        if not urls:
            raise AuteurError(f"no image url in fal result: {str(res)[:300]}")
        return [fetch_media(u, default_ext="png") for u in urls]


class ReplicateProvider(Provider):
    type_name = "replicate"
    roles = ("image", "video", "tts", "lipsync")
    default_caps = Capabilities(modes=["text", "first_frame"], durations=[5.0, 10.0])

    def _h(self):
        return {"Authorization": f"Bearer {self.config.get('api_key', '')}", "Prefer": "wait=60"}

    def _run(self, inputs: dict):
        base = "https://api.replicate.com/v1"
        if ":" in self.model:   # owner/name:version
            pred = http_json("POST", f"{base}/predictions", {"version": self.model.split(":", 1)[1], "input": inputs},
                             self._h(), timeout=120)
        else:
            pred = http_json("POST", f"{base}/models/{self.model}/predictions", {"input": inputs}, self._h(), timeout=120)

        def check():
            nonlocal pred
            st = pred.get("status")
            if st == "succeeded":
                return pred
            if st in ("failed", "canceled"):
                raise AuteurError(f"replicate {st}: {pred.get('error')}")
            pred = http_json("GET", pred["urls"]["get"], headers=self._h())
            return pred if pred.get("status") == "succeeded" else None

        return poll(check, every=4, timeout=self.timeout, what=f"replicate {self.model}")["output"]

    def _first_url(self, out):
        if isinstance(out, list):
            out = out[0] if out else None
        if isinstance(out, dict):
            out = out.get("url") or next((v for v in out.values() if isinstance(v, str)), None)
        if not isinstance(out, str):
            raise AuteurError(f"replicate output has no media url: {str(out)[:200]}")
        return out

    def video(self, req: VideoRequest):
        params = {**DEFAULT_VIDEO_PARAMS, "first_frame": "start_image", "last_frame": "end_image",
                  "refs": "reference_images", **(self.config.get("params") or {})}
        out = self._run(_build_inputs({**self.config, "params": params}, req, {}, True))
        return fetch_media(self._first_url(out), default_ext="mp4")

    def image(self, req: ImageRequest):
        params = {**DEFAULT_IMAGE_PARAMS, "refs": "input_images", "n": "num_outputs", **(self.config.get("params") or {})}
        out = self._run(_build_inputs({**self.config, "params": params}, req, {}, False))
        urls = out if isinstance(out, list) else [out]
        return [fetch_media(self._first_url(u), default_ext="png") for u in urls]

    def tts(self, text, voice, voice_bible=""):
        key = (self.config.get("params") or {}).get("voice", "voice")
        out = self._run({"text": text, key: voice, **(self.config.get("extra") or {})})
        return fetch_media(self._first_url(out), default_ext="wav")

    def lipsync(self, video, audio):
        p = {"video": "video", "audio": "audio", **(self.config.get("params") or {})}
        out = self._run({p["video"]: data_url(video), p["audio"]: data_url(audio), **(self.config.get("extra") or {})})
        return fetch_media(self._first_url(out), default_ext="mp4")
