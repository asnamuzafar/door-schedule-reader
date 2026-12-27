"""What each column may contain, and how raw OCR text becomes a clean value.

All vocabularies are invented for this demo. A real system would load them from
the manufacturer's own product data.
"""
import re
from difflib import SequenceMatcher

FIELDS = ["ref", "location", "rating", "width", "height", "glazing", "hardware"]

# A heading names a field if it matches the first pattern and not the second.
HEADERS = {
    "size": (r"structural opening|leaf size|opening size|door size|s/?o size|^size", r"width|height"),
    "ref": (r"^(door|plan|item)?\W*(refs?|nos?|numbers?|mark|tag|id)\b|door\W*(tag|id)\W*(no|number)|^mark$", r"type|iron|hardware|set|pack"),
    "location": (r"location|room|\barea\b|position", r"to room.*from"),
    "rating": (r"fire\W*(rating|class|res)|^fr$|^fire$|^rating$", r"escape|acoustic"),
    "width": (r"width|^w\W*mm|leaf w$", r"lining|wall"),
    "height": (r"height|^h\W*mm|leaf h$", r"sill|head"),
    "glazing": (r"glazing|vision panel|^vp$", r"$^"),
    "hardware": (r"ironmongery|hardware|iron\W*set|hw set", r"$^"),
}
RATINGS = ["NFR", "FD30", "FD30S", "FD60", "FD60S", "FD90", "FD120"]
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
    if compact in ("TBC", "TBA"):
        return "TBC"
    if field == "ref":
        # Letters that look like digits (S/5/8, I/1) are never guessed at here.
        # Real schedules use D01, ED.01, D2:01, RD.03.00.01 and so on.
        t = re.sub(r"[\s,;_]", "", text.upper()).strip(".:-|")
        m = re.fullmatch(r"((?:[0-9]{1,2}/)?[A-NP-Z]{1,3}[.:-]?)([0-9O]{1,3}(?:[.:-][0-9O]{1,3}){0,3})", t)
        if not m or re.fullmatch(r"[A-Z]+[SIBZG][0-9O]", t):  # "DS4" could be D54
            return None
        number = m[2].replace("O", "0")
        return m[1] + number if re.search(r"[1-9]", number) else None  # there is no door 0
    if field == "rating":
        if compact in ("NFR", "NONE", "NA", "NO"):
            return "NFR"
        bare = re.fullmatch(r"(30|60|90|120)(MINS?|MINUTES)?", compact)
        if bare:
            return "FD" + bare[1]
        m = re.fullmatch(r"[FE][DO0]([0-9OQIL|SBZG]{2,3}?)(S|5|\$)?(MINS?)?", compact)
        if not m:
            return None
        value = "FD" + m[1].translate(_TO_DIGIT) + ("S" if m[2] else "")
        return value if value in RATINGS else None
    if field in ("width", "height"):
        half = re.fullmatch(r"(\d{3,4})[.,]5\s*(mm)?", text.lower())
        if half:
            return half[1] + ".5"
        digits = re.sub(r"MM$", "", compact).translate(_TO_DIGIT)
        return digits if digits.isdigit() and 3 <= len(digits) <= 4 and digits[0] != "0" else None
    if field == "size":
        m = re.fullmatch(r"(\d{3,4}(?:[.,]5)?)\s*(?:mm)?\s*[xX×]\s*(\d{3,4}(?:[.,]5)?)\s*(?:mm)?", text)
        return f"{m[1]} x {m[2]}".replace(",", ".") if m else None
    if field == "location":
        # Any room name is possible, so nothing is corrected towards a list. "Store 1" must not become "Store".
        words = re.sub(r"[^A-Za-z0-9/&.\- ]", "", text).strip(" .-/"); words = re.sub(r"(?i)\bwc\b", "WC", words)
        return words if len(re.sub(r"[^A-Za-z]", "", words)) >= 2 else None
    if field == "glazing":
        if compact in ("", "-"):
            return None
        code = closest(text, GLAZING, 0.9) or (
            "VP" + compact[2:].translate(_TO_DIGIT) if re.fullmatch(r"VP[1-3I|LZ]", compact) else None)
        return code or (text if len(re.sub(r"[^A-Za-z]", "", text)) >= 4 else None)
    if field == "hardware":
        # As with references, letters are never turned into digits: "HS" could be H4 or H5.
        if compact in HARDWARE:
            return compact
        return text if re.fullmatch(r"(?i)(set|pack|hw|type)\W*\d{1,3}\w?", text) or len(re.sub(r"[^A-Za-z]", "", text)) >= 8 else None
    raise ValueError(field)


def match_header(raw):
    """Which field does this column heading name? None if unclear."""
    text = " ".join(re.sub(r"[^a-z0-9/()&. ]", " ", raw.lower()).split())
    for field, (yes, no) in HEADERS.items():
        if re.search(yes, text) and not re.search(no, text):
            return field
    return None
