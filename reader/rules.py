"""Plain rules that check a finished schedule. Invented for this demo.

These rules never approve a door. They only point at things a person should look at.
"""
# Example project specification: the minimum rating each area needs.
SPEC = {"Stair 1": "FD60S", "Stair 2": "FD60S", "Plant Room": "FD60",
        "Riser": "FD60", "Electrical": "FD60"}
MINUTES = {"NFR": 0, "FD30": 30, "FD30S": 30, "FD60": 60, "FD60S": 60, "FD90": 90, "FD120": 120}
LIMITS = {"width": (400, 1400), "height": (1800, 3000)}


def check(rows):
    """rows: list of {field: value or None}. Returns a list of {row, field, rule, message}."""
    found = []

    def add(i, field, rule, message):
        found.append({"row": i, "field": field, "rule": rule, "message": message})

    seen = {}
    for i, r in enumerate(rows):
        ref = r.get("ref")
        if ref:
            if ref in seen:
                add(i, "ref", "duplicate", f"{ref} also appears on row {seen[ref] + 1}")
            else:
                seen[ref] = i
        need, has = SPEC.get(r.get("location")), r.get("rating")
        if need and has:
            if MINUTES[has] < MINUTES[need]:
                add(i, "rating", "below_spec", f"{has} given, but the specification asks for {need} at {r['location']}")
            elif need.endswith("S") and not has.endswith("S"):
                add(i, "rating", "below_spec", f"{need} includes smoke control; {has} does not state it")
        for f, (lo, hi) in LIMITS.items():
            if r.get(f) and not lo <= int(r[f]) <= hi:
                add(i, f, "size", f"{r[f]} mm is outside the usual {lo} to {hi} mm")
    return found
