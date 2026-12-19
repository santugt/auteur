# Example: The Last Lamp

Runs end to end with the free offline mock providers (no keys, ~20 seconds):

```bash
auteur init last-lamp --title "The Last Lamp"
cd last-lamp
auteur run "$(cat ../examples/lighthouse/idea.txt)" --yes   # --yes only because mock costs nothing
auteur status
open renders/cut.mp4      # plus cut.srt and cut.edl
auteur studio             # http://127.0.0.1:8765
```

The mock pictures are placeholders. To make a real film, copy `examples/providers.example.yaml` to
`last-lamp/auteur.providers.yaml`, set your keys as environment variables, then for example:

```bash
auteur use llm claude
auteur use vlm claude
auteur use image nano_banana
auteur use video kling_fal
auteur use tts elevenlabs
auteur estimate
auteur run              # stops at each gate; approve with: auteur approve keyframes --limit 5
```
