"""Assembly: selected takes -> conformed clips -> one cut, with dialogue, music ducking,
loudness normalisation, sidecar SRT (from the SCRIPT, never from the model), CMX3600 EDL
and timeline.yaml. Everything is ffmpeg; nothing leaves the machine.
"""
from __future__ import annotations

import shutil
from pathlib import Path

from .project import Project
from .util import AuteurError, ffmpeg, has_audio, media_duration, write_yaml

RES = {"16:9": {"480p": (854, 480), "720p": (1280, 720), "1080p": (1920, 1080)},
       "9:16": {"480p": (480, 854), "720p": (720, 1280), "1080p": (1080, 1920)},
       "1:1": {"480p": (480, 480), "720p": (720, 720), "1080p": (1080, 1080)},
       "2.39:1": {"480p": (1148, 480), "720p": (1720, 720), "1080p": (1920, 804)},
       "4:5": {"480p": (480, 600), "720p": (720, 900), "1080p": (1080, 1350)}}


def _ts(t: float, sep=",") -> str:
    h, rem = divmod(max(t, 0.0), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d}{sep}{int(round((s - int(s)) * 1000)) % 1000:03d}"


def _tc(t: float, fps: int) -> str:
    f = int(round(t * fps))
    return f"{f // (3600 * fps):02d}:{f // (60 * fps) % 60:02d}:{f // fps % 60:02d}:{f % fps:02d}"


def build_timeline(proj: Project) -> list[dict]:
    tl, t = [], 0.0
    for sh in proj.list("shot"):
        if not sh.get("selected_take"):
            continue
        take = proj.get("take", sh["selected_take"])
        m = (take.get("qc") or {}).get("metrics", {})
        src_dur = m.get("duration") or media_duration(proj.path(take["object"]))
        inp = (1 / proj.film["fps"]) if m.get("drop_first_frame") else 0.0
        cuts = m.get("internal_cuts") or []
        if cuts:   # keep the longest clean segment
            bounds = [0.0] + cuts + [src_dur]
            segs = sorted(zip(bounds, bounds[1:]), key=lambda ab: ab[1] - ab[0], reverse=True)
            inp, end = segs[0]
            src_dur = end
        dur = min(float(sh.get("duration") or 5), max(0.5, src_dur - inp))
        tl.append({"shot": sh["id"], "take": take["id"], "file": take["object"], "in": round(inp, 3),
                   "duration": round(dur, 3), "start": round(t, 3), "hold": round(max(0.0, float(sh.get("duration") or 5) - dur), 3)})
        t += dur + tl[-1]["hold"]
    return tl


def assemble(proj: Project, out_name: str = "cut", final: bool = False, burn_subs: bool = False,
             music: str | None = None, native_audio_gain: float = 1.0) -> dict:
    film = proj.film
    tl = build_timeline(proj)
    if not tl:
        raise AuteurError("nothing to assemble: no shot has a selected take (run `auteur render`)")
    res = film["final_resolution"] if final else film["draft_resolution"]
    w, h = RES.get(film["aspect"], RES["16:9"]).get(res, (1280, 720))
    fps = int(film["fps"])
    work = proj.tmp_dir() / f"assemble_{out_name}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    use_native = bool(film.get("audio", {}).get("use_native_audio"))
    shots_by_id = {x["id"]: x for x in proj.list("shot")}

    # 1. conform every clip: same size, fps, codec, stereo audio track, exact length (hold last frame if short)
    clips = []
    for i, e in enumerate(tl):
        src = proj.path(e["file"])
        total = e["duration"] + e["hold"]
        dst = work / f"c_{i:04d}.mp4"
        vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}"
              + (f",tpad=stop_mode=clone:stop_duration={e['hold']}" if e["hold"] > 0 else "") + ",format=yuv420p")
        args = ["-ss", f"{e['in']}", "-t", f"{e['duration']}", "-i", str(src)]
        policy = film.get("audio", {}).get("native_policy", "all")
        sh_e = shots_by_id.get(e["shot"], {})
        keep = policy == "all" or (policy == "dialogue_only" and sh_e.get("dialogue"))
        if use_native and keep and has_audio(src):
            af = f"volume={native_audio_gain},apad,atrim=0:{total},aresample=48000"
            args += ["-filter_complex", f"[0:v]{vf}[v];[0:a]{af}[a]", "-map", "[v]", "-map", "[a]"]
        else:
            args += ["-f", "lavfi", "-t", f"{total}", "-i", "anullsrc=r=48000:cl=stereo",
                     "-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "1:a"]
        args += ["-t", f"{total}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18" if final else "23",
                 "-c:a", "aac", "-ar", "48000", "-ac", "2", str(dst)]
        ffmpeg(*args)
        clips.append(dst)
    listf = work / "list.txt"
    listf.write_text("".join(f"file '{c.name}'\n" for c in clips))
    picture = work / "picture.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(listf), "-c", "copy", str(picture))
    total_dur = sum(e["duration"] + e["hold"] for e in tl)

    # 2. dialogue / narration from TTS takes, placed at shot start + 0.25 s
    starts = {e["shot"]: e["start"] for e in tl}
    lines, subs = [], []
    for sh in proj.list("shot"):
        if sh["id"] not in starts:
            continue
        t0 = starts[sh["id"]] + 0.25
        for at in sorted(proj.takes_for(sh["id"], "audio"), key=lambda t: t.get("role", "")):
            lines.append((t0, proj.path(at["object"])))
            d = media_duration(proj.path(at["object"]))
            subs.append((t0, t0 + d, at.get("prompt", "")))
            t0 += d + 0.2
        if not proj.takes_for(sh["id"], "audio"):
            for d in sh.get("dialogue") or []:   # native-audio lines still get subtitles from the script
                if d.get("line"):
                    n = len(d["line"].split()) / 2.6
                    subs.append((t0, t0 + n, d["line"]))
                    t0 += n + 0.2

    # 3. mix: picture audio + dialogue + music (ducked under dialogue) -> loudnorm
    inputs = ["-i", str(picture)]
    filt, mix = [], ["[0:a]"]
    for k, (t, p) in enumerate(lines):
        inputs += ["-i", str(p)]
        ms = int(t * 1000)
        filt.append(f"[{k + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[d{k}]")
    if lines:
        filt.append("".join(f"[d{k}]" for k in range(len(lines))) + f"amix=inputs={len(lines)}:normalize=0[dlg]")
        mix.append("[dlg]")
    music = music or film.get("audio", {}).get("music")
    if music:
        mpath = proj.path(music)
        if not mpath or not mpath.exists():
            raise AuteurError(f"music file not found: {music}")
        inputs += ["-stream_loop", "-1", "-i", str(mpath)]
        mi = len(lines) + 1
        mvol = 10 ** (float(film.get("audio", {}).get("music_db", -14.0)) / 20)
        filt.append(f"[{mi}:a]aresample=48000,aformat=channel_layouts=stereo,volume={mvol:.3f},atrim=0:{total_dur}[mus]")
        if lines:
            filt.append("[dlg]asplit=2[dlg1][dlgsc]")
            mix[-1] = "[dlg1]"
            filt.append("[mus][dlgsc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]")
            mix.append("[duck]")
        else:
            mix.append("[mus]")
    amb = film.get("audio", {}).get("ambience")
    if amb:
        apath = proj.path(amb)
        if not apath or not apath.exists():
            raise AuteurError(f"ambience file not found: {amb}")
        ai = inputs.count("-i")
        inputs += ["-stream_loop", "-1", "-i", str(apath)]
        avol = 10 ** (float(film.get("audio", {}).get("ambience_db", -20.0)) / 20)
        filt.append(f"[{ai}:a]aresample=48000,aformat=channel_layouts=stereo,volume={avol:.3f},atrim=0:{total_dur}[amb]")
        mix.append("[amb]")
    lufs = film.get("audio", {}).get("loudness_lufs", -16.0)
    filt.append("".join(mix) + f"amix=inputs={len(mix)}:normalize=0,loudnorm=I={lufs}:TP=-1.5:LRA=11[aout]")
    out_dir = proj.root / "renders"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{out_name}.mp4"

    srt = out_dir / f"{out_name}.srt"
    srt.write_text("".join(f"{i + 1}\n{_ts(a)} --> {_ts(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(subs)), encoding="utf-8")
    vmap = "0:v"
    if burn_subs and subs and film.get("subtitles", True):
        filt.append(f"[0:v]subtitles={srt.as_posix()}:force_style='FontSize=20,Outline=2'[vout]")
        vmap = "[vout]"
    ffmpeg(*inputs, "-filter_complex", ";".join(filt), "-map", vmap, "-map", "[aout]",
           "-c:v", "copy" if vmap == "0:v" else "libx264", "-c:a", "aac", "-b:a", "192k", "-t", f"{total_dur}",
           "-movflags", "+faststart", str(out))

    # 4. EDL + timeline
    edl = out_dir / f"{out_name}.edl"
    rows = [f"TITLE: {film['title']}", "FCM: NON-DROP FRAME", ""]
    for i, e in enumerate(tl):
        a, b = e["in"], e["in"] + e["duration"]
        rows.append(f"{i + 1:03d}  {e['shot'][:8].upper():8s} V     C        {_tc(a, fps)} {_tc(b, fps)} "
                    f"{_tc(e['start'], fps)} {_tc(e['start'] + e['duration'], fps)}")
        rows.append(f"* FROM CLIP NAME: {e['shot']} ({e['take']})")
    edl.write_text("\n".join(rows) + "\n")
    write_yaml(proj.root / "timeline.yaml", {"resolution": f"{w}x{h}", "fps": fps, "duration": round(total_dur, 3),
                                              "entries": tl})
    proj.log("assemble", out=str(out.relative_to(proj.root)), duration=round(total_dur, 2), shots=len(tl))
    shutil.rmtree(work, ignore_errors=True)
    return {"video": str(out), "srt": str(srt), "edl": str(edl), "duration": round(total_dur, 2), "shots": len(tl),
            "resolution": f"{w}x{h}"}
