from auteur import pipeline
from auteur.util import has_audio, media_duration

from conftest import needs_ffmpeg


def test_gates_stop_paid_stages(proj, reg):
    res = pipeline.run(proj, reg, "A keeper relights a lamp.", until="assemble", auto_approve=False, log=lambda *_: None)
    assert not (proj.root / "renders" / "cut.mp4").exists()
    assert res  # stopped at a gate with a reason


@needs_ffmpeg
def test_mock_film_end_to_end(proj, reg):
    pipeline.run(proj, reg, "A lighthouse keeper must relight the last lamp while her brother wants it dark.",
                 until="assemble", candidates=2, auto_approve=True, log=lambda *_: None)
    cut = proj.root / "renders" / "cut.mp4"
    assert cut.exists()
    assert media_duration(cut) > 10
    assert has_audio(cut)
    srt = (proj.root / "renders" / "cut.srt").read_text()
    assert "-->" in srt and "STYLE" not in srt
    assert (proj.root / "renders" / "cut.edl").exists()
    st = pipeline.status(proj)
    assert all(r["qc"] == "pass" for r in st["rows"])
