"""Plain rules that check a finished schedule. Invented for this demo.

These rules never approve a door. They only point at things a person should look at.
"""
import re

# Example project specification: the minimum rating each area needs.
SPEC = {"stair 1": "FD60S", "stair 2": "FD60S", "plant room": "FD60",
        "riser": "FD60", "electrical": "FD60"}
MINUTES = {"NFR": 0, "FD30": 30, "FD30S": 30, "FD60": 60, "FD60S": 60, "FD90": 90, "FD120": 120}
LIMITS = {"width": (400, 1400), "height": (1800, 3000)}


def odd_refs(refs):
    """Rows whose reference has fewer or more digits than the others with the same letters."""
    shape = [(re.sub(r"[^A-Z]", "", r), len(re.sub(r"\D", "", r))) if r else None for r in refs]; odd = []
    for letters in {s[0] for s in shape if s}:
        mine = [i for i, s in enumerate(shape) if s and s[0] == letters]; counts = [shape[i][1] for i in mine]
        if any(re.fullmatch(r"\D+0\d", refs[i]) for i in mine):
            # where some numbers are written "03", a bare "4" has lost its zero
            odd += [i for i in mine if re.fullmatch(r"\D+\d", refs[i])]; counts = [n for n in counts if n > 1]
        usual = max(set(counts), key=counts.count)
        if len(counts) >= 4 and counts.count(usual) >= .6 * len(counts): odd += [i for i in mine if shape[i][1] != usual]
    return sorted(set(odd))


def check(rows):
    """rows: list of {field: value or None}. Returns a list of {row, field, rule, message}."""
    found = []

    def add(i, field, rule, message):
        found.append({"row": i, "field": field, "rule": rule, "message": message})

    odd = odd_refs([r.get("ref") for r in rows])
    seen = {}
    for i, r in enumerate(rows):
        ref = r.get("ref")
        if ref:
            if ref in seen:
                add(i, "ref", "duplicate", f"{ref} also appears on row {seen[ref] + 1}")
            else:
                seen[ref] = i
            if i in odd:
                add(i, "ref", "odd_ref", f"{ref} does not match the pattern of the other references")
        need, has = SPEC.get((r.get("location") or "").lower()), r.get("rating")
        if need and has in MINUTES:
            if MINUTES[has] < MINUTES[need]:
                add(i, "rating", "below_spec", f"{has} given, but the specification asks for {need} at {r['location']}")
            elif need.endswith("S") and not has.endswith("S"):
                add(i, "rating", "below_spec", f"{need} includes smoke control; {has} does not state it")
        for f, (lo, hi) in LIMITS.items():
            if r.get(f) and re.fullmatch(r"\d+(\.\d)?", r[f]) and not lo <= float(r[f]) <= hi:
                add(i, f, "size", f"{r[f]} mm is outside the usual {lo} to {hi} mm")
    return found
