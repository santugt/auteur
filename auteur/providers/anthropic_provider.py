"""Claude via the official Anthropic SDK (pip install 'auteur-film[anthropic]').

Default model: claude-opus-5-5. Streams (long scripts), adaptive thinking is always on for this
model, depth is set with output_config.effort. Server-side refusal fallback is ON by default
(fallbacks: "default"); set `fallbacks: off` in the profile to disable it.
"""
from __future__ import annotations

import base64
from pathlib import Path

from ..util import AuteurError
from .base import Capabilities, Provider, mime_of


class AnthropicProvider(Provider):
    type_name = "anthropic"
    roles = ("llm", "vlm")
    default_caps = Capabilities(vision=True, price_in_per_mtok=4.0, price_out_per_mtok=20.0)

    def __init__(self, profile, config):
        super().__init__(profile, config)
        self.model = config.get("model") or "claude-opus-5-5"
        try:
            import anthropic  # noqa: F401
        except ImportError:
            raise AuteurError("the 'anthropic' package is needed: pip install 'auteur-film[anthropic]'")
        import anthropic
        kwargs = {}
        if config.get("api_key"):
            kwargs["api_key"] = config["api_key"]   # otherwise env / `ant auth login` profile
        if config.get("base_url"):
            kwargs["base_url"] = config["base_url"]
        self._anthropic = anthropic
        self.client = anthropic.Anthropic(**kwargs)

    def complete(self, prompt, system="", images=None, json_mode=False, max_tokens=64000):
        content = []
        for p in images or []:
            content.append({"type": "image", "source": {"type": "base64", "media_type": mime_of(Path(p)),
                                                        "data": base64.standard_b64encode(Path(p).read_bytes()).decode()}})
        if json_mode:
            prompt += "\n\nReply with a single JSON object only, no prose."
        content.append({"type": "text", "text": prompt})
        params = dict(model=self.model, max_tokens=max_tokens,
                      messages=[{"role": "user", "content": content}],
                      output_config={"effort": self.config.get("effort", "high")})
        if system:
            params["system"] = system
        fallbacks = self.config.get("fallbacks", "default")
        a = self._anthropic
        try:
            if fallbacks and fallbacks != "off":
                with self.client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"],
                                                      fallbacks=fallbacks, **params) as stream:
                    msg = stream.get_final_message()
            else:
                with self.client.messages.stream(**params) as stream:
                    msg = stream.get_final_message()
        except a.AuthenticationError:
            raise AuteurError("Claude: invalid credentials (run `ant auth login` or set ANTHROPIC_API_KEY)")
        except a.NotFoundError:
            raise AuteurError(f"Claude: model not found: {self.model}")
        except a.RateLimitError:
            raise AuteurError("Claude: still rate limited after retries; try again later")
        except a.APIStatusError as e:
            raise AuteurError(f"Claude API error {e.status_code}: {e.message}")
        except a.APIConnectionError:
            raise AuteurError("Claude: network error")
        if msg.stop_reason == "refusal":
            raise AuteurError("Claude declined this request (stop_reason=refusal); rephrase the scene")
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")

    def test(self):
        m = self.client.models.retrieve(self.model)
        return f"ok ({m.id})"
