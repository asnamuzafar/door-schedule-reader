"""Draw fictional door schedules, then damage them the way a phone photo or poor scan would.

Every schedule comes with its true values, so results can be measured.
"""
import json, random, sys
from pathlib import Path
import cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
from .fields import FIELDS, GLAZING, HARDWARE
from .rules import SPEC, check

HEADERS = {
    "ref": ["Door Ref", "Door No", "Mark", "Ref", "Door Mark"],
    "location": ["Location", "Room", "Area", "Position"],
    "rating": ["Fire Rating", "Rating", "Fire Class", "FR"],
    "width": ["Width", "W (mm)", "Leaf W", "Width mm"],
    "height": ["Height", "H (mm)", "Leaf H", "Height mm"],
    "glazing": ["Glazing", "Vision Panel", "VP"],
    "hardware": ["Hardware", "Ironmongery", "Iron. Set", "HW Set"],
}
LOCATIONS = ["Stair 1", "Stair 2", "Corridor", "Plant Room", "Office", "Store",
             "Riser", "Kitchen", "Meeting Room", "Reception", "WC", "Electrical"]

F = "/usr/share/fonts/truetype/"
FONTS = {"dev": [F + "dejavu/DejaVuSans.ttf", F + "liberation/LiberationSans-Regular.ttf"],
         # the test set also uses typefaces never seen while building the reader
         "test": [F + "dejavu/DejaVuSans.ttf", F + "liberation/LiberationSans-Regular.ttf",
                  F + "liberation/LiberationSerif-Regular.ttf", F + "crosextra/Carlito-Regular.ttf",
                  F + "dejavu/DejaVuSansCondensed.ttf", F + "liberation/LiberationMono-Regular.ttf"]}


def pen_font(size):
    import subprocess
    p = subprocess.run(["fc-match", "-f", "%{file}", "Comic Relief"], capture_output=True, text=True).stdout
    return ImageFont.truetype(p, size)


def make_rows(rng):
    rows, letter = [], rng.choice("DGL")
    for i in range(rng.randint(6, 11)):
        loc = rng.choice(LOCATIONS)
        need = SPEC.get(loc.lower())
        rating = need if need else rng.choice(["NFR", "FD30", "FD30S", "FD30"])
        rows.append({"ref": f"{letter}{i + 1:02d}", "location": loc, "rating": rating,
                     "width": str(rng.choice([726, 826, 926, 1026, 1126])),
                     "height": str(rng.choice([2040, 2100, 2110, 2400])),
                     "glazing": rng.choice(GLAZING), "hardware": rng.choice(HARDWARE)})
    # plant genuine mistakes for the rules to find
    if rng.random() < .5:
        a, b = rng.sample(range(len(rows)), 2); rows[max(a, b)]["ref"] = rows[min(a, b)]["ref"]
    if rng.random() < .6:
        r = rng.choice(rows); r["location"] = rng.choice([n for n in LOCATIONS if n.lower() in SPEC]); r["rating"] = "FD30"
    if rng.random() < .4:
        rng.choice(rows)["width"] = rng.choice(["9260", "3000", "8260"])
    return rows


def draw(rows, rng, kind):
    fs = rng.randint(21, 27)
    path = rng.choice(FONTS[kind]); font = ImageFont.truetype(path, fs)
    order = FIELDS[:]
    if rng.random() < .5:
        rest = order[1:]; rng.shuffle(rest); order = ["ref"] + rest
    heads = {f: rng.choice(HEADERS[f]) for f in order}
    d0 = ImageDraw.Draw(Image.new("L", (10, 10)))
    w = {f: int(max(d0.textlength(t, font=font) for t in [heads[f]] + [r[f] for r in rows]) + rng.randint(26, 50)) for f in order}
    rh = fs + rng.randint(18, 28); W = sum(w.values()); H = rh * (len(rows) + 1)
    mx, my = rng.randint(70, 130), rng.randint(150, 220)
    im = Image.new("RGB", (W + 2 * mx, H + my + rng.randint(110, 200)), (252, 251, 247)); d = ImageDraw.Draw(im)
    d.text((mx, 60), rng.choice(["DOOR SCHEDULE", "Internal Doorset Schedule", "SCHEDULE OF DOORS"]),
           font=ImageFont.truetype(path, fs + 12), fill=(20, 20, 20))
    d.text((mx, 60 + fs + 24), f"Fictional project {rng.randint(100, 999)}   Rev {rng.choice('ABC')}", font=font, fill=(60, 60, 60))
    line = rng.choice([(20, 20, 20), (90, 90, 90), (130, 130, 130)]); lw = rng.choice([2, 2, 3])
    if rng.random() < .5: d.rectangle([mx, my, mx + W, my + rh], fill=(224, 226, 230))
    truth = [dict(r) for r in rows]; pen_cells = []
    pen = {}
    if rng.random() < .35:  # a value struck out by hand and rewritten
        i = rng.randrange(len(rows)); old = rows[i]["rating"]
        new = rng.choice([x for x in ("FD30", "FD60", "FD60S") if x != old])
        pen[(i, "rating")] = new; truth[i]["rating"] = new; pen_cells.append([i, "rating"])
    y = my
    for i in range(-1, len(rows)):
        x = mx
        for f in order:
            t = heads[f] if i < 0 else rows[i][f]
            d.text((x + 12, y + (rh - fs) // 2 - 2), t, font=font, fill=(25, 25, 28))
            if (i, f) in pen:
                tw = d.textlength(t, font=font); yy = y + rh // 2
                d.line([x + 8, yy + 3, x + 14 + tw, yy - 3], fill=(28, 60, 170), width=3)
                d.text((x + tw * .45, y - 4), pen[(i, f)], font=pen_font(fs - 3), fill=(28, 60, 170))
            x += w[f]
        y += rh
    x = mx
    for f in order + [None]:
        d.line([x, my, x, my + H], fill=line, width=lw)
        if f: x += w[f]
    for k in range(len(rows) + 2): d.line([mx, my + k * rh, mx + W, my + k * rh], fill=line, width=lw)
    return np.array(im)[:, :, ::-1].copy(), truth, pen_cells


def damage(img, rng):
    """Photo-like damage: angle, perspective, shadow, blur, noise, compression."""
    nrng = np.random.default_rng(rng.randrange(1 << 30)); h, w = img.shape[:2]; p = 90
    img = cv2.copyMakeBorder(img, p, p, p, p, cv2.BORDER_CONSTANT, value=(120, 128, 134)); H, W = img.shape[:2]
    j = rng.uniform(0, .022) * W
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]]); dst = src + nrng.uniform(-j, j, (4, 2)).astype(np.float32)
    M = cv2.getRotationMatrix2D((W / 2, H / 2), rng.uniform(-5, 5), .96)
    A = np.vstack([M, [0, 0, 1]]) @ cv2.getPerspectiveTransform(src, dst)
    img = cv2.warpPerspective(img, A, (W, H), borderValue=(120, 128, 134))
    s = rng.uniform(.62, 1.0); img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA); H, W = img.shape[:2]
    gx, gy = np.meshgrid(np.linspace(-1, 1, W), np.linspace(-1, 1, H)); a = rng.uniform(0, 6.28)
    light = np.clip(1 - rng.uniform(0, .38) * (np.cos(a) * gx + np.sin(a) * gy + 1) / 2, .3, 1)
    out = img.astype(np.float32) * light[..., None]
    sig = rng.uniform(0, 1.15)
    if sig > .25: out = cv2.GaussianBlur(out, (0, 0), sig)
    out = np.clip(out + nrng.normal(0, rng.uniform(1, 9), out.shape), 0, 255).astype(np.uint8)
    return cv2.imdecode(cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(38, 88)])[1], 1)


def main(out, n_dev=12, n_test=30):
    # "test" was used up by the first version. Later versions each need a set nobody has seen.
    for kind, n, base in (("dev", n_dev, 1000), ("test", n_test, 9000), ("test2", n_test, 20000), ("test3", n_test, 30000), ("test4", n_test, 40000)):
        folder = Path(out) / kind; folder.mkdir(parents=True, exist_ok=True)
        for k in range(n):
            rng = random.Random(base + k); rows = make_rows(rng); img, truth, pen = draw(rows, rng, kind.rstrip("234"))
            cv2.imwrite(str(folder / f"{k:02d}.jpg"), damage(img, rng), [cv2.IMWRITE_JPEG_QUALITY, 92])
            (folder / f"{k:02d}.json").write_text(json.dumps({"rows": truth, "handwritten": pen, "problems": check(truth)}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data")
