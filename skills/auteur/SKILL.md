---
name: auteur
description: Direct an AI film with the Auteur tool - write, keep characters/locations/voices consistent, generate keyframes and video with any model, assemble the cut. Use when the user wants to make an AI film, short, ad or music video, or to reverse-engineer one.
---

# Auteur: directing an AI film

Auteur is a CLI + MCP server. A project is a folder of YAML (film.yaml, bible/, script/, shots/, takes/).
You are the director: you plan, check and decide; the models only render. Run `auteur status` first, always.

## The workflow (cheapest first; never skip a step to save time)

1. **Write**: `auteur write treatment "<idea>"` → `auteur write bible` → `auteur write scenes`
   (or `auteur write import script.fountain` for an existing screenplay).
2. **Lock the look**: set `style_lock` in film.yaml (one sentence, repeated in every prompt) and a palette.
3. **Bible**: every character gets stages (age/look), a `voice.bible` (age, sex, timbre, pitch, rate,
   accent, delivery) and later a locked voice id per TTS profile. Every location gets lighting.
4. **Check**: `auteur check` (add `--llm` for the fact ledger). Fix every error: number conflicts
   ("12 vs 16 years ago"), name drift (Talu/Taru), unused or missing cast. Story errors cost nothing now.
5. **Make it make sense, then direct it**: `auteur write staging` gives each scene its beats (what the
   audience must see, each caused by the one before, with visible state changes) and a blocking map in metres
   (axis of action, side, sun, landmarks, positions per beat). `auteur story` must show no errors and
   `auteur sense` should say a first-time viewer follows it. Real distances: chariot archers 30-150 m apart,
   talk 1-3 m. Battles rage in the background; nobody watches (no arena).
   Then **shots**: `auteur write shots` then `auteur lint`. Every shot names its `beat`; open with a shot showing
   both sides before singles; keep the camera on one side of the line (`auteur stage <shot>` shows where
   everyone lands in frame); action shots 2-4 s; every release is followed by flight/impact (`link: cause`);
   a shot that shows a change sets `from_beat`. Fix all lint errors (L01-L29, S01-S08): one main action per
   shot, explicit screen direction ("frame left"), no on-screen text, narration never on a face, ≤2 people
   talking, camera move matches duration.
6. **Estimate and gate**: `auteur estimate`. Show the user the total. The user approves:
   `auteur approve plan`, then per stage `auteur approve keyframes|video|voice --limit <usd>`.
7. **References**: `auteur sheets` (character sheets, location plates), then `auteur pick char_x <take>`.
8. **Keyframes**, then `auteur review` (VLM reads the storyboard as a viewer; fix anything under 3/5): `auteur keyframes` (N candidates, the VLM judge picks; override with `auteur pick shot_x <take>`).
   `auteur keyframes --end` + `auteur risk` for first-last shots: risk > 0.5 → add a bridge shot or simplify.
9. **Render**: `auteur render` (draft) → `auteur qc` → re-render failures with the fix QC names →
   `auteur select`. `--final` only after the user likes the draft cut.
10. **Voice**: `auteur voice` (locked voice per character; `--lipsync` for close-ups).
11. **Cut**: `auteur assemble [--music track.mp3] [--burn-subs]` → renders/cut.mp4 + .srt + .edl.

`auteur run "<idea>"` does all of it and stops at every gate. `auteur studio` opens the web board.

## Rules

- **Approval does not widen.** Never approve a gate yourself, never re-run a paid stage with `--force`
  to get around a cache or a budget, never raise `budget_usd` without the user saying so. If a gate
  blocks you, tell the user the exact command and the estimate.
- Fix text problems before pixel problems: continuity and lint errors first, then images, then video.
- One fact, one value: if the user changes a fact (an age, a name), change it in the bible and re-run check.
- Same character, same refs, same voice id in every shot. Reuse the parent shot's keyframe (camera_parent)
  for reverse angles and coverage of the same setup.
- Never put API keys in YAML or in chat. Keys go in environment variables referenced as `${NAME}`.
- Mock providers are free and offline: use them to test a plan before switching roles to paid models
  (`auteur use video kling_fal`).

## Reverse-engineering a film

`auteur analyze film.mp4` → cuts, keyframes, contact sheet, per-shot VLM descriptions
(`--no-describe` for free) and turns them into editable shots for a remake (`--no-shots` to skip).
Shot lists from rea-video import with `auteur import-videomd VIDEO.md`.

## MCP

`claude mcp add auteur -- auteur mcp --project /path/to/film` exposes the same commands as tools
(status, write, check, lint, prompt, estimate, sheets, keyframes, render, qc, voice, assemble, analyze, run).
