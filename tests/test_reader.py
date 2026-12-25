from pathlib import Path
import cv2, numpy as np, pytest
from fastapi.testclient import TestClient
from app import app
from reader.fields import clean, match_header
from reader import pipeline
from reader.pipeline import CannotRead, read
from reader.rules import check

SAMPLES = Path(__file__).parent.parent / "samples"
web = TestClient(app)


@pytest.mark.parametrize("field, raw, want", [
    ("ref", "D04", "D04"), ("ref", "DO4", "D04"), ("ref", "DS4", None),
    ("rating", "FD3O", "FD30"), ("rating", "FD60S", "FD60S"), ("rating", "FD45", None),
    ("width", "926 mm", "926"), ("height", "040", None),
    ("hardware", "H4", "H4"), ("hardware", "HS =", None),
    ("location", "Meeting Roon", "Meeting Room"), ("location", "???", None)])
def test_clean(field, raw, want): assert clean(field, raw) == want


def test_headers_have_many_names():
    assert match_header("Ironmongery") == "hardware" and match_header("Vision Panel") == "glazing"
    assert match_header("Notes") is None


def test_rules():
    rows = [{"ref": "D01", "location": "Riser", "rating": "FD30"}, {"ref": "D01", "location": "Stair 1", "rating": "FD60"}, {"ref": "D03", "width": "9260"}]
    assert [(p["row"], p["rule"]) for p in check(rows)] == [(0, "below_spec"), (1, "duplicate"), (1, "below_spec"), (2, "size")]


def test_blank_page_is_refused():
    with pytest.raises(CannotRead): read(np.full((800, 1000, 3), 255, np.uint8))


def test_handwritten_change_goes_to_a_person():
    cell = read(cv2.imread(str(SAMPLES / "pen.jpg")))["rows"][3]["rating"]
    assert cell["state"] == "review" and cell["why"] == "changed by hand"


def test_size_that_fails_the_extra_look_goes_to_a_person(monkeypatch):
    real = pipeline.read_cell
    # both digits-only readings say 9260, the look without that hint says 926
    fake = lambda gray, field=None, size=70: ("926" if size == pipeline.THIRD else "9260") if field == "width" or (field is None and size == pipeline.THIRD) else real(gray, field, size)
    monkeypatch.setattr(pipeline, "read_cell", fake)
    cell = read(cv2.imread(str(SAMPLES / "pen.jpg")))["rows"][0]["width"]
    assert cell["state"] == "review" and cell["why"] == "size not confirmed on another look"


def test_web():
    assert web.get("/").status_code == 200
    assert web.post("/read", files={"file": ("a.txt", b"hello")}).status_code == 400
    out = web.post("/check", json={"rows": [{"ref": "D01", "rating": "nonsense"}]}).json()
    assert out["rows"][0]["ref"] == "D01" and out["rows"][0]["rating"] is None
