"""What each column may contain, and how raw OCR text becomes a clean value.

All vocabularies are invented for this demo. A real system would load them from
the manufacturer's own product data.
"""
import re
from difflib import SequenceMatcher

FIELDS = ["ref", "location", "rating", "width", "height", "glazing", "hardware"]

HEADERS = {
    "ref": ["Door Ref", "Door No", "Mark", "Ref", "Door Mark"],
    "location": ["Location", "Room", "Area", "Position"],
    "rating": ["Fire Rating", "Rating", "Fire Class", "FR"],
    "width": ["Width", "W (mm)", "Leaf W", "Width mm"],
    "height": ["Height", "H (mm)", "Leaf H", "Height mm"],
    "glazing": ["Glazing", "Vision Panel", "VP"],
    "hardware": ["Hardware", "Ironmongery", "Iron. Set", "HW Set"],
}
RATINGS = ["NFR", "FD30", "FD30S", "FD60", "FD60S", "FD90", "FD120"]
LOCATIONS = ["Stair 1", "Stair 2", "Corridor", "Plant Room", "Office", "Store",
             "Riser", "Kitchen", "Meeting Room", "Reception", "WC", "Electrical"]
GLAZING = ["None", "VP1", "VP2", "VP3", "Half"]
HARDWARE = ["H1", "H2", "H3", "H4", "H5"]

_TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "|": "1",
                           "S": "5", "B": "8", "Z": "2", "G": "6"})


def closest(text, options, cutoff=0.78):
    """Return the nearest allowed value, or None if nothing is close or two tie."""
    text = re.sub(r"[^A-Za-z0-9 ]", "", text).strip().lower()
    if not text:
        return None
    scored = sorted(((SequenceMatcher(None, text, o.lower()).ratio(), o) for o in options), reverse=True)
    if scored[0][0] < cutoff:
        return None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05 and scored[0][0] < 1:
        return None
    return scored[0][1]


def clean(field, raw):
    """Turn raw OCR text into an allowed value. None means "cannot tell"."""
    text = " ".join(raw.split())
    compact = re.sub(r"[^A-Z0-9|]", "", text.upper())
    if field == "ref":
        # Letters that look like digits (S/5/8, I/1) are never guessed at here.
        m = re.fullmatch(r"([A-Z])([0-9O]{2})", compact)
        return m[1] + m[2].replace("O", "0") if m else None
    if field == "rating":
        if compact in ("NFR", "NONE", "NA"):
            return "NFR"
        m = re.fullmatch(r"[FE][DO0]([0-9OQIL|SBZG]{2,3}?)(S|5|\$)?", compact)
        if not m:
            return None
        value = "FD" + m[1].translate(_TO_DIGIT) + ("S" if m[2] else "")
        return value if value in RATINGS else None
    if field in ("width", "height"):
        digits = re.sub(r"MM$", "", compact).translate(_TO_DIGIT)
        return digits if digits.isdigit() and 3 <= len(digits) <= 4 and digits[0] != "0" else None
    if field == "location":
        return closest(text, LOCATIONS)
    if field == "glazing":
        if compact in ("", "-"):
            return None
        return closest(text, GLAZING, 0.9) or (
            "VP" + compact[2:].translate(_TO_DIGIT) if re.fullmatch(r"VP[1-3I|LZ]", compact) else None)
    if field == "hardware":
        # As with references, letters are never turned into digits: "HS" could be H4 or H5.
        return compact if compact in HARDWARE else None
    raise ValueError(field)


def match_header(raw):
    """Which field does this column heading name? None if unclear."""
    text = re.sub(r"[^a-z ]", "", raw.lower()).strip()
    best = (0.0, None)
    for field, names in HEADERS.items():
        for n in names:
            s = SequenceMatcher(None, text, re.sub(r"[^a-z ]", "", n.lower()).strip()).ratio()
            best = max(best, (s, field), key=lambda t: t[0])
    return best[1] if best[0] >= 0.7 else None
