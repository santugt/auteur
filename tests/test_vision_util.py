from PIL import Image, ImageDraw

from auteur import vision
from auteur.util import extract_json, slugify


def _img(path, color, box):
    im = Image.new("RGB", (320, 180), color)
    ImageDraw.Draw(im).rectangle(box, fill=(255, 255, 255))
    im.save(path)
    return path


def test_dhash_identical_and_different(tmp_path):
    a = _img(tmp_path / "a.png", (20, 30, 60), (20, 20, 80, 80))
    b = _img(tmp_path / "b.png", (20, 30, 60), (20, 20, 80, 80))
    c = _img(tmp_path / "c.png", (200, 120, 40), (220, 90, 300, 170))
    assert vision.hamming(vision.dhash(a), vision.dhash(b)) == 0
    assert vision.hamming(vision.dhash(a), vision.dhash(c)) > 5


def test_transition_risk_higher_for_bigger_change(tmp_path):
    a = _img(tmp_path / "a.png", (20, 30, 60), (20, 20, 80, 80))
    near = _img(tmp_path / "n.png", (22, 32, 62), (26, 22, 86, 82))
    far = _img(tmp_path / "f.png", (230, 200, 120), (230, 100, 310, 175))
    r_near, r_far = vision.transition_risk(a, near), vision.transition_risk(a, far)
    key = "risk" if "risk" in r_near else "score"
    assert r_far[key] > r_near[key]


def test_slugify_and_json():
    assert slugify("The Dark Lamp!", "shot_") == "shot_the_dark_lamp"
    assert slugify("001 start", "shot_").startswith("shot_001")
    assert extract_json('noise ```json\n{"a": [1, 2]}\n``` tail') == {"a": [1, 2]}
