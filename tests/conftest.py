import os
import shutil

import pytest

from auteur.project import Project
from auteur.providers import Registry


@pytest.fixture
def proj(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTEUR_PROVIDERS", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))  # ignore the developer's own provider profiles
    roles = {r: "mock" for r in ("llm", "vlm", "image", "video", "tts")}
    return Project.init(tmp_path / "film", "Test Film", providers={**roles, "lipsync": None})


@pytest.fixture
def reg(proj):
    return Registry(proj.root)


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
