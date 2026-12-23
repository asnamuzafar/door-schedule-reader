"""Measure the reader against the true values.

    python -m reader.evaluate dev     while building
    python -m reader.evaluate test    once, at the end
"""
import json, sys, time
from pathlib import Path
import cv2
from .fields import FIELDS, clean
from .pipeline import read, read_plain, CannotRead
from .rules import check


def run(kind):
    t = dict(pages=0, unread_pages=0, cells=0, accepted=0, accepted_wrong=0, review=0, review_right=0,
             plain_right=0, plain_wrong=0, plain_blank=0, once_right=0, once_wrong=0, once_blank=0, hand=0, hand_flagged=0, problems=0, problems_found=0,
             problem_cells_in_review=0, false_alarms=0)
    wrong, secs, per_page = [], [], []
    for img_path in sorted(Path("data", kind).glob("*.jpg")):
        truth = json.loads(img_path.with_suffix(".json").read_text()); rows = truth["rows"]; img = cv2.imread(str(img_path))
        t["pages"] += 1; n = len(rows) * len(FIELDS); t["cells"] += n; hand = {tuple(h) for h in truth["handwritten"]}; t["hand"] += len(hand); t["problems"] += len(truth["problems"])
        plain = read_plain(img)
        for i, r in enumerate(rows):
            for f in FIELDS:
                v = plain[i].get(f) if i < len(plain) else None
                t["plain_right" if v == r[f] else "plain_blank" if v is None else "plain_wrong"] += 1
        start = time.time()
        try: got = read(img)
        except CannotRead as e:
            t["unread_pages"] += 1; t["review"] += n; t["hand_flagged"] += len(hand); wrong.append(f"{img_path.name}: {e}"); per_page.append((img_path.stem, 0, 0)); continue
        secs.append(time.time() - start); acc = bad = 0
        if len(got["rows"]) != len(rows): wrong.append(f"{img_path.name}: found {len(got['rows'])} rows, there are {len(rows)}")
        for i, r in enumerate(rows):
            for f in FIELDS:
                c = got["rows"][i].get(f) if i < len(got["rows"]) else None
                v = clean(f, c["raw"][0]) if c else None
                t["once_right" if v == r[f] else "once_blank" if v is None else "once_wrong"] += 1
                if c and c["state"] == "ok":
                    t["accepted"] += 1; acc += 1
                    if c["value"] != r[f]: t["accepted_wrong"] += 1; bad += 1; wrong.append(f"{img_path.name} row {i+1} {f}: accepted {c['value']}, true {r[f]}, raw {c['raw']}")
                else:
                    t["review"] += 1; t["review_right"] += bool(c and c["value"] == r[f]); t["hand_flagged"] += (i, f) in hand
        flags = {(p["row"], p["rule"]) for p in check([{f: c["value"] for f, c in r.items()} for r in got["rows"]])}
        real = {(p["row"], p["rule"]) for p in truth["problems"]}
        t["problems_found"] += len(real & flags); t["false_alarms"] += len(flags - real); per_page.append((img_path.stem, acc / n, bad))
        for i, rule in real - flags:
            waiting = i < len(got["rows"]) and any(got["rows"][i].get(f, {"state": "review"})["state"] != "ok" for f in {"duplicate": ["ref"], "below_spec": ["rating", "location"], "size": ["width", "height"]}[rule])
            first_ref = rule == "duplicate" and any(got["rows"][k]["ref"]["state"] != "ok" for k in range(min(i, len(got["rows"]))) if rows[k]["ref"] == rows[i]["ref"] and "ref" in got["rows"][k])
            t["problem_cells_in_review"] += bool(waiting or first_ref); wrong.append(f"{img_path.name}: problem not flagged yet, row {i+1} {rule}{' (its cell is waiting for a person)' if waiting or first_ref else ' MISSED'}")
    pct = lambda a, b: round(100 * a / b, 1) if b else None
    s = {"set": kind, "pages": t["pages"], "pages_no_table_found": t["unread_pages"], "cells": t["cells"],
         "reader": {"accepted_pct": pct(t["accepted"], t["cells"]), "sent_to_person_pct": pct(t["review"], t["cells"]),
                    "wrong_values_accepted": t["accepted_wrong"], "accuracy_of_accepted_pct": pct(t["accepted"] - t["accepted_wrong"], t["accepted"])},
         "one_reading_per_cell": {"right_pct": pct(t["once_right"], t["cells"]), "wrong_values": t["once_wrong"], "blank": t["once_blank"]},
         "plain_ocr": {"right_pct": pct(t["plain_right"], t["cells"]), "wrong_values": t["plain_wrong"], "blank_pct": pct(t["plain_blank"], t["cells"])},
         "handwritten_changes": f"{t['hand_flagged']} of {t['hand']} sent to a person",
         "planted_problems": f"{t['problems_found']} of {t['problems']} found straight away, {t['problem_cells_in_review']} more on cells waiting for a person, {t['problems'] - t['problems_found'] - t['problem_cells_in_review']} missed, {t['false_alarms']} false alarms",
         "seconds_per_page": round(sum(secs) / max(1, len(secs)), 1), "notes": wrong, "per_page": per_page}
    Path("data", f"results_{kind}.json").write_text(json.dumps(s, indent=1)); return s


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1] if len(sys.argv) > 1 else "dev"), indent=1))
