from pathlib import Path
import cv2, numpy as np, pytest
from fastapi.testclient import TestClient
from app import app
from reader.fields import clean, match_header
from reader import pipeline
from reader.pipeline import CannotRead, read
from reader.rules import check, odd_refs

SAMPLES = Path(__file__).parent.parent / "samples"
web = TestClient(app)


@pytest.mark.parametrize("field, raw, want", [
    ("ref", "D04", "D04"), ("ref", "DO4", "D04"), ("ref", "DS4", None),
    ("rating", "FD3O", "FD30"), ("rating", "FD60S", "FD60S"), ("rating", "FD45", None),
    ("width", "926 mm", "926"), ("height", "040", None),
    ("hardware", "H4", "H4"), ("hardware", "HS =", None),
    ("location", "Store 1", "Store 1"), ("location", "???", None),
    ("ref", "ED.01", "ED.01"), ("ref", "D2:01", "D2:01"), ("ref", "1/D01", "1/D01"), ("ref", "D0", None), ("ref", "RD.03.00.O1", "RD.03.00.01"), ("rating", "FD30 S", "FD30S"),
    ("rating", "60", "FD60"), ("rating", "No", "NFR"), ("rating", "TBC", "TBC"), ("width", "838mm", "838"),
    ("size", "922 x 2050", "922 x 2050"), ("size", "1022.5X2100", "1022.5 x 2100"), ("size", "To suit opening", None)])
def test_clean(field, raw, want): assert clean(field, raw) == want


def test_headers_have_many_names():
    assert match_header("Ironmongery") == "hardware" and match_header("Vision Panel") == "glazing"
    assert match_header("S/O Width (mm)") == "width" and match_header("Structural Opening") == "size" and match_header("DOOR_NO") == "ref"
    assert match_header("Notes") is None and match_header("Fire Escape") is None and match_header("Door Type Ref") is None


def test_rules():
    rows = [{"ref": "D01", "location": "Riser", "rating": "FD30"}, {"ref": "D01", "location": "Stair 1", "rating": "FD60"}, {"ref": "D03", "width": "9260"}]
    assert [(p["row"], p["rule"]) for p in check(rows)] == [(0, "below_spec"), (1, "duplicate"), (1, "below_spec"), (2, "size")]


def test_reference_that_does_not_fit_the_pattern():
    rows = [{"ref": r} for r in ("D01", "D002", "D003", "D004", "D005")]
    assert [(p["row"], p["rule"]) for p in check(rows)] == [(0, "odd_ref")]


def test_reference_that_lost_its_zero():
    assert odd_refs(["L1", "L2", "L03", "L4", None]) == [0, 1, 3]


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
