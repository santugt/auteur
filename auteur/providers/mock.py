"""Offline provider for every role. Produces REAL media (PIL images, ffmpeg video, audio)
so the whole pipeline can be run, tested and demoed with zero API keys and zero cost.

The mock LLM understands the writer's task tags ("TASK: <name>") and returns valid,
deterministic JSON for each stage.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import shutil
import struct
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ..util import ffmpeg
from .base import Capabilities, ImageRequest, Media, Provider, VideoRequest

ASPECT_PX = {"16:9": (640, 360), "9:16": (360, 640), "1:1": (480, 480), "2.39:1": (768, 320), "4:5": (432, 540)}


def _seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


class MockProvider(Provider):
    type_name = "mock"
    roles = ("llm", "vlm", "image", "video", "tts", "lipsync")
    default_caps = Capabilities(
        modes=["text", "first_frame", "first_last", "reference"], max_refs=4,
        durations=[3.0, 4.0, 5.0, 6.0, 8.0, 10.0], native_audio=False, vision=True,
        prompt_char_limit=None,
    )

    # ---------- LLM ----------
    def complete(self, prompt, system="", images=None, json_mode=False, max_tokens=16000):
        m = re.search(r"TASK:\s*([a-z_]+)", system + "\n" + prompt)
        task = m.group(1) if m else "chat"
        fn = getattr(self, f"_task_{task}", None)
        if fn is None:
            return "Mock reply: " + prompt[:200]
        out = fn(prompt, images or [])
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)

    def _field(self, prompt, name, default=""):
        m = re.search(rf"^{name}:\s*(.+)$", prompt, re.M)
        return m.group(1).strip() if m else default

    def _task_treatment(self, prompt, images):
        idea = self._field(prompt, "IDEA", "A lantern keeper must relight the last lighthouse.")
        return ("# Treatment\n\n"
                f"Premise: {idea}\n\n"
                "Act 1: Mara, the lantern keeper, finds the great lamp dark and the harbour blind.\n"
                "Act 2: Her brother Ivo, a smuggler who wanted it dark, confronts her on the stairs.\n"
                "Act 3: Together they carry the last flame up; the ships turn for home.\n")

    def _task_bible(self, prompt, images):
        return {
            "characters": [
                {"name": "Mara", "role": "lead", "description": "lantern keeper, 34, stubborn and kind",
                 "stages": [{"id": "default", "age": "34", "look": "weathered face, dark braid, grey eyes",
                             "wardrobe": "oilskin coat, brass keys on a cord", "marks": "burn scar on left hand"}],
                 "voice": {"bible": "female, mid-30s, low warm alto, unhurried, faint northern accent"}},
                {"name": "Ivo", "role": "antagonist", "aliases": ["the smuggler"],
                 "description": "Mara's younger brother, 29, restless",
                 "stages": [{"id": "default", "age": "29", "look": "thin, stubble, sharp cheekbones",
                             "wardrobe": "black wool coat, red scarf", "marks": ""}],
                 "voice": {"bible": "male, late 20s, light tenor, quick clipped delivery"}},
            ],
            "locations": [
                {"name": "Lamp Room", "description": "glass lantern room atop the lighthouse, giant lens",
                 "lighting": "cold moonlight, later warm flame", "time_of_day": "night"},
                {"name": "Spiral Stairs", "description": "narrow iron spiral staircase, salt-stained walls",
                 "lighting": "single oil lamp", "time_of_day": "night"},
            ],
            "props": [{"name": "Oil Lamp", "description": "small brass hand lamp with a glass chimney",
                       "states": []}],
        }

    def _task_scenes(self, prompt, images):
        return {"scenes": [
            {"title": "The dark lamp", "location": "Lamp Room", "time_of_day": "night", "characters": ["Mara"],
             "summary": "Mara finds the great lamp dead.",
             "text": "INT. LAMP ROOM - NIGHT\nMara climbs in, breathless. The lens is dark.\n"
                     "MARA: Twelve years I kept you burning.\nShe lights her small oil lamp."},
            {"title": "The stairs", "location": "Spiral Stairs", "time_of_day": "night",
             "characters": ["Mara", "Ivo"], "summary": "Ivo blocks her way down.",
             "text": "INT. SPIRAL STAIRS - NIGHT\nIvo waits below, scarf red in the lamplight.\n"
                     "IVO: Let it stay dark, Mara. Just tonight.\n"
                     "MARA: Ten years you've been gone and this is what you ask?"},
            {"title": "The flame", "location": "Lamp Room", "time_of_day": "night",
             "characters": ["Mara", "Ivo"], "summary": "Together they relight the lens.",
             "text": "INT. LAMP ROOM - NIGHT\nIvo holds the lens steady. Mara touches the flame to the wick.\n"
                     "IVO: Go on, then.\nLight floods the sea."},
        ]}

    def _task_facts(self, prompt, images):
        facts = []
        for m in re.finditer(r"(?i)\b(twelve|ten|sixteen|\d+)\s+years\b", prompt):
            facts.append({"subject": "Mara's years at the lighthouse / Ivo's absence",
                          "key": "years_keeping_lamp" if "kept" in prompt[m.start() - 60:m.end() + 40] else "years_ivo_gone",
                          "value": m.group(1).lower(), "quote": prompt[max(0, m.start() - 40):m.end() + 20].strip()})
        for m in re.finditer(r"(?im)^([A-Z][A-Z]+):", prompt):
            facts.append({"subject": m.group(1).title(), "key": "speaks", "value": "yes", "quote": m.group(0)})
        return {"facts": facts}

    def _task_shots(self, prompt, images):
        scene_id = self._field(prompt, "SCENE_ID", "scene_x")
        chars = [c.strip() for c in self._field(prompt, "CHARACTER_IDS", "").split(",") if c.strip()]
        loc = self._field(prompt, "LOCATION_ID", "") or None
        scene_text = prompt.split("SCENE TEXT:", 1)[-1].split("Break this scene", 1)[0]
        lines = re.findall(r"(?m)^([A-Z][A-Z]+):\s*(.+)$", scene_text)
        beat_ids = re.findall(r"(?m)^- (\w+):", prompt.split("STORY BEATS", 1)[-1]) if "STORY BEATS" in prompt else []
        shots = [{"framing": "wide", "movement": "slow_push_in", "duration": 5, "characters": chars,
                  "location": loc, "action": "Establish the space; the main character enters from frame left.",
                  "beats": [{"t": "0-2", "do": "the space is still, wind moves the dust"},
                            {"t": "2-5", "do": "the character steps in from frame left and stops at centre"}],
                  "composition": "subject on the left third, window light on the right",
                  "screen_direction": "enters from frame left, moves right",
                  "sound": "wind against glass", "dialogue": [],
                  "beat": beat_ids[0] if beat_ids else None, "kind": "establishing"}]
        for i, (who, line) in enumerate(lines[:3]):
            speaker = next((c for c in chars if who.lower() in c), chars[0] if chars else None)
            shots.append({"framing": "medium_close", "movement": "static", "duration": 4,
                          "characters": [speaker] if speaker else [], "location": loc,
                          "camera_parent": 0,
                          "action": f"{who.title()} speaks, holding still.",
                          "beats": [{"t": "0-4", "do": f"{who.title()} delivers the line, eyes on the other"}],
                          "composition": "face on the right third, background soft",
                          "sound": "room tone", "dialogue": [{"speaker": speaker, "line": line, "on_screen": True}],
                          "beat": beat_ids[min(i + 1, len(beat_ids) - 1)] if beat_ids else None, "kind": "dialogue"})
        seen = {sh.get("beat") for sh in shots}
        for b in beat_ids:
            if b not in seen:
                shots.append({"framing": "medium", "movement": "static", "duration": 3, "characters": chars,
                              "location": loc, "action": f"Both of them in frame: {b}.", "kind": "drama",
                              "beats": [{"t": "0-3", "do": b}], "sound": "room tone", "dialogue": [], "beat": b})
        return {"scene": scene_id, "shots": shots}

    def _task_judge(self, prompt, images):
        # pick the sharpest candidate: what a picky human would do with these mocks
        best, best_score = 0, -1.0
        for i, p in enumerate(images):
            try:
                im = Image.open(p).convert("L").filter(ImageFilter.FIND_EDGES)
                score = float(np.asarray(im, dtype=np.float32).mean())
            except Exception:
                score = 0
            if score > best_score:
                best, best_score = i, score
        return {"best": best, "scores": [], "reason": "mock judge: highest edge energy"}

    def _task_staging(self, prompt, images):
        ids = re.findall(r"\b(char_[a-z0-9_]+)", prompt.split("ENTITY IDS:", 1)[-1])
        ids = list(dict.fromkeys(ids))[:2] or ["char_a", "char_b"]
        a, b = (ids + ids)[:2]
        return {"beats": [{"id": "meet", "what": "they face each other", "cause": None},
                          {"id": "turn", "what": "one of them makes a choice", "cause": "meet"}],
                "staging": {"axis": [a, b], "side": "left", "sun": 260,
                            "beats": {"meet": {a: {"at": [-3, 0], "facing": b}, b: {"at": [3, 0], "facing": a}},
                                      "turn": {a: {"at": [-2, 0], "facing": b}, b: {"at": [2, 0], "facing": a}}}}}

    def _task_review(self, prompt, images):
        return {"verdict": "pass", "score": 4, "summary": "mock review: no real judgement", "issues": []}

    def _task_analyze(self, prompt, images):
        return {"shots": [{"description": f"reference frame {i}", "framing": "medium"} for i in range(len(images))]}

    # ---------- image ----------
    def image(self, req: ImageRequest):
        w, h = ASPECT_PX.get(req.aspect, (640, 360))
        out = []
        for i in range(max(1, req.n)):
            s = _seed(req.prompt, req.seed, i)
            img = self._paint(req.prompt, w, h, s, req.refs)
            buf = io.BytesIO()
            img.save(buf, "PNG")
            out.append(Media(buf.getvalue(), "png", {"seed": s}))
        return out

    def _paint(self, prompt, w, h, s, refs):
        top = ((s >> 0) % 140 + 40, (s >> 8) % 140 + 40, (s >> 16) % 160 + 60)
        bot = (top[2] // 3, top[0] // 3, top[1] // 2)
        img = Image.new("RGB", (w, h))
        px = img.load()
        for y in range(h):
            t = y / max(1, h - 1)
            c = tuple(int(top[k] * (1 - t) + bot[k] * t) for k in range(3))
            for x in range(w):
                px[x, y] = c
        d = ImageDraw.Draw(img)
        if refs:  # carry the reference's dominant colour: a stand-in for identity transfer
            try:
                r = Image.open(refs[0]).convert("RGB").resize((1, 1)).getpixel((0, 0))
                d.ellipse([w * 0.35, h * 0.25, w * 0.65, h * 0.9], fill=r, outline=(255, 255, 255))
            except Exception:
                pass
        for k in range(3 + s % 4):
            x0 = (s * (k + 3)) % w
            y0 = (s * (k + 7)) % h
            d.rectangle([x0, y0, x0 + w // 8, y0 + h // 6], outline=(240, 230, 200), width=2)
        words = re.sub(r"\s+", " ", prompt)[:90]
        d.rectangle([0, h - 26, w, h], fill=(0, 0, 0))
        d.text((6, h - 20), words, fill=(255, 255, 255))
        return img

    # ---------- video ----------
    def video(self, req: VideoRequest):
        w, h = ASPECT_PX.get(req.aspect, (640, 360))
        dur = max(1.0, float(req.duration))
        tmp = Path(tempfile.mkdtemp(prefix="auteur_mock_"))
        try:
            first = req.first_frame
            if not first:
                first = tmp / "first.png"
                self._paint(req.prompt, w, h, _seed(req.prompt, req.seed), req.refs).save(first)
            out = tmp / "out.mp4"
            fps = 24
            frames = int(dur * fps)
            zoom = "min(zoom+0.0015,1.25)" if "push" in req.prompt.lower() or "dolly" in req.prompt.lower() else "1.0+0.0004*on"
            vf = (f"scale={w * 2}:{h * 2},zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                  f":d={frames}:s={w}x{h}:fps={fps},format=yuv420p")
            args = ["-loop", "1", "-i", str(first)]
            if req.last_frame:
                args += ["-loop", "1", "-i", str(req.last_frame)]
                fade_at = max(0.1, dur * 0.6)
                vf = (f"[0:v]{vf}[a];[1:v]scale={w}:{h},fps={fps},format=yuv420p[b];"
                      f"[a][b]xfade=transition=fade:duration={dur * 0.4:.2f}:offset={fade_at:.2f},trim=duration={dur}")
                args += ["-filter_complex", vf]
            else:
                args += ["-vf", vf]
            args += ["-t", f"{dur}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out)]
            ffmpeg(*args)
            return Media(out.read_bytes(), "mp4", {"mock": True})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ---------- tts ----------
    def tts(self, text, voice, voice_bible=""):
        espeak = shutil.which("espeak-ng") or shutil.which("espeak")
        if espeak:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                path = f.name
            try:
                subprocess.run([espeak, "-w", path, text], check=True, capture_output=True, timeout=60)
                return Media(Path(path).read_bytes(), "wav", {"engine": "espeak"})
            finally:
                Path(path).unlink(missing_ok=True)
        # deterministic "voice": a pitch per voice id, length ~ reading speed
        dur = max(0.8, len(text.split()) * 0.36)
        pitch = 140 + _seed(voice or voice_bible or "v") % 120
        rate = 22050
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            frames = bytearray()
            for i in range(int(dur * rate)):
                t = i / rate
                env = 0.5 * (1 + math.sin(2 * math.pi * 3.0 * t))  # syllable-ish envelope
                v = int(6000 * env * math.sin(2 * math.pi * pitch * t))
                frames += struct.pack("<h", v)
            w.writeframes(bytes(frames))
        return Media(buf.getvalue(), "wav", {"engine": "mock-tone", "pitch": pitch})

    def lipsync(self, video, audio):
        return Media(Path(video).read_bytes(), "mp4", {"mock": True, "note": "mock lipsync passes video through"})

    def test(self):
        return "ok (offline mock: real media, no network, no cost)"
