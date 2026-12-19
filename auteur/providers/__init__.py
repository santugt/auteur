"""Provider registry and config loading.

Profiles live in auteur.providers.yaml (project root, or ~/.config/auteur/providers.yaml).
Secrets are ${ENV_VAR} references, expanded at load time and never written back.
"""
from __future__ import annotations

import os
from pathlib import Path

from ..util import AuteurError, env_expand, read_yaml
from .aggregators import FalProvider, ReplicateProvider
from .base import ROLES, Capabilities, ImageRequest, Media, Provider, VideoRequest  # noqa: F401
from .comfyui import ComfyUIProvider
from .gemini import GeminiProvider, VertexProvider
from .http_template import HttpTemplateProvider
from .mock import MockProvider
from .openai_compat import OpenAICompatProvider
from .vendors import ArkSeedanceProvider, ElevenLabsProvider, MiniMaxProvider

TYPES: dict[str, type[Provider]] = {
    "mock": MockProvider,
    "openai": OpenAICompatProvider,
    "gemini": GeminiProvider,
    "vertex": VertexProvider,
    "fal": FalProvider,
    "replicate": ReplicateProvider,
    "comfyui": ComfyUIProvider,
    "ark": ArkSeedanceProvider,
    "minimax": MiniMaxProvider,
    "elevenlabs": ElevenLabsProvider,
    "http": HttpTemplateProvider,
}


def _anthropic_cls():
    from .anthropic_provider import AnthropicProvider
    return AnthropicProvider


LAZY = {"anthropic": _anthropic_cls}

BUILTIN = {"mock": {"type": "mock"}}


def config_paths(project_root: Path | None) -> list[Path]:
    paths = []
    if os.environ.get("AUTEUR_PROVIDERS"):
        paths.append(Path(os.environ["AUTEUR_PROVIDERS"]))
    if project_root:
        paths.append(Path(project_root) / "auteur.providers.yaml")
    paths.append(Path.home() / ".config" / "auteur" / "providers.yaml")
    return paths


def load_profiles(project_root: Path | None = None) -> dict[str, dict]:
    profiles = dict(BUILTIN)
    for p in reversed(config_paths(project_root)):   # project overrides user overrides env
        data = read_yaml(p, {}) or {}
        profiles.update(data.get("profiles", {}))
    return profiles


class Registry:
    def __init__(self, project_root: Path | None = None):
        self.root = project_root
        self.profiles = load_profiles(project_root)
        self._cache: dict[str, Provider] = {}

    def get(self, profile: str) -> Provider:
        if profile in self._cache:
            return self._cache[profile]
        if profile not in self.profiles:
            raise AuteurError(f"unknown provider profile '{profile}'. Known: {', '.join(sorted(self.profiles))}. "
                              f"Add it to auteur.providers.yaml")
        cfg = env_expand(dict(self.profiles[profile]))
        typ = cfg.get("type", "mock")
        cls = TYPES.get(typ) or (LAZY[typ]() if typ in LAZY else None)
        if cls is None:
            raise AuteurError(f"unknown provider type '{typ}' (known: {', '.join(sorted(list(TYPES) + list(LAZY)))})")
        prov = cls(profile, cfg)
        self._cache[profile] = prov
        return prov

    def for_role(self, film: dict, role: str) -> Provider | None:
        name = (film.get("providers") or {}).get(role)
        if not name:
            return None
        prov = self.get(name)
        needed = "llm" if role == "vlm" and "vlm" not in prov.roles and "llm" in prov.roles else role
        if needed not in prov.roles and role not in prov.roles:
            raise AuteurError(f"profile '{name}' ({prov.type_name}) cannot act as {role}; it supports {prov.roles}")
        return prov
