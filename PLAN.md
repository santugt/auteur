# Auteur: master plan and handoff

> **If you are a new Claude session or account continuing this work:** read this whole file, then
> `docs/ANALYSIS.md`, then `git log`. Do the first unchecked item in "Build checklist", tick it, commit,
> and push after every item, so the next session can resume from there. Don't rewrite finished modules.
> Keep each commit small: one checklist item per commit.

## Goal (in the user's words, cleaned up)

Build an open-source AI filmmaking tool that is **better than all of these combined**: LibTV, Keyframe
agents, ViMax, Toonflow, OpenMovie, OpenMontage, capsule-cinema/rea-video and the others below. It must:

1. **Connect to any video model and any LLM**: OpenAI-compatible, Claude, Gemini/Veo, fal, Replicate,
   ComfyUI (local), Seedance (Ark), MiniMax/Hailuo, ElevenLabs, plus a generic HTTP template for any future API.
2. **Orchestrate with Claude**: an MCP server and a Claude Code skill, so Claude (or any MCP agent) drives the
   pipeline. A CLI and a local web studio let a person drive it too.
3. **Keep full consistency of characters, locations and voices** across a feature-length film.
   That was the user's original question about https://youtu.be/6pbhGtHRTwA (a 1 h 48 min AI fantasy film).
4. Live on GitHub so several sessions or accounts can keep working on it in turn.

## Source repos analysed (all cloned and read on 2026-12-19; findings in docs/ANALYSIS.md)

| Repo | Clone |
|---|---|
| https://github.com/HKUDS/ViMax | `git clone --depth 1 https://github.com/HKUDS/ViMax` |
| https://github.com/OpenMovieLabs/OpenMovie | `git clone --depth 1 https://github.com/OpenMovieLabs/OpenMovie` |
| https://github.com/HBAI-Ltd/Toonflow-app | `git clone --depth 1 https://github.com/HBAI-Ltd/Toonflow-app` |
| https://github.com/acesjohnny/keyframe-video-skill | `git clone --depth 1 https://github.com/acesjohnny/keyframe-video-skill` |
| https://github.com/ysyluminous/ai-video-low-reroll | `git clone --depth 1 https://github.com/ysyluminous/ai-video-low-reroll` |
| https://github.com/TRQNB/FrameBridge | `git clone --depth 1 https://github.com/TRQNB/FrameBridge` |
| https://github.com/Doryski/framewise | `git clone --depth 1 https://github.com/Doryski/framewise` |
| https://github.com/fansunqi/AKeyS | `git clone --depth 1 https://github.com/fansunqi/AKeyS` |
| https://github.com/JuneYaooo/rea-video | `git clone --depth 1 https://github.com/JuneYaooo/rea-video` |
| https://github.com/JuneYaooo/capsule-cinema | `git clone --depth 1 https://github.com/JuneYaooo/capsule-cinema` |
| https://github.com/OpenMontageInc/OpenMontage | AGPL: ideas only, **never copy code** |
| https://github.com/openfilm/openfilm | `git clone --depth 1 https://github.com/openfilm/openfilm` |
| https://github.com/AIDC-AI/Pixelle-Video | `git clone --depth 1 https://github.com/AIDC-AI/Pixelle-Video` |
| https://github.com/bo961386926/manga-studio | `git clone --depth 1 https://github.com/bo961386926/manga-studio` |
| https://github.com/iamaanahmad/agents-video-editing-skills | `git clone --depth 1 https://github.com/iamaanahmad/agents-video-editing-skills` |
| https://github.com/DenisHumen/cinema-skills | `git clone --depth 1 https://github.com/DenisHumen/cinema-skills` |
| https://github.com/Anil-matcha/Open-AI-Micro-Drama-Generator | `git clone --depth 1 https://github.com/Anil-matcha/Open-AI-Micro-Drama-Generator` |
| https://github.com/libtv-labs/libtv-skills | `git clone --depth 1 https://github.com/libtv-labs/libtv-skills` |

## Architecture (decided; keep it)

- **Python ≥3.10, small dependencies:** pyyaml, pillow, numpy. Optional: `anthropic` (Claude adapter, official SDK) and `mcp`.
  HTTP uses stdlib `urllib` (no requests/httpx). ffmpeg/ffprobe on PATH.
- **Project = plain YAML files** (OpenMovie style), so git, people and Claude can all edit it:
  `film.yaml`, `bible/{characters,locations,props}/*.yaml`, `script/scenes/*.yaml`, `shots/*.yaml`,
  `takes/*.yaml` (immutable outputs with request hash, provider, cost), `approvals.yaml` (gates),
  `ledger.jsonl` (append-only cost and provenance), `.auteur/objects/<sha>` (content-addressed media).
- **Providers by role:** llm, vlm, image, video, tts, lipsync. Each declares `Capabilities` (modes
  text/first_frame/first_last/reference, max_refs, durations, prompt_char_limit, native_audio, prices).
  Profiles live in `auteur.providers.yaml`; secrets are only `${ENV}` references.
- **Pipeline stages, cheapest first, with gates:**
  idea → treatment → bible → scenes → **continuity check** → shots (camera tree) → **compiled 7-part prompts**
  → **lint** → **estimate + approve (wallet gate)** → character sheets / location plates → keyframes
  (N candidates + VLM judge) → **transition risk** (first/last) → video takes (cached by request hash)
  → **QC** (in-clip cuts, first-frame match, brightness drift) → voices (locked per character) + lip-sync
  → **assemble** (trim, loudnorm, music ducking, SRT, EDL) → final.
- **Mock provider for every role** makes real media offline, so the whole pipeline is testable with no keys or cost.

## Build checklist (tick each item, commit and push after every one)

- [x] Analyse the 17 repos → `docs/ANALYSIS.md`
- [x] `auteur/util.py`: YAML I/O, hashing, ffmpeg, JSON extraction, env expansion
- [x] `auteur/schema.py`: entity defaults (film, character with stages and voice, location, prop, scene, shot, take)
- [x] `auteur/project.py`: project layout, object store, takes, ledger, gates
- [x] `auteur/providers/base.py`: Capabilities, requests, stdlib HTTP, polling, JSON path
- [x] `auteur/providers/mock.py`: offline LLM (task tags), PIL images, ffmpeg video, tone/espeak TTS
- [x] `auteur/providers/openai_compat.py`: chat, images, tts, Sora-style /videos
- [x] `auteur/providers/anthropic_provider.py`: official SDK, claude-opus-5-5, streaming, effort, refusal fallback
- [x] `auteur/providers/gemini.py`: Gemini text and vision, image (multi-reference), Veo (first/last/reference)
- [x] `auteur/providers/aggregators.py`: fal queue and Replicate, with a configurable param map
- [x] `auteur/providers/vendors.py`: Ark Seedance, MiniMax video and TTS, ElevenLabs
- [x] `auteur/providers/comfyui.py`: any workflow with `{{placeholders}}`
- [x] `auteur/providers/http_template.py`: any API by YAML (submit/poll/result_path)
- [x] `auteur/providers/__init__.py`: registry and profile loading
- [x] `auteur/writer.py`: treatment, bible, scenes, screenplay import, shot planning, VIDEO.md import
- [x] `auteur/continuity.py`: number-fact conflicts, LLM fact ledger, name drift, cast count, reference checks
- [x] `auteur/prompts.py`: keyframe prompt and 7-part video prompt, mode routing, references (camera tree)
- [x] `auteur/lint.py`: 25 rules from the field failure tables
- [x] `auteur/vision.py`: dHash, sharpness, exposure, saliency, transition risk, keyframes, scene cuts, contact sheet
- [x] `auteur/cost.py`: estimate per shot and film from Capabilities; budget guard (`ensure_budget`) used before every paid call
- [x] `auteur/generate.py`: character sheets and location plates; keyframes with N candidates + VLM judge
      (task `judge`); end frames; video takes (cache by request hash, store object, write take, log cost); retries
- [x] `auteur/qc.py`: per take: duration, in-clip cut detection (vision.scene_cuts), first-frame dHash vs keyframe,
      luma/temperature drift first→last, frozen-frame check; auto-select best take; colour-match suggestion
- [x] `auteur/audio.py`: dialogue TTS per character (locked voice id per TTS profile), on/off screen, loudnorm,
      optional lipsync; SRT from script lines (timing from shot positions)
- [x] `auteur/assemble.py`: timeline from selected takes (trim to shot duration, drop first sharp frame option),
      concat, dialogue + music (ducking) + native audio mix, -16 LUFS, burn-in or sidecar SRT, CMX3600 EDL, `timeline.yaml`
- [x] `auteur/analyze.py`: reference video → cuts + keyframes + contact sheet + optional VLM shot descriptions
      → shot skeleton (`writer.import_videomd_shots`); also import rea-video VIDEO.md
- [x] `auteur/pipeline.py`: `status()` (per-shot stage table), `next_actions()`, `run(until=...)` that stops at every gate
- [x] `auteur/cli.py`: `init, providers (list/test), write (treatment/bible/scenes/shots/import), check, prompt, lint,
      estimate, approve, sheets, keyframes, risk, render, qc, select, voice, assemble, analyze, status, run, studio, mcp`
- [x] `auteur/mcp_server.py`: MCP tools mirroring the CLI (use the installed `mcp` package; fall back to minimal stdio JSON-RPC)
- [x] `auteur/studio/`: stdlib http.server + one HTML page: bible, shot board (keyframe, takes, lint, risk, QC), approve buttons
- [x] `skills/auteur/SKILL.md`: Claude Code skill: workflow, gates ("approval does not widen"), commands
- [x] `examples/providers.example.yaml`: a profile for every adapter (Kling via fal, Seedance via Ark, Veo, Sora,
      Wan via ComfyUI, ElevenLabs, Claude, GPT, Gemini, Ollama, a Kling-direct http template)
- [x] `examples/lighthouse/`: demo idea; `auteur run` with mock providers produces a real mp4
- [x] `tests/`: pytest for continuity (including the real "12 vs 16 years" case), lint, prompts, risk, the mock end-to-end render
- [x] `pyproject.toml` (console script `auteur`, extras `[anthropic]`, `[mcp]`), MIT `LICENSE`, `README.md`
- [x] CI: `.github/workflows/ci.yml` running pytest with ffmpeg

## Rules for every session

- Never commit secrets. Keys only via `${ENV}` in provider profiles.
- Don't copy AGPL code (OpenMontage). The other repos are MIT/Apache: ideas reused, no code copied verbatim.
- Live APIs are untested from the build sandbox (no keys, restricted network). Say so in the README, and keep
  every adapter's request shape documented in its docstring so users can fix one quickly.
- After each checklist item: run `python -m pytest -q` (once tests exist), commit, `git push`.

## Next (v0.2), in order

- [ ] Live-test each real adapter with the user's keys (`auteur providers test <profile>`), fix request/response shapes; record what worked in docs/PROVIDERS.md (Vertex AI text/image/Veo: done 2026-12-19)
- [ ] Analyse the user's reference film clip (The Lost Ki..., 442 MB on their phone) with `auteur analyze` and rea-video; compare
- [ ] Finish pass: one grade (LUT), film grain and upscale over the whole cut (`auteur assemble --finish`)
- [ ] Music role (generated or library) with stems; SFX per shot from `sound`
- [ ] Voice cloning from `voice.sample` for audio-reference models; per-character loudness
- [ ] Studio: edit shot fields and dialogue inline; drag to reorder; compare takes side by side
- [ ] Long films: chapter/act level, character stage switching by scene, bible versioning

- [ ] Music role: one score per film (Lyria on Vertex or a file), duck native clip audio under it
- [ ] Prop sheets (chariots, weapons) so props stay consistent like characters
- [x] next_actions: skip the voice gate when native audio covers every line
- [x] Story logic (`auteur/story.py`): scene beats with cause -> effect and visible state changes; rules S01-S08
      (beat never shown, effect before cause, shot serving no beat, no shared two-shot before cutting to sides,
      action scene without blocking map, release without payoff, action clip > 4.5 s, spectators); `auteur sense`
      (LLM: does a first-time viewer understand it?), `auteur review [--cut]` (VLM on the storyboard / the cut)
- [x] Staging (`auteur/staging.py`): blocking map per scene in metres (axis of action, side, sun bearing,
      landmarks, positions per beat, riders `on:` vehicles); per-shot camera (auto on the right side of the line,
      `behind:<id>` for over-the-shoulder, or explicit); computed frame left/right, distance, facing, what is in
      the background and where the sun falls go into every keyframe and video prompt; `from_beat` for shots
      that show a change; `auteur stage <shot>`
- [x] Cut lint L26-L29 (180-degree axis jump, side swap, travel shot without end frame, static close action)
- [x] Action prompts: motion from frame one at full speed, cut on the action (no "everyone settles"),
      background always in motion, no spectators; QC raises motion threshold for action and checks travel
- [x] Sound policy: `audio.native_policy` all|dialogue_only|none, ambience bed, music level; no cheering
- [x] Pipeline: plans staging before shots; a storyboard review stage after keyframes stops on a low score
- [x] Re-shoot examples/kurukshetra with the new staging: v2 made, 59 s, 19 shots, $15.12 total
- [ ] Warn when native_policy is dialogue_only with no ambience (most shots would be silent)
- [ ] Assembly trim_in/trim_out per shot (today: shorten duration to cut a model's in-clip cut)
- [ ] End frames generated from the NEXT beat's staging (today: from the shot's beat text)

## Status log (append one line per session)

- 2026-12-19 session 1: analysis done, core modules (util → vision) written. Continuity verified on the real film transcript: catches "12 vs 16 years ago" and Talu/Taru/Tallu. Next: cost.py, then generate.py.
- 2026-12-19 session 1b: cost, generate, qc, audio, assemble, analyze, pipeline, cli, pyproject done. Mock end-to-end `auteur run` makes a 31 s cut with dialogue, SRT, EDL in ~20 s. Next: mcp_server.py, studio, skill, examples, tests, README, CI.
- 2026-12-19 session 1c: MCP server (self-contained stdio, 22 tools, approve only with AUTEUR_MCP_ALLOW_APPROVE=1), studio (web board), Claude Code skill, 18 example profiles, lighthouse example, 17 pytest tests passing, README, CI. Checklist v0.1 complete. GitHub push blocked (Claude GitHub App not installed on santugt/auteur); all commits are local until the user fixes access.
- 2026-12-19 session 1d: Vertex AI provider added and verified live (gemini-3.5-flash-lite, gemini-3.1-flash-image, veo-3.1-fast-generate-001): real script, sheets, keyframe and a Veo shot that passed QC, $0.72. Fixed Gemini maxOutputTokens and bare-list JSON replies. See docs/PROVIDERS.md. Next: render the rest of a short real film; test other vendors when keys arrive.
- 2026-12-19 session 1e: production test, 64 s Karna vs Arjuna scene on Vertex (examples/kurukshetra), $12.16. Consistent characters, exact native dialogue. Found: Veo adds music per clip, letterbox from 'widescreen', prop drift, voice gate shown for native audio. Added patient 429 retries and music in the negative prompt.
- 2026-12-19 session 1f: user said the Kurukshetra cut 'looks like comedy, no connection, distance'. Root causes: no story beats, no blocking map, arena of spectators, frozen action, no payoffs, cheering audio. Built story.py (S01-S08, sense, review), staging.py (metres, axis, side, sun, riders, from_beat), cut lint L26-L29, action prompts/QC, sound policy, review stage. examples/kurukshetra rewritten: 9 beats, 19 shots, 60 s, 0 errors. 27 tests pass. Next: re-shoot on approval.
- 2026-12-19 session 1g: v2 re-shoot on Vertex, $15.12 (images $1.92 incl. 1 plate + 38 keyframes/end frames, video $13.20 incl. 2 re-renders). Character sheets reused from v1. Storyboard: 2/19 keyframes broke the line (image model draws archers aiming frame right) -> fixed by mirroring; added `auteur flip`. QC caught 4 weak clips: 2 re-rendered, 1 trimmed (model cut at 2 s). Set native_policy all: dialogue_only without an ambience bed left most shots silent.
