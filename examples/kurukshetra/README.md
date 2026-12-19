# Example: Day Seventeen, Karna and Arjuna

## v2 script (current direct.py): made to make sense first

The first cut (v1, below) looked like a comedy: a ring of spectators, no shot of both fighters together,
chariots that did not travel, frozen archers, no payoffs, cheering audio. `direct.py` is now rewritten
around the new story and staging tools:

- 9 beats, each caused by the one before: war -> approach -> duel -> serpent (crown gone) -> wheel (Karna
  on foot) -> plea -> reply -> anjalika -> fall.
- A blocking map in metres: Arjuna west, Karna east, 800 m -> 320 m -> 80 m apart; sun in the west behind
  Arjuna; both armies fighting at the ends of the field; Krishna and Shalya ride the chariots.
- 19 shots, 60 s, action shots 2-4 s: geography first (both chariots in one wide), then cross-cut singles
  with matching screen direction, every release followed by flight and impact, the battle always raging.
- `auteur story` and `auteur lint` report 0 errors (the only warnings are "no approved sheet yet").

Rendered 2026-12-19: 59 s, 720p, $15.12 on Vertex. Fixes needed by hand: 2 keyframes mirrored (`auteur flip`), 2 clips re-rendered, 1 trimmed; use `native_policy: all` unless you add an ambience bed.

## v1 (made for real, 2026-12-19)

A 64-second, 11-shot battle scene from the Mahabharata (Karna Parva, day 17 of the Kurukshetra war),
directed by Claude and produced with Auteur on Google Vertex AI.

- Scale researched: 18 akshauhinis (11 Kaurava, 7 Pandava); one akshauhini = 21,870 chariots, 21,870
  elephants, 65,610 horses, 109,350 foot soldiers, so about 3.9 million warriors.
- Story beats from the text: Krishna and Shalya as charioteers, Karna's serpent arrow (Nagastra) knocks off
  Arjuna's crown as Krishna presses the chariot down, Karna's wheel sinks, Krishna recalls Abhimanyu,
  Arjuna's Anjalika arrow.
- Models: gemini-3.5-flash-lite (judge), gemini-3.1-flash-image (4 character sheets, 1 plate, 22 keyframe
  candidates), veo-3.1-fast-generate-001 with native audio (11 shots + 1 re-render).
- Cost: $12.16. Wall time: about 75 minutes, mostly Vertex 429 rate-limit waits on images.

Recreate (needs a Vertex key; see docs/PROVIDERS.md):

```bash
auteur init kurukshetra --title "Day Seventeen: Karna and Arjuna" && cd kurukshetra
cp ../examples/providers.example.yaml auteur.providers.yaml   # set project id, use the vertex_* profiles
auteur use llm vertex_text; auteur use vlm vertex_text; auteur use image vertex_image; auteur use video vertex_veo
python3 ../examples/kurukshetra/direct.py .     # writes the bible, the scene (beats + staging) and the 19 shots
auteur check && auteur story && auteur lint && auteur estimate
auteur approve plan; auteur approve keyframes --limit 3; auteur approve video --limit 18
auteur sheets --candidates 2 && auteur keyframes --candidates 2 && auteur render && auteur assemble --burn-subs
```

Set `extra: {generateAudio: true, personGeneration: allow_adult}` on the Veo profile and
`audio.use_native_audio: true` in film.yaml (direct.py does the latter).
