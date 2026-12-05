"""Display rules for imported as-built projects (genome imports).

`normalize(d, rooms)` runs inside load_project on the caller's copy of the
model. It never changes a project that is not marked `as_built`.

Import version 1 (the first Hocking import) stored each surveyed box at the
genome placement point, which is the box CENTER, as if it were the corner.
Version 2 stores the corner. Version 1 models are shifted on read, so a saved
project draws correctly without being re-imported.

Every surveyed piece gets:
  plan_story  the floor plan it belongs on, from its absolute height
  layer       stairs | fixtures | equipment | trim | posts | screens | overhead | exterior
The editor shows Rooms, walls, openings, Stairs and Fixtures by default and
keeps the other layers off.
"""
import math
import re

IMPORT_VERSION = 2

# A piece whose underside is this far above its floor is overhead (beams, chimneys, entablatures).
OVERHEAD_IN = 72.0
# A piece whose base is within this of the next floor up is drawn on that floor.
NEXT_FLOOR_TOL_IN = 12.0
# Rooms are grown by this much when deciding if a piece is inside the house.
INSIDE_TOL_IN = 12.0

KIND_LAYER = {
    "stair": "stairs",
    "fixture": "fixtures",
    "furnishing": "fixtures",
    "equipment": "equipment",
    "trim": "trim",
    "post": "posts",
    "railing": "posts",
    "screen": "screens",
    "chimney": "overhead",
    "other": "overhead",
}

LAYERS = [
    {"id": "stairs", "name": "Stairs", "on": True},
    {"id": "fixtures", "name": "Fixtures + cabinets", "on": True},
    {"id": "equipment", "name": "Equipment", "on": False},
    {"id": "trim", "name": "Trim", "on": False},
    {"id": "posts", "name": "Posts + railings", "on": False},
    {"id": "screens", "name": "Screens", "on": False},
    {"id": "overhead", "name": "Beams + chimneys", "on": False},
    {"id": "exterior", "name": "Outside pieces", "on": False},
    {"id": "slabs", "name": "Slabs + patio", "on": False},
    {"id": "roofs", "name": "Roofs", "on": False},
]


def plan_y_down(raw):
    """True when the plan draws +y downward (the genome's street-at-top frame)."""
    plan = (raw or {}).get("plan") or {}
    if "y_down" in plan:
        return bool(plan["y_down"])
    return bool((raw or {}).get("as_built"))


def ftin(inches):
    """105.875 -> 8'-9 7/8" (nearest 1/16). Negative heights keep a leading minus."""
    sign = "-" if float(inches) < 0 else ""
    sixteenths = int(round(abs(float(inches)) * 16))
    feet, rest = divmod(sixteenths, 12 * 16)
    whole, frac = divmod(rest, 16)
    text = f"{sign}{feet}'-{whole}"
    if frac:
        g = math.gcd(frac, 16)
        text += f" {frac // g}/{16 // g}"
    return text + '"'


def short_label(room_id, name):
    rid = str(room_id or "")
    if rid.upper().startswith("SP-") and len(rid) > 3:
        return rid[3:]
    return name or rid


def room_use(name, usage=None):
    """'bedroom' or ''. Reads the room type, not the notes in parentheses: "Upstairs landing
    (top of the stair, bedroom doors)" is a landing and must not get bedroom egress/area checks."""
    text = re.sub(r"\([^)]*\)", " ", f"{name or ''} {usage or ''}").lower()
    if "bedroom" in text and not any(word in text for word in ("closet", "landing", "hall", "bath")):
        return "bedroom"
    return ""


def normalize_rows(d):
    """Before rooms are parsed: fix room rows written by import version 1."""
    if not d.get("as_built") or int(d.get("import_version") or 1) >= 2:
        return d
    for row in d.get("rooms") or []:
        if row.get("use") == "bedroom" and not room_use(row.get("name")):
            row["use"] = ""
    return d


def normalize(d, rooms):
    if not d.get("as_built"):
        return d
    version = int(d.get("import_version") or 1)
    comps = d.get("components") or []
    if version < 2:
        for item in comps:
            w = float(item.get("w") or 0)
            dep = float(item.get("d") or 0)
            item["x"] = round(float(item.get("x") or 0) - w / 2, 3)
            item["y"] = round(float(item.get("y") or 0) - dep / 2, 3)
        d["import_version"] = IMPORT_VERSION
    d.setdefault("plan", {}).setdefault("y_down", True)

    for row in d.get("rooms") or []:
        row.setdefault("label", short_label(row.get("id"), row.get("name")))

    floors = _floor_levels(d, rooms)
    by_story = {}
    for room in rooms:
        by_story.setdefault(room.story, []).append(_grow(room.poly, INSIDE_TOL_IN))
    every = [ring for rings in by_story.values() for ring in rings]
    for item in comps:
        story = item.get("story") or ""
        z = float(item.get("z") or 0)
        plan_story = _plan_story(story, z, floors)
        floor = floors.get(plan_story, floors.get(story, 0.0))
        item.setdefault("plan_story", plan_story)
        if "layer" in item:
            continue
        kind = item.get("kind") or "other"
        layer = KIND_LAYER.get(kind, "overhead")
        cx = float(item.get("x") or 0) + float(item.get("w") or 0) / 2
        cy = float(item.get("y") or 0) + float(item.get("d") or 0) / 2
        # A stair is in the house when any floor covers it (the basement stair runs under the great room,
        # the upper flight rises through the stairwell). Other pieces must sit in a room on their own plan.
        rings = every if layer == "stairs" else (by_story.get(plan_story) or by_story.get(story) or [])
        inside = any(_inside(cx, cy, ring) for ring in rings)
        if layer != "stairs" and z - floor >= OVERHEAD_IN:
            layer = "overhead"
        elif layer in ("stairs", "fixtures", "equipment") and not inside:
            layer = "exterior"
        item["layer"] = layer
    for slab in d.get("slabs") or []:
        slab.setdefault("layer", "slabs")
    for roof in d.get("roofs") or []:
        roof.setdefault("layer", "roofs")
    d.setdefault("plan", {}).setdefault("layers", [dict(row) for row in LAYERS])
    return d


def _floor_levels(d, rooms):
    """Lowest finish floor of each story, inches."""
    floors = {}
    for room in rooms:
        if room.story not in floors or room.floor_z < floors[room.story]:
            floors[room.story] = room.floor_z
    return floors


def _plan_story(story, z, floors):
    """The story itself, or a higher one when the piece's base is at that floor."""
    best = story
    base = floors.get(story)
    if base is None:
        return story
    best_floor = base
    for sid, floor in floors.items():
        if floor > best_floor and z + NEXT_FLOOR_TOL_IN >= floor:
            best, best_floor = sid, floor
    return best


def _grow(poly, pad):
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    if len(poly) == 4 and len({round(x, 2) for x in xs}) == 2 and len({round(y, 2) for y in ys}) == 2:
        return [(min(xs) - pad, min(ys) - pad), (max(xs) + pad, min(ys) - pad),
                (max(xs) + pad, max(ys) + pad), (min(xs) - pad, max(ys) + pad)]
    return [tuple(p) for p in poly]


def _inside(x, y, poly):
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / ((y2 - y1) or 1e-9)
            if x < xi:
                inside = not inside
    return inside
