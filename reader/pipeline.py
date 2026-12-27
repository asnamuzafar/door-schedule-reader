"""Read a photographed door schedule.

1. Straighten the page and find the table grid (computer vision).
2. Read every cell twice, and a third time if only one reading made sense.
   Sizes are also read a third time when the first two agree.
3. Accept a value only if two readings agree, the value is allowed and no third reading disagrees.
   Everything else goes to a person.
"""
import os, re
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
from concurrent.futures import ThreadPoolExecutor
import cv2, numpy as np, pytesseract
from .fields import FIELDS, clean, match_header
from .rules import odd_refs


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


def is_square_on(gray):
    """Are the upright lines already upright? Then the page came from a file or a flat scan, not a photo."""
    lines = cv2.HoughLinesP(cv2.Canny(gray, 50, 150), 1, np.pi / 1440, 60, minLineLength=max(60, gray.shape[0] // 8), maxLineGap=6)
    if lines is None: return False
    v = lines.reshape(-1, 4).astype(float); lean = np.degrees(np.arctan2(v[:, 2] - v[:, 0], v[:, 3] - v[:, 1])); lean = (lean + 90) % 180 - 90
    lean = np.abs(lean[np.abs(lean) < 20])
    return len(lean) >= 4 and float(np.percentile(lean, 85)) < .25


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
    # Some schedules draw the heading and each row as separate boxes: join boxes with the same left and right edges.
    wide = sorted((i for i in range(1, n) if st[i, 2] > W * .3), key=lambda i: -st[i, 2]); groups = []
    for i in wide:
        for g in groups:
            if abs(st[i, 0] - st[g[0], 0]) < W * .012 and abs(st[i, 0] + st[i, 2] - st[g[0], 0] - st[g[0], 2]) < W * .012: g.append(i); break
        else: groups.append([i])
    def extent(g): return (max(st[i, 1] + st[i, 3] for i in g) - min(st[i, 1] for i in g))
    ok = [g for g in groups if extent(g) > H * .15 and sum(st[i, 4] for i in g) < .6 * sum(st[i, 2] * st[i, 3] for i in g)]
    if not ok: raise CannotRead("no table found")
    g = max(ok, key=lambda g: st[g[0], 2] * extent(g)); ys, xs = np.where(np.isin(lab, g)); s, d = xs + ys, xs - ys
    q = np.float32([[xs[k], ys[k]] for k in (s.argmin(), d.argmax(), s.argmax(), d.argmin())])
    # a table is not always a rectangle, so its corners are only trusted to undo the angle of a photo
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max(), ys.max()
    if is_square_on(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[y0:y1, x0:x1]): q = np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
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
    """Coloured ink inside a printed cell means someone changed it by hand.

    Screens and scanners put faint fringes of several colours around black text. A pen has one colour.
    """
    hsv = cv2.cvtColor(cell, cv2.COLOR_BGR2HSV); inked = (hsv[..., 1] > 95) & (hsv[..., 2] < 215)
    if inked.mean() <= .012: return False
    hue = hsv[..., 0][inked] * np.pi / 90
    return float(np.hypot(np.cos(hue).mean(), np.sin(hue).mean())) > .75


# Characters each column can contain. References leave out letters that look like digits.
ONLY = {"ref": "ABCDEFGHIJKLMNPRTUVWXY0123456789.:/-", "width": "0123456789.", "height": "0123456789.", "size": "0123456789xX."}


def tidy(gray):
    """Wipe scraps of table line left at the edge of a cell."""
    h, w = gray.shape; dark = (gray < 170).astype(np.uint8); out = gray.copy()
    n, lab, st, _ = cv2.connectedComponentsWithStats(dark)
    for i in range(1, n):
        x, y, bw, bh, _ = st[i]
        if (x <= 1 or x + bw >= w - 1) and bh > h * .6 and bw < h * .25 or (y <= 1 or y + bh >= h - 1) and bh < h * .15:
            out[lab == i] = 255
    return out


def text_lines(gray):
    """How many lines of text are in this cell, and how tall is one?"""
    dark = (tidy(gray) < 150); rows = dark.sum(1) > 0; idx = np.where(rows)[0]
    if not len(idx): return 0, 0
    runs = [g for g in np.split(idx, np.where(np.diff(idx) > 1)[0] + 1) if len(g) >= 5]
    return len(runs), max((len(g) for g in runs), default=0)


def read_cell(gray, field=None, size=70):
    """Read one cell, resized so that one line of it is about `size` pixels tall."""
    lines, tall = text_lines(gray)
    s = size / gray.shape[0] if lines <= 1 else size * .5 / max(tall, 1)
    img = cv2.resize(tidy(gray), None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC if s > 1 else cv2.INTER_AREA)
    img = cv2.copyMakeBorder(img, 14, 14, 14, 14, cv2.BORDER_CONSTANT, value=255)
    limit = f" -c tessedit_char_whitelist={ONLY[field]}" if field in ONLY else ""
    return " ".join(pytesseract.image_to_string(img, config=f"--psm {7 if lines <= 1 else 6}" + limit).split())


def is_blank(gray):
    n, _, st, _ = cv2.connectedComponentsWithStats((tidy(gray) < 160).astype(np.uint8))
    return not any(st[i, 4] > 12 and st[i, 3] > min(9, gray.shape[0] * .12) for i in range(1, n))


def find_cells(table):
    """Boxes drawn on the page, for tables whose rows and headings do not form one regular grid."""
    gray = even_light(cv2.cvtColor(table, cv2.COLOR_BGR2GRAY)); h, w = gray.shape
    # many drawings use hairlines that scan as pale grey, so any long mark slightly darker than its surroundings counts
    soft = cv2.cvtColor(table, cv2.COLOR_BGR2GRAY); solid = ((gray < 110) * 255).astype(np.uint8)
    across = cv2.morphologyEx(soft, cv2.MORPH_BLACKHAT, np.ones((15, 1), np.uint8)); down = cv2.morphologyEx(soft, cv2.MORPH_BLACKHAT, np.ones((1, 15), np.uint8))
    hor = cv2.morphologyEx(((across > 14) * 255).astype(np.uint8) | solid, cv2.MORPH_OPEN, np.ones((1, 70), np.uint8))
    ver = cv2.morphologyEx(((down > 14) * 255).astype(np.uint8) | solid, cv2.MORPH_OPEN, np.ones((22, 1), np.uint8))
    # a letter can be as tall as a short line, so keep only upright strokes that reach a horizontal line at both ends
    n, lab, st, _ = cv2.connectedComponentsWithStats(ver); near = cv2.dilate(hor, np.ones((9, 9), np.uint8))
    for i in range(1, n):
        x, y, bw, bh, _ = st[i]
        if not (near[max(0, y - 2):y + 3, x:x + bw].any() and near[y + bh - 3:y + bh + 2, x:x + bw].any()): ver[lab == i] = 0
    lines = cv2.dilate(hor | ver, np.ones((3, 3), np.uint8)); lines[:20], lines[-20:], lines[:, :20], lines[:, -20:] = 255, 255, 255, 255  # close the outer edge
    n, _, st, _ = cv2.connectedComponentsWithStats((lines == 0).astype(np.uint8), connectivity=4)
    return sorted((int(y), int(x), int(x + bw), int(y + bh)) for x, y, bw, bh, a in st[1:] if bw > 24 and bh > 18 and a > .55 * bw * bh and bh < h * .5)


def loose_layout(table, gray):
    """Find the heading row, then line up every box below it with a heading."""
    cells = [(x0, y0, x1, y1) for y0, x0, x1, y1 in find_cells(table)]; w = table.shape[1]
    text = {c: read_cell(gray[c[1]:c[3], c[0]:c[2]], None, 60) for c in cells if c[1] < cells[0][1] + table.shape[0] * .6 and c[2] - c[0] < w * .6}
    best = {}
    for y in sorted({c[3] for c in text}):
        got = {}
        for c in (c for c in text if abs(c[3] - y) < 12):
            f = match_header(text[c])
            if f and f not in got: got[f] = c
        if len(got) > len(best): best = got
        if len(best) >= 3 and y > max(c[3] for c in best.values()) + 200: break
    if len(best) < 3 or "ref" not in best: return None
    if "size" in best and ("width" in best or "height" in best): del best["size"]
    bottom = max(c[3] for c in best.values()); rows = []
    for c in cells:
        r = best["ref"]
        if c[1] < bottom - 4 or abs((c[0] + c[2]) - (r[0] + r[2])) > (r[2] - r[0]) * .5 or c[2] - c[0] > 1.6 * (r[2] - r[0]): continue
        if is_blank(gray[c[1]:c[3], c[0]:c[2]]): continue
        row = {"ref": c}; mid = (c[1] + c[3]) / 2
        for f, hd in best.items():
            m = (hd[0] + hd[2]) / 2
            hit = [k for k in cells if k[1] < mid < k[3] and k[0] < m < k[2] and k[2] - k[0] < 1.6 * (hd[2] - hd[0])]
            if hit: row[f] = hit[0]
        if len(row) >= 2: rows.append(row)
    # only when there are no boxes at all under the headings
    under = sum(any(c[1] >= bottom - 4 and abs((c[0] + c[2]) - (b[0] + b[2])) < (b[2] - b[0]) * .3 for c in cells if c[3] - c[1] < table.shape[0] * .3) for b in best.values())
    if not rows and under <= 1: rows = rows_from_text(gray, best, bottom)
    return (list(best), {f: text[c] for f, c in best.items()}, rows) if rows else None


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


def rows_from_text(gray, best, bottom):
    """Some schedules have no lines between rows. Use the lines of text in the reference column instead."""
    x0, _, x1, _ = best["ref"]; ink = (gray[bottom + 6:gray.shape[0] - 18, x0 + 6:x1 - 6] < 150).sum(1) > 0; idx = np.where(ink)[0]
    if not len(idx): return []
    runs = [g for g in np.split(idx, np.where(np.diff(idx) > 4)[0] + 1) if len(g) >= 9]; mids = [bottom + 6 + (g[0] + g[-1]) / 2 for g in runs]
    if len(mids) < 2: return []
    half = float(np.median(np.diff(mids))) * .46
    return [{f: (b[0], int(max(bottom, m - half)), b[2], int(min(gray.shape[0], m + half))) for f, b in best.items()} for m in mids]


def layout(table, gray, ex):
    """Which box holds which field, on every row? Try a regular grid first, then loose boxes."""
    try:
        ys, xs = grid(table); nr, nc = len(ys) - 1, len(xs) - 1
        box = lambda r, c: (xs[c] + 5, ys[r] + 5, xs[c + 1] - 5, ys[r + 1] - 5)
        crop = lambda b: gray[b[1]:b[3], b[0]:b[2]]
        heads = list(ex.map(lambda c: read_cell(crop(box(0, c))), range(nc))); spare = read_page(gray, ys, xs); cols, names = {}, {}
        for c in range(nc):
            f = match_header(heads[c]) or match_header(spare.get((0, c), ""))
            if f and f not in cols: cols[f] = c; names[f] = heads[c]
        if len(cols) >= 4 and "ref" in cols:
            rows = [{f: box(r, c) for f, c in cols.items()} for r in range(1, nr)]
            return list(cols), names, rows, {box(r, c): t for (r, c), t in spare.items() if 0 <= r < nr and 0 <= c < nc}
    except CannotRead: pass
    found = loose_layout(table, gray)
    if not found: raise CannotRead("no headings found")
    return *found, {}


def read(img):
    table = flatten(img); gray = even_light(cv2.cvtColor(table, cv2.COLOR_BGR2GRAY)); crop = lambda b: gray[b[1]:b[3], b[0]:b[2]]
    with ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        try: found = layout(table, gray, ex)
        except CannotRead: found = None
        if not found or not found[3] or len(found[2]) <= 2:
            # small print: look again enlarged, and keep whichever view finds more
            big = cv2.resize(table, None, fx=1.8, fy=1.8, interpolation=cv2.INTER_CUBIC); big_gray = even_light(cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)); more = loose_layout(big, big_gray)
            if more and (not found or sum(map(len, more[2])) > sum(map(len, found[2]))): table, gray, found = big, big_gray, (*more, {})
        if not found: raise CannotRead("no headings found")
        fields, names, places, spare = found
        todo = [(r, f) for r, row in enumerate(places) for f in row]; at = lambda k: crop(places[k[0]][k[1]])
        blank = dict(zip(todo, ex.map(lambda k: is_blank(at(k)), todo))); todo = [k for k in todo if not blank[k]]
        first = dict(zip(todo, ex.map(lambda k: read_cell(at(k), k[1], FIRST), todo)))
        # the second reading is the whole-page one where it makes sense, otherwise another close-up at a different size
        second = {k: spare.get(places[k[0]][k[1]], "") for k in todo}
        close = [k for k in todo if k[1] in ONLY or clean(k[1], second[k]) is None]
        second.update(zip(close, ex.map(lambda k: read_cell(at(k), k[1], SECOND), close)))
        made = {k: (clean(k[1], first[k]), clean(k[1], second[k])) for k in todo}
        # look once more if exactly one of the two made sense
        unsure = [k for k in todo if (made[k][0] is None) != (made[k][1] is None)]
        # readings of sizes and references are told which characters to expect, so they can invent the same wrong one:
        # when they agree they also get a look without that hint
        unsure += [k for k in todo if k[1] in ("ref", "width", "height", "size") and made[k][0] is not None and same(*made[k])]
        third = dict(zip(unsure, ex.map(lambda k: read_cell(at(k), None, THIRD), unsure)))
        # "TBC" cannot be read while expecting digits, so ask twice more without that hint
        lost = [k for k in todo if k[1] in ONLY and made[k] == (None, None)]
        free = list(zip(ex.map(lambda k: read_cell(at(k), None, FIRST), lost), ex.map(lambda k: read_cell(at(k), None, SECOND), lost)))
        for k, (a, b) in zip(lost, free):
            if clean(k[1], a) == clean(k[1], b) == "TBC": first[k], second[k], made[k] = a, b, ("TBC", "TBC")
    rows = []
    for r, place in enumerate(places):
        # long schedules repeat their headings part-way down: that is not a door
        if sum(match_header(first.get((r, f), "")) == f for f in place if (r, f) in first) >= 2: continue
        row = {}
        for f, b in place.items():
            k = (r, f); va, vb = made.get(k, (None, None)); vc = clean(f, third[k]) if k in third else None
            if has_pen(table[b[1]:b[3], b[0]:b[2]]): state, why = "review", "changed by hand"
            elif blank[k]: va, state, why = "", "ok", "blank on the page"
            elif va and same(va, vb) and f == "ref" and vc and not same(vc, va): state, why = "review", f"another look says {vc}"
            elif va == vb == "TBC": state, why = "ok", "to be confirmed"
            elif va and same(va, vb) and k in third and f != "ref" and not same(vc, va): state, why = "review", "size not confirmed on another look"
            elif va and same(va, vb): state, why = "ok", ""
            elif va and vb: state, why = "review", f"two readings differ: {va} or {vb}"
            elif (va or vb) and same(vc, va or vb): state, why = "ok", "agreed on a third look"
            elif va or vb: state, why = "review", "only one reading made sense"
            else: state, why = "review", "could not read"
            cell = {"value": va if va is not None else vb, "state": state, "why": why, "raw": [first.get(k, ""), second.get(k, "")], "box": [int(v) for v in b]}
            if f == "size":
                pair = (cell["value"] or "").split(" x ") if " x " in (cell["value"] or "") else [cell["value"]] * 2
                for name, v in zip(("width", "height"), pair): row[name] = {**cell, "value": v}
            else: row[f] = cell
        for f in fields:  # a merged or missing box must be visible, not silently skipped
            for name in (("width", "height") if f == "size" else (f,)):
                row.setdefault(name, {"value": None, "state": "review", "why": "no box of its own on this row", "raw": ["", ""], "box": [int(v) for v in next(iter(place.values()))]})
        rows.append(row)
    # a reference that does not match the pattern of the others is probably misread ("L4" among "L03", "L05")
    refs = [r["ref"]["value"] if "ref" in r else None for r in rows]
    for i in odd_refs(refs):
        if rows[i]["ref"]["state"] == "ok": rows[i]["ref"].update(state="review", why="does not match the pattern of the other references")
    have = {f for row in rows for f in row}
    return {"rows": rows, "missing_columns": [f for f in FIELDS if f not in have], "headings": names, "table": table}


def same(a, b):
    """Do two readings agree? Capitals, spaces and punctuation do not matter."""
    if a is None or b is None: return False
    a, b = (re.sub(r"[^a-z0-9.]", "", v.lower()) for v in (a, b))
    return a == b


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
