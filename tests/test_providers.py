import pytest

from auteur import writer
from auteur.providers import Registry
from auteur.providers.gemini import VertexProvider
from auteur.util import AuteurError


def test_vertex_video_needs_project():
    p = VertexProvider("v", {"model": "veo-3.1-fast-generate-001", "api_key": "x"})
    with pytest.raises(AuteurError):
        p._video_base()
    p = VertexProvider("v", {"model": "veo-3.1-fast-generate-001", "api_key": "x", "project": "p1"})
    assert p._video_base().startswith("https://us-central1-aiplatform.googleapis.com/v1/projects/p1/locations/us-central1/")


def test_bare_list_reply_is_accepted(proj, monkeypatch):
    class L:
        def complete(self, *a, **k):
            return '[{"framing": "wide"}]'
    monkeypatch.setattr(writer, "_llm", lambda reg, film: L())
    assert writer._ask_json(Registry(proj.root), proj.film, "shots", "p", "s") == {"shots": [{"framing": "wide"}]}
