# Auteur

**An open-source AI film studio that keeps characters, locations and voices consistent, works with any
video model or LLM, and is built to be directed by Claude.**

You write an idea. Auteur turns it into a treatment, a story bible, scenes and a shot list; checks the
story for continuity errors; lints every shot prompt against the known ways video models fail; makes
character sheets and keyframes; renders each shot with the model you choose; checks every take; voices
each character with one locked voice; and cuts the film with subtitles, music ducking and an EDL.
Every paid step stops at a gate you approve, with a cost estimate first.

```bash
pip install -e .                 # Python 3.10+, ffmpeg on PATH
auteur init my-film --title "The Last Lamp" && cd my-film
auteur run "A lighthouse keeper must relight the last lamp while her brother wants it dark" --yes
# ~20 s with the free offline mock models -> renders/cut.mp4 + cut.srt + cut.edl
auteur studio                    # web board at http://127.0.0.1:8765
```

## Why it is consistent

| Problem in AI films | What Auteur does |
|---|---|
| Faces change between shots | Character sheets per **stage** (age/look); every shot starts from a keyframe built from those refs, never from text alone |
| Locations change | Location plates reused in every shot there; reverse angles reuse the parent shot's frame (camera tree) |
| Voices change | One `voice.bible` + one locked voice id per character per TTS model; narration never goes to a face |
| Story facts drift ("12 vs 16 years ago", Talu/Taru) | `auteur check`: number-fact conflicts, name drift, cast and reference checks, optional LLM fact ledger |
| Scenes that don't make sense | `auteur story`: every scene is a chain of **beats** (cause -> effect, visible state changes); every beat must be seen, effects never before causes, a shot of both sides before cutting to singles, every arrow released lands on screen. `auteur sense` asks an LLM whether a first-time viewer follows it |
| Distance and direction drift ("no connection") | **Staging**: a blocking map in metres per scene (axis of action, positions per beat, sun, landmarks). Each shot's camera is placed on the right side of the line and the prompt gets computed geometry: who is frame left/right, how far apart, who they face, what is behind them. Cut lint catches 180-degree jumps and side swaps |
| Action that floats or freezes | Action shots 2-4 s, motion from frame one at full speed, cut on the action, background always fighting (no spectators); QC flags frozen action and travel shots that do not travel |
| Prompts that models get wrong | `auteur lint`: 29 prompt and cut rules plus 8 story rules from field failure tables (one action per shot, frame-left/right, no on-screen text, line length vs duration, mode support, prompt limits...) |
| Morphing between keyframes | `auteur risk`: transition risk from saliency, exposure and layout; add a bridge shot when it is high |
| Bad takes slip into the cut | `auteur qc`: duration, hidden cuts, drift from the keyframe, colour drift, frozen motion |
| Surprise bills | Estimate per shot from each model's prices; budget and per-gate limits enforced before every paid call; cached takes never re-billed |

## Any model

Roles: `llm`, `vlm`, `image`, `video`, `tts`, `lipsync`. Assign any profile to any role:
`auteur use video kling_fal`. Adapters:

- **Claude** (official SDK), **OpenAI-compatible** (GPT, Sora, gpt-image, TTS, and Ollama / LM Studio / vLLM / OpenRouter), **Gemini** (text, Nano Banana images, Veo)
- **fal.ai** and **Replicate** (Kling, Seedance, Veo, Hailuo, Wan, LTX, Flux ... with a param map)
- **Ark Seedance**, **MiniMax** (Hailuo video, speech), **ElevenLabs**
- **ComfyUI**: any local workflow (Wan, LTX, Hunyuan, Flux, PuLID) with `{{placeholders}}`
- **http**: any other API in YAML only (submit, poll, result path)
- **mock**: free, offline, for testing a plan

See [examples/providers.example.yaml](examples/providers.example.yaml) for 18 ready profiles. Keys are
always `${ENV_VAR}` references; nothing secret is written to the project.

## Directed by Claude

- **MCP server:** `claude mcp add auteur -- auteur mcp --project /path/to/my-film` gives Claude 22 tools
  (status, write, check, lint, prompt, estimate, sheets, keyframes, render, qc, voice, assemble, analyze, run...).
  The agent cannot approve spending unless you start the server with `AUTEUR_MCP_ALLOW_APPROVE=1`.
- **Claude Code skill:** copy `skills/auteur/` to `~/.claude/skills/`.
- **Claude as the writer/judge:** `auteur use llm claude` and `auteur use vlm claude` (Claude Opus 5.5 via the
  official `anthropic` SDK, with server-side refusal fallback on by default; set `fallbacks: off` in the profile to disable).

## Commands

```
auteur init | providers list/test/show | use <role> <profile>
auteur write treatment "<idea>" | bible | scenes | shots [scene] | import script.fountain
auteur check [--llm] | story | sense | lint | stage <shot> | prompt <shot> | estimate
auteur write staging [scene]                            # beats + blocking map (before shots)
auteur review [--cut]                                   # VLM reads the storyboard / the cut as a viewer
auteur approve plan|keyframes|video|voice [--limit USD] | revoke <gate>
auteur sheets | pick <char_/loc_/shot_ id> <take> [--end] | keyframes [--end] | risk
auteur render [--takes N] [--final] | qc | select <shot> <take>
auteur voice [--lipsync] | assemble [--final] [--music file] [--burn-subs]
auteur analyze film.mp4 | import-videomd VIDEO.md       # reverse-engineer a reference film
auteur status | run "<idea>" [--until stage] | studio | mcp
```

## Project layout

```
film.yaml                 title, style_lock, palette, budget, provider per role, audio settings
bible/characters/*.yaml   stages, voice bible, locked voice ids, approved refs
bible/locations/*.yaml    lighting, plates      bible/props/*.yaml   states per scene
script/scenes/*.yaml      screenplay text per scene, extracted facts
shots/*.yaml              intent: framing, angle, move, beats, dialogue, keyframe, selected take
takes/*.yaml              immutable results: model, prompt, request hash, cost, QC
approvals.yaml            gates     ledger.jsonl   every call and its cost
renders/                  cut.mp4, cut.srt, cut.edl, timeline.yaml
```

Everything is plain YAML, so you (or Claude) can edit any file by hand and re-run a stage.

## Built from

Ideas from 17 open-source projects (ViMax, Toonflow, OpenMovie, keyframe-video-skill, ai-video-low-reroll,
FrameBridge, framewise, rea-video and others). What each contributed and what none of them had:
[docs/ANALYSIS.md](docs/ANALYSIS.md). No code was copied from AGPL projects.

## Status

Working end to end with mock models; real adapters are written against each vendor's public API but
need your keys to test. Plan, checklist and handoff notes for contributors: [PLAN.md](PLAN.md).

MIT licence.
