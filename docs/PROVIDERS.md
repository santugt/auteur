# Provider test record

What has been run for real, with what result. Update this after every live test.

| Profile type | Model | Role | Result | Date | Notes |
|---|---|---|---|---|---|
| vertex | gemini-3.5-flash-lite | llm/vlm | ✅ works | 2026-12-19 | Treatment, bible, 6 scenes, 20 shots. Needed `maxOutputTokens` (fixed) and accepting a bare JSON list (fixed) |
| vertex | gemini-3.1-flash-image | image | ✅ works | 2026-12-19 | Character sheets, location plates, keyframe from refs |
| vertex | veo-3.1-fast-generate-001 | video | ✅ works | 2026-12-19 | 4 s, 720p, first frame, generateAudio false. Project + region path required; `fetchPredictOperation`; mp4 returned inline. Whole test cost about $0.72 |
| gemini (AI Studio) | gemini-2.5-flash | llm | ❌ | 2026-12-19 | "no longer available to new users": use gemini-3.5-* |
| gemini (AI Studio) | gemini-3.1-flash-image | image | ❌ | 2026-12-19 | Free tier: quota 0. Paid: "prepayment credits are depleted" until AI Studio credits are bought |
| gemini (AI Studio) | veo-* | video | ❌ | 2026-12-19 | No Veo model listed for this account on the Gemini API; use Vertex |
| all others | | | not yet tested | | need keys |

## Google setup that works (Vertex AI with an API key)

1. Billing account linked to the project.
2. Enable Vertex AI API: `https://console.cloud.google.com/apis/library/aiplatform.googleapis.com?project=<PROJECT>`.
3. API key allowed to call Vertex AI API (Credentials > key > API restrictions). A key restricted to the
   Gemini API gets `403 Requests to this API aiplatform.googleapis.com ... are blocked`.
4. Text/images: `https://aiplatform.googleapis.com/v1/publishers/google/models/<model>:generateContent`.
   Veo: `https://us-central1-aiplatform.googleapis.com/v1/projects/<PROJECT>/locations/us-central1/publishers/google/models/<veo>:predictLongRunning`
   (without the project path: `400 RESOURCE_PROJECT_INVALID`).

## Rate limits

- Vertex AI image generation returns `429 Resource exhausted` under load (shared quota). Auteur now retries 429s
  up to 8 times with jittered backoff (5 s doubling to 60 s; `AUTEUR_RATE_RETRIES` to change). This was the cause of
  the earlier "sheets made, plates and keyframe missing" run: the 429 error was printed but cut off by `tail`.
- Throughput seen on 2026-12-19: about 1 image per 20-60 s with retries.

## Production test 2026-12-19: 64 s battle scene (examples/kurukshetra)

- Worked: character consistency across 11 shots from sheets + keyframes; Veo native dialogue word-for-word
  (checked by transcription); burned subtitles; QC caught a +29 brightness drift (re-render fixed it).
- Problems found:
  1. Veo adds its own music to clips despite "No music." in the prompt, so the score changes at every cut.
     Mitigation added: "background music, musical score, soundtrack, singing" in the negative prompt for
     native-audio models. Needs a proper fix: a music role (one score for the cut, e.g. Lyria) and ducking Veo audio.
  2. "widescreen" in the style lock made the image model add letterbox bars: say "full-frame 16:9, no black bars".
  3. Small prop drift in wide shots (Karna's horses white instead of black in one shot): add prop sheets
     (make_sheets does characters and locations only).
  4. `status` suggests `approve voice` even when native audio already speaks every line.
  5. Gemini flash-lite is not reliable as an audio judge (contradictory music verdicts).
