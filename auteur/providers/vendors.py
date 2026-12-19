"""Direct vendor APIs: Volcengine/BytePlus Ark (Seedance), MiniMax (Hailuo video + speech),
ElevenLabs (locked voices), Kling official API is reachable through fal or http_template.
"""
from __future__ import annotations

from .base import Capabilities, Media, Provider, VideoRequest, data_url, fetch_media, http_bytes, http_json, poll
from ..util import AuteurError


class ArkSeedanceProvider(Provider):
    """Seedance on Volcengine Ark (China) or BytePlus ModelArk (international).

    base_url: https://ark.cn-beijing.volces.com/api/v3  (or https://ark.ap-southeast.bytepluses.com/api/v3)
    """
    type_name = "ark"
    roles = ("video",)
    default_caps = Capabilities(modes=["text", "first_frame", "first_last", "reference"], max_refs=4,
                                durations=[5.0, 10.0], resolutions=["480p", "720p", "1080p"])

    def _h(self):
        return {"Authorization": f"Bearer {self.config.get('api_key', '')}"}

    def video(self, req: VideoRequest):
        base = self.config.get("base_url", "https://ark.cn-beijing.volces.com/api/v3").rstrip("/")
        flags = f" --duration {int(req.duration)} --ratio {req.aspect} --resolution {req.resolution}"
        if req.seed is not None:
            flags += f" --seed {req.seed}"
        if self.config.get("camerafixed") is not None:
            flags += f" --camerafixed {str(self.config['camerafixed']).lower()}"
        content = [{"type": "text", "text": req.prompt + flags}]
        if req.mode == "reference" and req.refs:
            content += [{"type": "image_url", "image_url": {"url": data_url(p)}, "role": "reference_image"}
                        for p in req.refs[: self.caps.max_refs]]
        else:
            if req.first_frame:
                content.append({"type": "image_url", "image_url": {"url": data_url(req.first_frame)}, "role": "first_frame"})
            if req.last_frame:
                content.append({"type": "image_url", "image_url": {"url": data_url(req.last_frame)}, "role": "last_frame"})
        job = http_json("POST", f"{base}/contents/generations/tasks", {"model": self.model, "content": content},
                        self._h(), timeout=120)
        tid = job.get("id")
        if not tid:
            raise AuteurError(f"Ark submit failed: {str(job)[:300]}")

        def check():
            s = http_json("GET", f"{base}/contents/generations/tasks/{tid}", headers=self._h())
            st = s.get("status")
            if st in ("failed", "cancelled", "expired"):
                raise AuteurError(f"Seedance task {st}: {s.get('error')}")
            return s if st == "succeeded" else None

        s = poll(check, every=8, timeout=self.timeout, what=f"Seedance {tid}")
        url = (s.get("content") or {}).get("video_url")
        if not url:
            raise AuteurError(f"Seedance returned no video_url: {str(s)[:300]}")
        return fetch_media(url, default_ext="mp4")


class MiniMaxProvider(Provider):
    """MiniMax: video (Hailuo) and speech (T2A). Keys are regional: api.minimax.io vs api.minimaxi.com."""
    type_name = "minimax"
    roles = ("video", "tts")
    default_caps = Capabilities(modes=["text", "first_frame", "first_last"], durations=[6.0, 10.0],
                                resolutions=["768p", "1080p"], prompt_char_limit=2000)

    def _base(self):
        return self.config.get("base_url", "https://api.minimax.io").rstrip("/")

    def _h(self):
        return {"Authorization": f"Bearer {self.config.get('api_key', '')}"}

    def video(self, req: VideoRequest):
        body = {"model": self.model, "prompt": req.prompt, "duration": int(req.duration),
                "resolution": self.config.get("resolution", req.resolution.upper()),
                **(self.config.get("extra") or {})}
        if req.first_frame:
            body["first_frame_image"] = data_url(req.first_frame)
        if req.last_frame:
            body["last_frame_image"] = data_url(req.last_frame)
        job = http_json("POST", f"{self._base()}/v1/video_generation", body, self._h(), timeout=120)
        tid = job.get("task_id")
        if not tid:
            raise AuteurError(f"MiniMax submit failed: {str(job)[:300]}")

        def check():
            s = http_json("GET", f"{self._base()}/v1/query/video_generation?task_id={tid}", headers=self._h())
            st = s.get("status")
            if st in ("Fail", "Failed"):
                raise AuteurError(f"MiniMax task failed: {str(s)[:300]}")
            return s if st == "Success" else None

        s = poll(check, every=10, timeout=self.timeout, what=f"MiniMax {tid}")
        f = http_json("GET", f"{self._base()}/v1/files/retrieve?file_id={s['file_id']}", headers=self._h())
        return fetch_media(f["file"]["download_url"], default_ext="mp4")

    def tts(self, text, voice, voice_bible=""):
        body = {"model": self.model or "speech-02-hd", "text": text, "stream": False,
                "voice_setting": {"voice_id": voice or self.config.get("voice", "English_expressive_narrator")},
                "audio_setting": {"format": "mp3", "sample_rate": 32000}}
        r = http_json("POST", f"{self._base()}/v1/t2a_v2", body, self._h(), timeout=120)
        hexaudio = (r.get("data") or {}).get("audio")
        if not hexaudio:
            raise AuteurError(f"MiniMax TTS returned no audio: {str(r)[:300]}")
        return Media(bytes.fromhex(hexaudio), "mp3")


class ElevenLabsProvider(Provider):
    """ElevenLabs TTS: the standard way to LOCK one voice per character across a whole film."""
    type_name = "elevenlabs"
    roles = ("tts",)
    default_caps = Capabilities(price_per_1k_chars=0.18)

    def _h(self):
        return {"xi-api-key": self.config.get("api_key", "")}

    def tts(self, text, voice, voice_bible=""):
        if not voice:
            raise AuteurError("ElevenLabs needs a voice id: set characters[].voice.ids.<profile>")
        model = self.model or "eleven_multilingual_v2"
        body = {"text": text, "model_id": model, **(self.config.get("extra") or {})}
        data = http_bytes(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
                          self._h(), self.timeout, "POST", body)
        return Media(data, "mp3")

    def test(self):
        r = http_json("GET", "https://api.elevenlabs.io/v1/voices", headers=self._h(), timeout=30)
        return f"ok ({len(r.get('voices', []))} voices)"
