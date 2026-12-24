"""Read a photographed door schedule.

1. Straighten the page and find the table grid (computer vision).
2. Read every cell twice, and a third time if only one reading made sense.
   Sizes are also read a third time when the first two agree.
3. Accept a value only if two readings agree, the value is allowed and no third reading disagrees.
   Everything else goes to a person.
"""
import os
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np, pytesseract
from .fields import FIELDS, clean, match_header


FIRST, SECOND, THIRD = 70, 52, 95  # close-up sizes, in pixels


class CannotRead(Exception):
    """Raised when no table can be found, so the whole page needs a person."""


def even_light(gray):
    bg = cv2.medianBlur(cv2.dilate(gray, np.ones((9, 9), np.uint8)), 41)
    return cv2.normalize(255 - cv2.absdiff(gray, bg), None, 0, 255, cv2.NORM_MINMAX)


def rotate(img, deg):
    h, w = img.shape[:2]
    return cv2.warpAffine(img, cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1), (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def skew(gray):
    e = cv2.Canny(gray, 50, 150); w = gray.shape[1]
    lines = cv2.HoughLinesP(e, 1, np.pi / 1440, 120, minLineLength=w // 5, maxLineGap=12)
    if lines is None: return 0.0
    v = lines.reshape(-1, 4).astype(float); ang = np.degrees(np.arctan2(v[:, 3] - v[:, 1], v[:, 2] - v[:, 0]))
    ang = ang[np.abs(ang) < 15]
    return float(np.median(ang)) if len(ang) else 0.0


def line_mask(gray):
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 9); h, w = gray.shape
    hor = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(30, w // 30)), np.uint8))
    ver = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(26, h // 28), 1), np.uint8))
    return hor, ver


def flatten(img):
    """Straighten the page, then stretch the table to a true rectangle."""
    if img.shape[1] < 1800:
        s = 1800 / img.shape[1]; img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    img = rotate(img, skew(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))
    hor, ver = line_mask(even_light(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)))
    both = cv2.dilate(cv2.bitwise_or(hor, ver), np.ones((7, 7), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(both); H, W = both.shape
    ok = [i for i in range(1, n) if st[i, 2] > W * .3 and st[i, 3] > H * .15 and st[i, 4] < .45 * st[i, 2] * st[i, 3]]
    if not ok: raise CannotRead("no table found")
    i = max(ok, key=lambda k: st[k, 2] * st[k, 3]); ys, xs = np.where(lab == i); s, d = xs + ys, xs - ys
    q = np.float32([[xs[k], ys[k]] for k in (s.argmin(), d.argmax(), s.argmax(), d.argmin())])
    w = int(max(np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3]))); h = int(max(np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1])))
    grow = max(1.0, 2000 / w); w, h = int(w * grow), int(h * grow)
    pad = 12; dst = np.float32([[pad, pad], [w + pad, pad], [w + pad, h + pad], [pad, h + pad]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(q, dst), (w + 2 * pad, h + 2 * pad), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255))


def peaks(profile, need, gap):
    idx = np.where(profile > need)[0]
    if not len(idx): return []
    return [int(g.mean()) for g in np.split(idx, np.where(np.diff(idx) > gap)[0] + 1)]


def grid(table):
    hor, ver = line_mask(even_light(cv2.cvtColor(table, cv2.COLOR_BGR2GRAY))); h, w = hor.shape
    band = np.ones((5, 1), np.uint8)
    ys = peaks((cv2.dilate(hor, band) > 0).mean(1), .45, 12); xs = peaks((cv2.dilate(ver, band.T) > 0).mean(0), .45, 12)
    if len(ys) < 3 or len(xs) < 4: raise CannotRead("table lines too faint")
    return ys, xs


def has_pen(cell):
    """Coloured ink inside a printed cell means someone changed it by hand."""
    hsv = cv2.cvtColor(cell, cv2.COLOR_BGR2HSV)
    return float(((hsv[..., 1] > 95) & (hsv[..., 2] < 215)).mean()) > .012


# Characters each column can contain. References leave out letters that look like digits.
ONLY = {"ref": "ACDEFGHJKLMNPRTUVWXY0123456789", "width": "0123456789", "height": "0123456789"}


def tidy(gray):
    """Wipe scraps of table line left at the edge of a cell."""
    h, w = gray.shape; dark = (gray < 170).astype(np.uint8); out = gray.copy()
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark)
    for i in range(1, n):
        x, y, bw, bh, _ = st[i]
        if (x <= 1 or x + bw >= w - 1) and bh > h * .6 and bw < h * .25 or (y <= 1 or y + bh >= h - 1) and bh < h * .15:
            out[lab == i] = 255
    return out


def read_cell(gray, field=None, size=70):
    """Read one cell, resized so that it is `size` pixels tall."""
    s = size / gray.shape[0]
    img = cv2.resize(tidy(gray), None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    img = cv2.copyMakeBorder(img, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
    limit = f" -c tessedit_char_whitelist={ONLY[field]}" if field in ONLY else ""
    return pytesseract.image_to_string(img, config="--psm 7" + limit).strip()


def read_page(gray, ys, xs):
    """Second reading: wipe the lines, read the whole table once, drop words into cells."""
    page = gray.copy()
    for y in ys: page[max(0, y - 5):y + 6] = 255
    for x in xs: page[:, max(0, x - 5):x + 6] = 255
    d = pytesseract.image_to_data(page, config="--psm 6", output_type=pytesseract.Output.DICT); cells = {}
    for t, x, y, w, h in zip(d["text"], d["left"], d["top"], d["width"], d["height"]):
        if t.strip():
            r = int(np.searchsorted(ys, y + h / 2)) - 1; c = int(np.searchsorted(xs, x + w / 2)) - 1
            cells.setdefault((r, c), []).append((x, t))
    return {k: " ".join(t for _, t in sorted(v)) for k, v in cells.items()}


def read(img):
    table = flatten(img); ys, xs = grid(table); gray = even_light(cv2.cvtColor(table, cv2.COLOR_BGR2GRAY)); nr, nc = len(ys) - 1, len(xs) - 1
    boxes = {(r, c): (xs[c] + 5, ys[r] + 5, xs[c + 1] - 5, ys[r + 1] - 5) for r in range(nr) for c in range(nc)}
    crop = lambda k: gray[boxes[k][1]:boxes[k][3], boxes[k][0]:boxes[k][2]]
    with ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        page = ex.submit(read_page, gray, ys, xs)
        heads = list(ex.map(lambda c: read_cell(crop((0, c))), range(nc))); second = page.result(); cols = {}
        for c in range(nc):
            f = match_header(heads[c]) or match_header(second.get((0, c), ""))
            if f and f not in cols.values(): cols[c] = f
        todo = [(r, c) for r in range(1, nr) for c in cols]
        first = dict(zip(todo, ex.map(lambda k: read_cell(crop(k), cols[k[1]], FIRST), todo)))
        # numbers and references: the second reading is another close-up at a different size
        # and so is any cell the whole-page reading could not make sense of
        close = [k for k in todo if cols[k[1]] in ONLY or clean(cols[k[1]], second.get(k, "")) is None]
        second.update(zip(close, ex.map(lambda k: read_cell(crop(k), cols[k[1]], SECOND), close)))
        # if exactly one of the two made sense, look once more, without restricting the characters
        unsure = [k for k in todo if (clean(cols[k[1]], first[k]) is None) != (clean(cols[k[1]], second.get(k, "")) is None)]
        # both readings of a size are told to expect digits, so they can invent the same wrong one:
        # sizes that agree also get a look without that hint
        same = lambda k: clean(cols[k[1]], first[k]) is not None and clean(cols[k[1]], first[k]) == clean(cols[k[1]], second.get(k, ""))
        unsure += [k for k in todo if cols[k[1]] in ("width", "height") and same(k)]
        third = dict(zip(unsure, ex.map(lambda k: read_cell(crop(k), None, THIRD), unsure)))
    rows = []
    for r in range(1, nr):
        row = {}
        for c, f in cols.items():
            x0, y0, x1, y1 = boxes[(r, c)]; a, b = first[(r, c)], second.get((r, c), ""); va, vb = clean(f, a), clean(f, b)
            if has_pen(table[y0:y1, x0:x1]): state, why = "review", "changed by hand"
            elif va and va == vb and (r, c) in third and clean(f, third[(r, c)]) != va: state, why = "review", "size not confirmed on another look"
            elif va and va == vb: state, why = "ok", ""
            elif va and vb: state, why = "review", f"two readings differ: {va} or {vb}"
            elif (va or vb) and clean(f, third.get((r, c), "")) == (va or vb): state, why = "ok", "agreed on a third look"
            elif va or vb: state, why = "review", "only one reading made sense"
            else: state, why = "review", "could not read"
            row[f] = {"value": va or vb, "state": state, "why": why, "raw": [a, b], "box": [int(v) for v in (x0, y0, x1, y1)]}
        rows.append(row)
    return {"rows": rows, "missing_columns": [f for f in FIELDS if f not in cols.values()], "table": table}


def read_plain(img):
    """Comparison: ordinary OCR on the whole table, given a fair chance.

    It gets the same straightened, evenly lit table and the same clean-up rules as the reader.
    It does not get the grid, so words are grouped by text line and nearest heading.
    """
    try: table = flatten(img)
    except CannotRead: return []
    d = pytesseract.image_to_data(even_light(cv2.cvtColor(table, cv2.COLOR_BGR2GRAY)), config="--psm 6", output_type=pytesseract.Output.DICT); lines = {}
    for i, t in enumerate(d["text"]):
        t = t.strip("|[]_-— ")
        if t: lines.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append((d["left"][i], d["left"][i] + d["width"][i], t))
    best, rows = {}, []
    for words in (sorted(v) for v in lines.values()):
        if not best:
            got, i = {}, 0
            while i < len(words):
                for j in (2, 1):
                    chunk = words[i:i + j]; f = match_header(" ".join(w[2] for w in chunk)) if len(chunk) == j else None
                    if f and f not in got: got[f] = chunk[0][0]; i += j; break
                else: i += 1
            if len(got) >= 3: best = got
            continue
        row = {}
        for x0, _, t in words: row.setdefault(min(best, key=lambda f: abs(best[f] - x0) if x0 >= best[f] - 25 else 1e6), []).append(t)
        rows.append({f: clean(f, " ".join(v)) for f, v in row.items()})
    return rows
