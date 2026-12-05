"""Turn a genome 0.2 model (meters) into a Designer project (inches).

Designer draws one plan per story. Rooms on different stories may sit on the
same footprint; rooms on one story may not. The 2F addition/master level and
the 2F bedroom level are one second story at two floor heights, because their
footprints do not overlap. Each room keeps its own floor_z.

An as-built project keeps every surveyed box, roof plane, and slab the editor
can draw. The sample price book still supplies the numbers, and the quote stays
a draft. Houses with no story and no roof list price exactly as before.

    python -m design_studio.genome_import genome.json -o project.json
    python -m design_studio.genome_import --load project.json --base-url http://127.0.0.1:8000
"""
import argparse
import copy
import json
import math
import os
import re
import statistics
import urllib.error
import urllib.request
from collections import Counter

from . import asbuilt
from .geometry import _piece_at, build_walls, room_edges
from .model import ModelError, load_project, poly_area

IN_PER_M = 1000.0 / 25.4
MIN_EDGE = 2.0
AXIS_TOL = 0.2
FACE_TOL = 3.0
# Partitions thicker than the default 8in (brick) still join. A gap past this
# stays two walls. The thickest wall in the Hocking model is 15.69in.
SHARED_GAP = 16.0

# Genome storeys that are the same above-grade floor at different heights.
SECOND_STORY = {"2F", "2FA"}
STORY_ORDER = {"BSM": 0, "1F": 1, "2F": 2}
STORY_NAMES = {"BSM": "Basement", "1F": "First floor", "2F": "Second floor"}

HOCKING_NAME = "111 E Hocking as-built Dec 4"


class GenomeImportError(ModelError):
    """The genome could not be turned into a project the engine accepts."""


def genome_to_project(doc, name=None, client=None):
    """Return (designer_model, report). `doc` is a genome 0.2 object."""
    if not isinstance(doc, dict) or "elements" not in doc:
        raise GenomeImportError("expected a genome 0.2 object with an elements map")
    elements = doc.get("elements") or {}
    if not isinstance(elements, dict):
        raise GenomeImportError("genome elements must be a map of id to element")
    notes = []
    elevations, storey_names = _storeys(doc)
    spaces = [e for e in elements.values() if e.get("type") == "space"]
    if not spaces:
        raise GenomeImportError("the genome has no spaces to draw as rooms")

    areas = {}
    room_rows = []
    for space in spaces:
        row, area, room_notes = _room_row(space, elevations)
        notes.extend(room_notes)
        if row is None:
            continue
        areas[row["id"]] = area
        room_rows.append(row)
    if not room_rows:
        raise GenomeImportError("no space survived as a room")

    ext_t, int_t = _wall_thicknesses(elements, notes)
    present = []
    for row in room_rows:
        if row["story"] not in present:
            present.append(row["story"])
    present.sort(key=lambda sid: (STORY_ORDER.get(sid, 9), sid))
    levels = _levels(present, elevations, storey_names)
    model = _skeleton(doc, room_rows, ext_t, int_t, levels, name=name, client=client)
    model["as_built"] = True
    model["import_version"] = asbuilt.IMPORT_VERSION
    # Genome +y runs from the Hocking Street face toward the pond, drawn downward
    # (street and porch at the top, garage at the left). The plan and 3D keep that frame.
    model["plan"] = {"y_down": True}

    kept = []
    for row in model["rooms"]:
        trial = copy.deepcopy(model)
        trial["rooms"] = [row]
        try:
            load_project(trial)
        except ModelError as exc:
            notes.append(f"Left out {row['id']} ({row['name']}): {exc}")
            continue
        kept.append(row)
    model["rooms"] = kept
    _drop_overlaps(model, areas, notes)
    if not model["rooms"]:
        raise GenomeImportError("every room was rejected: " + "; ".join(notes[-6:]))

    loaded = load_project(copy.deepcopy(model))
    pieces = build_walls(loaded)
    placed, skipped = _place_openings(elements, loaded, pieces, notes)
    model["openings"] = placed
    if any(room["id"] == "SP-GAR" for room in model["rooms"]):
        model.setdefault("house", {})["garage"] = "SP-GAR"
    model.update(_surveyed(doc, elevations, model["rooms"]))
    _confirm_openings(model, skipped, notes)

    report = _report(doc, model, notes, skipped, elements, ext_t, int_t)
    model["import_notes"] = report
    model["_note"] = (
        "Converted from a genome 0.2 as-built. Floors are stories. "
        "See import_notes for what the Designer schema cannot carry."
    )
    return model, report


def _storeys(doc):
    elevations = {}
    names = {}
    for building in doc.get("buildings") or []:
        for storey in building.get("storeys") or []:
            sid = storey.get("id")
            if not sid:
                continue
            elevations[sid] = _qty(storey.get("elevation"), 0.0) * IN_PER_M
            names[sid] = storey.get("name") or sid
    return elevations, names


def _room_row(space, elevations):
    notes = []
    sid = space.get("id")
    name = space.get("name") or sid or "Room"
    raw_storey = space.get("storey") or "1F"
    story = "2F" if raw_storey in SECOND_STORY else raw_storey
    boundary = space.get("boundary") or []
    if len(boundary) < 4:
        notes.append(f"Left out {sid}: fewer than 4 corners")
        return None, 0.0, notes
    pts = [(float(p[0]) * IN_PER_M, float(p[1]) * IN_PER_M) for p in boundary]
    before = poly_area(pts)
    pts = _clean_ring(pts, sid or name, notes)
    if len(pts) < 4 or poly_area(pts) < 1:
        notes.append(f"Left out {sid}: nothing left after removing walls under 6 in")
        return None, 0.0, notes
    if before > 1 and abs(poly_area(pts) - before) / before > 0.02:
        notes.append(
            f"{sid}: the outline moved by more than 2% when a segment under 6 in was removed"
        )
    height_m = _qty(space.get("height"), None)
    if height_m is None or height_m <= 0:
        ceiling = 96.0
        notes.append(f"{sid}: no ceiling height, used 8 ft")
    else:
        ceiling = height_m * IN_PER_M
    floor_z = elevations.get(raw_storey, 0.0)
    use = _use(name, space.get("usage"))
    row = {
        "id": sid,
        "name": name,
        "label": asbuilt.short_label(sid, name),
        "level": raw_storey,
        "ceiling": _in(ceiling),
        "use": use,
        "floor_level": "grade" if story == "1F" else "upper",
        "story": story,
        "floor_z": _in_signed(floor_z),
    }
    rect = _rectangle(pts)
    if rect:
        x0, y0, w, d = rect
        row["at"] = [_in(x0), _in(y0)]
        row["w"] = _in(w)
        row["d"] = _in(d)
    else:
        row["poly"] = [[_in(x), _in(y)] for x, y in pts]
    return row, poly_area(pts), notes


_use = asbuilt.room_use


def _wall_thicknesses(elements, notes):
    ext, interior = [], []
    for el in elements.values():
        if el.get("type") != "wall":
            continue
        inches = _qty(el.get("thickness"), 0) * IN_PER_M
        if inches <= 0:
            continue
        if el.get("exterior"):
            ext.append(inches)
        else:
            interior.append(inches)
    ext_ok = [t for t in ext if 3 <= t <= 18]
    int_ok = [t for t in interior if 2 <= t <= 12]
    ext_t = statistics.median(ext_ok) if ext_ok else 8.0
    int_t = statistics.median(int_ok) if int_ok else 4.5
    notes.append(
        f"Exterior thickness is one project value, {ext_t:.2f} in "
        f"(median of {len(ext_ok)} exterior walls that fit 3–18 in). "
        f"Interior default is {int_t:.2f} in. Partitions between rooms use the measured gap "
        f"when it is at most {SHARED_GAP:.0f} in."
    )
    return ext_t, int_t


def _levels(present, elevations, storey_names):
    levels = []
    for sid in present:
        if sid == "2F":
            add = elevations.get("2FA")
            bed = elevations.get("2F")
            elevation = min(v for v in (add, bed) if v is not None) if (add is not None or bed is not None) else 0.0
            note = ""
            sub = []
            if add is not None and bed is not None and abs(add - bed) > 0.2:
                note = (
                    "Two floor heights on this story: the addition level (master suite, office, brick room, baths) "
                    f"is {_ftin(add)} above the first floor and the main-block bedrooms are {_ftin(bed)}. "
                    "Pick a level to see it alone with the other one faint. The 3D view keeps both heights."
                )
                sub = [
                    {"id": "2FA", "name": f"Addition level +{_ftin(add)}", "elevation_in": round(add, 4)},
                    {"id": "2F", "name": f"Bedroom level +{_ftin(bed)}", "elevation_in": round(bed, 4)},
                ]
            name = "Second floor"
        else:
            sub = []
            elevation = elevations.get(sid, 0.0)
            name = STORY_NAMES.get(sid) or storey_names.get(sid) or sid
            note = ""
            if sid == "BSM":
                note = (
                    "Basement spaces are included. The genome has no basement wall elements, "
                    "so the walls are the project exterior thickness around those room outlines."
                )
        level = {
            "id": sid,
            "name": name,
            "elevation_in": round(elevation, 4),
            "note": note,
        }
        if sub:
            level["sublevels"] = sub
        levels.append(level)
    return levels


_ftin = asbuilt.ftin


def _skeleton(doc, rooms, ext_t, int_t, levels, name, client):
    project = doc.get("project") or {}
    prop = doc.get("property") or {}
    built = ((doc.get("extensions") or {}).get("rebuilt.asbuilt_2026_12_04") or {}).get("built_at")
    title = name or project.get("name") or "Imported house"
    address = prop.get("address") or project.get("address") or "Address not in the genome"
    above = [r for r in rooms if r["story"] != "BSM"]
    span = _span(above or rooms)
    pitch = _main_pitch(doc)
    return {
        "project": {
            "name": title,
            "client": client or "Owner",
            "address": address,
            "jurisdiction": _jurisdiction(address),
            "date": built or "2026-12-04",
            "revision": "as-built",
        },
        "trade": "house",
        "default_unit": "in",
        "walls": {
            "ext_thickness": _in(ext_t),
            "int_thickness": _in(int_t),
            "shared_gap": _in(SHARED_GAP),
        },
        "levels": levels,
        "rooms": rooms,
        "openings": [],
        "removals": [],
        "bearing": [],
        "kitchen": {},
        "baths": [],
        "roof": {
            "length": _in(max(span[0], 72)),
            "width": _in(max(span[1], 72)),
            "overhang": "12in",
            "pitch": pitch,
            "style": "gable",
            "existing_layers": 1,
        },
        "house": {
            "foundation": "basement" if any(r["story"] == "BSM" for r in rooms) else "slab",
            "wall_height": "8'-0\"",
            "stories": 2 if any(r["story"] == "2F" for r in rooms) and any(r["story"] == "1F" for r in rooms) else 1,
        },
    }


def _span(rooms):
    xs, ys = [], []
    for room in rooms:
        if "poly" in room:
            for x, y in room["poly"]:
                xs.append(_num(x))
                ys.append(_num(y))
        else:
            x0, y0 = _num(room["at"][0]), _num(room["at"][1])
            xs.extend((x0, x0 + _num(room["w"])))
            ys.extend((y0, y0 + _num(room["d"])))
    if not xs:
        return 120.0, 96.0
    return max(xs) - min(xs), max(ys) - min(ys)


def _main_pitch(doc):
    elements = doc.get("elements") or {}
    for preferred in ("R-MAIN",):
        el = elements.get(preferred)
        if el and el.get("type") == "roof":
            return max(2.0, round(_qty(el.get("pitch"), 0.5) * 12, 2))
    pitches = [
        _qty(el.get("pitch"), None) for el in elements.values()
        if el.get("type") == "roof" and _qty(el.get("pitch"), None)
    ]
    if not pitches:
        return 6
    return max(2.0, round(statistics.median(pitches) * 12, 2))


def _jurisdiction(address):
    if "canal winchester" in address.lower():
        return "Canal Winchester, OH"
    return "City of Columbus"


def _drop_overlaps(model, areas, notes):
    dropped = set()
    for _ in range(12):
        try:
            load_project(copy.deepcopy(model))
            return
        except ModelError as exc:
            match = re.search(r"rooms (\S+) and (\S+) overlap", str(exc))
            if not match:
                raise GenomeImportError(str(exc)) from exc
            a, b = match.group(1), match.group(2)
            loser = a if areas.get(a, 0) <= areas.get(b, 0) else b
            if loser in dropped:
                raise GenomeImportError(str(exc)) from exc
            dropped.add(loser)
            model["rooms"] = [room for room in model["rooms"] if room["id"] != loser]
            notes.append(f"Left out {loser}: it overlaps another room on the same story")


def _place_openings(elements, project, pieces, notes):
    walls = {el.get("id"): el for el in elements.values() if el.get("type") == "wall"}
    openings = [el for el in elements.values() if el.get("type") == "opening"]
    openings.sort(key=lambda el: el.get("id") or "")
    placed = []
    skipped = []
    accepted = []  # (piece_id, lo, hi)
    rooms_by_story = {}
    for room in project.rooms:
        rooms_by_story.setdefault(room.story, []).append(room)
    for el in openings:
        row, reason = _one_opening(el, walls, rooms_by_story, pieces, accepted, notes)
        if row is None:
            skipped.append({"id": el.get("id"), "name": el.get("name"), "reason": reason})
            continue
        placed.append(row)
    if skipped:
        notes.append(f"{len(skipped)} of {len(openings)} openings could not be placed on one wall piece")
    return placed, skipped


def _one_opening(el, walls, rooms_by_story, pieces, accepted, notes):
    kind = el.get("kind")
    if kind == "void":
        kind = "cased"
    if kind not in ("door", "window", "cased"):
        return None, f"kind {kind} is not a door, window, or cased opening"
    wall = walls.get(el.get("host"))
    if not wall:
        return None, "host wall is missing"
    axis = _wall_axis(wall)
    if axis is None:
        return None, "host wall is not square to the plan"
    raw_storey = wall.get("storey") or "1F"
    story = "2F" if raw_storey in SECOND_STORY else raw_storey
    length = math.hypot(axis["x2"] - axis["x1"], axis["y2"] - axis["y1"])
    if length < 1:
        return None, "host wall is shorter than 1 in"
    offset = _qty(el.get("offset"), 0) * IN_PER_M
    width = _qty(el.get("width"), 0) * IN_PER_M
    height = _qty(el.get("height"), 80 if kind != "window" else 48) * IN_PER_M
    sill = _qty(el.get("sill"), 0) * IN_PER_M
    if width < 1 or height < 1:
        return None, "width or height is under 1 in"
    if offset + width > length + 1.0:
        return None, "the opening runs past the end of its host wall"
    if offset < -0.5:
        return None, "the offset is before the start of the wall"
    offset = max(0.0, offset)
    p0 = _along(axis, offset)
    p1 = _along(axis, min(length, offset + width))
    if axis["axis"] == "h":
        interval = sorted((p0[0], p1[0]))
        center = axis["y1"]
    else:
        interval = sorted((p0[1], p1[1]))
        center = axis["x1"]
    thickness = _qty(wall.get("thickness"), 0.15) * IN_PER_M
    # Full-height walls are tagged with the lower story, but their upper windows
    # belong to the floor whose finish floor is near the sill.
    story_tries = [story] + [sid for sid in rooms_by_story if sid != story]
    best = None
    rejected = []
    for attempt, try_story in enumerate(story_tries):
        for room in rooms_by_story.get(try_story, []):
            sill_rel = sill - room.floor_z if attempt else sill
            if attempt and sill_rel < -6:
                continue
            if attempt:
                sill_rel = max(0.0, sill_rel)
            height_use = height
            for edge in room_edges(room):
                if edge.axis != axis["axis"]:
                    continue
                dist = abs(edge.face - center)
                face_error = min(abs(dist - thickness / 2), abs(dist), abs(dist - thickness))
                if face_error > FACE_TOL:
                    continue
                # A taped opening can run a few inches past a corner. Keep the part on this edge.
                lo = max(interval[0], edge.lo)
                hi = min(interval[1], edge.hi)
                if hi - lo < 12 or interval[0] < edge.lo - 6 or interval[1] > edge.hi + 6:
                    continue
                piece = _piece_at(pieces, room.id, edge.side, (lo + hi) / 2)
                if piece is None:
                    rejected.append("no wall piece")
                    continue
                lo = max(lo, piece.lo)
                hi = min(hi, piece.hi)
                wide = hi - lo
                if wide < 12:
                    rejected.append("straddles a corner")
                    continue
                if kind == "window" and not piece.exterior:
                    rejected.append("interior")
                    continue
                sill_box = sill_rel if kind == "window" else 0.0
                if any(pid == piece.id and lo < b - 0.05 and hi > a + 0.05 and _heights_overlap(sill_box, height, zs, zh)
                       for pid, a, b, zs, zh in accepted):
                    rejected.append("overlaps")
                    continue
                off = lo - edge.lo
                # A sill above this room's ceiling belongs on the floor above. Keep the measured height.
                above = 1 if kind == "window" and sill_rel > room.ceiling else 0
                score = (above, attempt, face_error, abs(sill_rel - (36 if kind == "window" else 0)), -wide)
                if best is None or score < best[0]:
                    best = (score, room, edge, off, wide, piece, lo, hi, height_use, sill_rel, attempt)
    if best is None:
        if "overlaps" in rejected and "head" not in rejected:
            return None, "overlaps another opening on the same wall; Designer cannot stack a transom above a door or window"
        if "head" in rejected and "overlaps" not in rejected:
            return None, "the window head is under 6 in from the ceiling and cannot shrink to fit"
        if kind == "window" and "interior" in rejected:
            return None, "the host wall is an interior partition here, and Designer only allows windows on exterior walls"
        return None, "no room edge on this story lines up with the host wall"
    _score, room, edge, off, wide, piece, lo, hi, height_use, sill = (
        best[0], best[1], best[2], best[3], best[4], best[5], best[6], best[7], best[8], best[9]
    )
    height = height_use
    accepted.append((piece.id, lo, hi, sill if kind == "window" else 0.0, height))
    row = {
        "room": room.id,
        "side": edge.side,
        "type": kind,
        "offset": _in(off),
        "width": _in(wide),
        "height": _in(height),
        "sill": _in(sill if kind == "window" else 0),
        "status": "existing",
        "label": el.get("id") or "",
        "swing": "in-left",
    }
    return row, ""


def _heights_overlap(sill_a, height_a, sill_b, height_b):
    return sill_a < sill_b + height_b - 0.5 and sill_b < sill_a + height_a - 0.5


def _confirm_openings(model, skipped, notes):
    guard = 0
    while guard <= len(model["openings"]) + 1:
        guard += 1
        try:
            project = load_project(copy.deepcopy(model))
            build_walls(project)
            return
        except ModelError as exc:
            match = re.search(r"opening (\d+)", str(exc))
            if not match:
                raise GenomeImportError(str(exc)) from exc
            index = int(match.group(1)) - 1
            if not (0 <= index < len(model["openings"])):
                raise GenomeImportError(str(exc)) from exc
            row = model["openings"].pop(index)
            skipped.append({"id": row.get("label"), "name": row.get("label"), "reason": str(exc)})
            notes.append(f"Dropped opening {row.get('label')}: {exc}")
    raise GenomeImportError("openings could not be placed")


def _wall_axis(wall):
    start, end = wall.get("start") or [0, 0], wall.get("end") or [0, 0]
    x1, y1 = float(start[0]) * IN_PER_M, float(start[1]) * IN_PER_M
    x2, y2 = float(end[0]) * IN_PER_M, float(end[1]) * IN_PER_M
    if abs(y1 - y2) <= 0.35 and abs(x2 - x1) > 1:
        return {"axis": "h", "x1": x1, "y1": y1, "x2": x2, "y2": y2}
    if abs(x1 - x2) <= 0.35 and abs(y2 - y1) > 1:
        return {"axis": "v", "x1": x1, "y1": y1, "x2": x2, "y2": y2}
    return None


def _along(axis, dist):
    length = math.hypot(axis["x2"] - axis["x1"], axis["y2"] - axis["y1"]) or 1
    t = dist / length
    return (axis["x1"] + (axis["x2"] - axis["x1"]) * t, axis["y1"] + (axis["y2"] - axis["y1"]) * t)


def _surveyed(doc, elevations, rooms):
    """Boxes, roof planes, slabs, and the real wall heights the room ceilings do not carry."""
    elements = doc.get("elements") or {}
    room_polys = {}
    for room in rooms:
        story = room.get("story") or ""
        room_polys.setdefault(story, []).append(_room_poly(room))
    components, shells, roofs, slabs = [], [], [], []
    for el in elements.values():
        kind = el.get("type")
        raw = el.get("storey") or "1F"
        story = "2F" if raw in SECOND_STORY else raw
        base = elevations.get(raw, 0.0)
        if kind == "component":
            # The genome placement point is the CENTER of the box. Designer stores the corner.
            at = (el.get("placement") or {}).get("at") or [0, 0]
            size = el.get("size") or {}
            w = _qty(size.get("w"), 0) * IN_PER_M
            d = _qty(size.get("d"), 0) * IN_PER_M
            components.append({
                "id": el.get("id"),
                "name": el.get("name") or el.get("id"),
                "kind": el.get("kind") or "other",
                "story": story,
                "x": round(float(at[0]) * IN_PER_M - w / 2, 3),
                "y": round(float(at[1]) * IN_PER_M - d / 2, 3),
                "w": round(w, 3),
                "d": round(d, 3),
                "h": round(_qty(size.get("h"), 0) * IN_PER_M, 3),
                "z": round(base + _qty(((el.get("placement") or {}).get("z") or {}).get("value"), 0) * IN_PER_M, 3),
            })
        elif kind == "wall":
            axis = _wall_axis(el)
            if not axis:
                continue
            height = _qty(el.get("height"), 0) * IN_PER_M
            z0 = base + _qty(el.get("base_offset"), 0) * IN_PER_M
            if axis["axis"] == "h":
                face, lo, hi = axis["y1"], min(axis["x1"], axis["x2"]), max(axis["x1"], axis["x2"])
            else:
                face, lo, hi = axis["x1"], min(axis["y1"], axis["y2"]), max(axis["y1"], axis["y2"])
            shells.append({
                "id": el.get("id"),
                "name": el.get("name") or el.get("id"),
                "story": story,
                "axis": axis["axis"],
                "face": round(face, 3),
                "lo": round(lo, 3),
                "hi": round(hi, 3),
                "t": round(_qty(el.get("thickness"), 0) * IN_PER_M, 3),
                "z0": round(z0, 3),
                "z1": round(z0 + height, 3),
                "exterior": bool(el.get("exterior")),
                "material": el.get("material") or "",
            })
        elif kind == "roof":
            roofs.append({
                "id": el.get("id"),
                "name": el.get("name") or el.get("id"),
                "story": story,
                "form": el.get("form") or "gable",
                "footprint": [[round(float(x) * IN_PER_M, 3), round(float(y) * IN_PER_M, 3)] for x, y in el.get("footprint") or []],
                "edges": list(el.get("edge_roles") or []),
                "pitch": round(_qty(el.get("pitch"), 0.5) * 12, 3),
                "plate_z": round(_qty(el.get("plate_height"), 0) * IN_PER_M, 3),
                "overhang": round(_qty(el.get("overhang"), 0) * IN_PER_M, 3),
                "rake_overhang": round(_qty(el.get("rake_overhang"), 0) * IN_PER_M, 3),
            })
        elif kind == "slab":
            poly = [[float(x) * IN_PER_M, float(y) * IN_PER_M] for x, y in el.get("boundary") or []]
            if len(poly) < 3:
                continue
            xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
            rings = room_polys.get(story, [])
            inside = 0
            samples = 0
            for i in range(6):
                for j in range(6):
                    x = min(xs) + (max(xs) - min(xs)) * (i + 0.5) / 6
                    y = min(ys) + (max(ys) - min(ys)) * (j + 0.5) / 6
                    samples += 1
                    if any(_inside(x, y, ring) for ring in rings):
                        inside += 1
            # A floor slab under the rooms is already the room plate. Keep patio, portico, and other slabs outside the rooms.
            if samples and inside / samples > 0.5:
                continue
            top = base + _qty(el.get("top_offset"), 0) * IN_PER_M
            slabs.append({
                "id": el.get("id"),
                "name": el.get("name") or el.get("id"),
                "story": story,
                "poly": [[round(x, 3), round(y, 3)] for x, y in poly],
                "z": round(top, 3),
                "thickness": round(_qty(el.get("thickness"), 0.1) * IN_PER_M, 3),
            })
    return {"components": components, "shell_walls": shells, "roofs": roofs, "slabs": slabs}


def _room_poly(room):
    if "poly" in room:
        return [(_num(x), _num(y)) for x, y in room["poly"]]
    x0, y0 = _num(room["at"][0]), _num(room["at"][1])
    w, d = _num(room["w"]), _num(room["d"])
    return [(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)]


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


def _report(doc, model, notes, skipped, elements, ext_t, int_t):
    counts = Counter()
    for el in elements.values():
        if el.get("type") == "component":
            counts[el.get("kind") or "component"] += 1
        elif el.get("type") in ("roof", "slab", "stair"):
            counts[el["type"]] += 1
    standing = [
        "Surveyed boxes (stairs, treads, railings, posts, screens, chimneys, trim, fixtures, equipment) are axis-aligned. "
        "The genome stores no rotation. z is the storey elevation plus the genome z.",
        "Each roof is its own plane from its footprint, pitch, and plate. Edge roles pick the eave and the ridge.",
        "Slabs whose middle sits inside a room are that room's floor. Patio and portico slabs are drawn on their own.",
        "The genome has basement spaces, slabs, and stair treads, and no basement wall elements, so those walls use the exterior thickness.",
        "In this genome +y runs from the Hocking Street face toward the pond. The plan draws +y downward, so the street "
        "and porch are at the top and the north arrow points at Hocking St (a site-plan convention, not a compass bearing).",
        "Surveyed boxes are placed by their center in the genome; Designer stores the corner.",
        "A void opening is a cased opening. Prices are the sample book and the quote stays a draft.",
        f"Wall thickness defaults: exterior {ext_t:.2f} in, interior {int_t:.2f} in, shared gap {SHARED_GAP:.0f} in. "
        f"Components in the genome: {dict(counts)}.",
    ]
    by_story = Counter(room["story"] for room in model["rooms"])
    return {
        "schema": doc.get("schema_version"),
        "name": model["project"]["name"],
        "rooms_by_story": dict(by_story),
        "openings_placed": len(model["openings"]),
        "openings_skipped": skipped,
        "notes": notes,
        "approximations": standing,
    }


def _clean_ring(pts, label, notes):
    pts = _dedupe(pts)
    pts = _ccw(pts)
    guard = 0
    while guard < 40:
        guard += 1
        n = len(pts)
        if n < 4:
            break
        short = None
        for i in range(n):
            if _dist(pts[i], pts[(i + 1) % n]) < MIN_EDGE - 0.05:
                short = i
                break
        if short is None:
            break
        i = short
        a, b = pts[i], pts[(i + 1) % n]
        prev, nxt = pts[(i - 1) % n], pts[(i + 2) % n]
        before, after = _dist(prev, a), _dist(b, nxt)
        vertical = abs(a[0] - b[0]) <= AXIS_TOL and abs(a[1] - b[1]) > AXIS_TOL
        horizontal = abs(a[1] - b[1]) <= AXIS_TOL and abs(a[0] - b[0]) > AXIS_TOL
        if vertical and abs(prev[1] - a[1]) <= AXIS_TOL and abs(b[1] - nxt[1]) <= AXIS_TOL:
            if before >= after:
                target = a[1]
                pts[(i + 1) % n] = (b[0], target)
                pts[(i + 2) % n] = (nxt[0], target)
            else:
                target = b[1]
                pts[(i - 1) % n] = (prev[0], target)
                pts[i] = (a[0], target)
            notes.append(f"{label}: removed a {_dist(a, b):.2f} in jog by aligning it to the longer wall")
        elif horizontal and abs(prev[0] - a[0]) <= AXIS_TOL and abs(b[0] - nxt[0]) <= AXIS_TOL:
            if before >= after:
                target = a[0]
                pts[(i + 1) % n] = (target, b[1])
                pts[(i + 2) % n] = (target, nxt[1])
            else:
                target = b[0]
                pts[(i - 1) % n] = (target, prev[1])
                pts[i] = (target, a[1])
            notes.append(f"{label}: removed a {_dist(a, b):.2f} in jog by aligning it to the longer wall")
        else:
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy) or 1.0
            scale = MIN_EDGE / length
            pts[(i + 1) % n] = (a[0] + dx * scale, a[1] + dy * scale)
            notes.append(f"{label}: lengthened a {length:.2f} in wall to 6 in")
        pts = _merge_collinear(_dedupe(pts))
        pts = _ccw(pts)
    return pts


def _dedupe(pts):
    out = []
    for point in pts:
        if not out or _dist(out[-1], point) > 0.05:
            out.append((float(point[0]), float(point[1])))
    if len(out) >= 2 and _dist(out[0], out[-1]) <= 0.05:
        out.pop()
    return out


def _ccw(pts):
    n = len(pts)
    area2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    if area2 < 0:
        return list(reversed(pts))
    return pts


def _merge_collinear(pts):
    if len(pts) < 5:
        return pts
    out = []
    n = len(pts)
    for i in range(n):
        prev, cur, nxt = pts[(i - 1) % n], pts[i], pts[(i + 1) % n]
        cross = (cur[0] - prev[0]) * (nxt[1] - cur[1]) - (cur[1] - prev[1]) * (nxt[0] - cur[0])
        same_x = abs(prev[0] - cur[0]) <= AXIS_TOL and abs(cur[0] - nxt[0]) <= AXIS_TOL
        same_y = abs(prev[1] - cur[1]) <= AXIS_TOL and abs(cur[1] - nxt[1]) <= AXIS_TOL
        if abs(cross) < 1.0 and (same_x or same_y):
            continue
        out.append(cur)
    return out if len(out) >= 4 else pts


def _rectangle(pts):
    if len(pts) != 4:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    if x1 - x0 < MIN_EDGE or y1 - y0 < MIN_EDGE:
        return None
    corners = {(round(p[0], 2), round(p[1], 2)) for p in pts}
    need = {
        (round(x0, 2), round(y0, 2)),
        (round(x1, 2), round(y0, 2)),
        (round(x1, 2), round(y1, 2)),
        (round(x0, 2), round(y1, 2)),
    }
    if corners != need:
        return None
    return x0, y0, x1 - x0, y1 - y0


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _qty(node, default=0.0):
    if node is None:
        return default
    if isinstance(node, dict):
        if node.get("value") is None:
            return default
        return float(node["value"])
    try:
        return float(node)
    except (TypeError, ValueError):
        return default


def _in(value):
    return f"{float(value):.4f}in"


def _in_signed(value):
    value = float(value)
    if value < 0:
        return "-" + _in(-value)
    return _in(value)


def _num(text):
    """Inch string back to a float, for the footprint only. Values are already in inches."""
    return float(str(text).lower().replace("in", "").replace('"', "").strip())


def load_new_project(model, base_url, email, password, timeout=180):
    """POST the model to /api/projects/import. Always creates a project. Never updates one."""
    base = base_url.rstrip("/")
    token = _request(base + "/api/auth/login", {"email": email, "password": password}, timeout=timeout)["token"]
    body = _request(
        base + "/api/projects/import",
        {"model": model},
        token=token,
        timeout=timeout,
    )
    return body


def _request(url, payload, token=None, timeout=180):
    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:800]
        raise GenomeImportError(f"{url} returned {exc.code}: {detail}") from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description="Convert a genome 0.2 file into a Designer project, and optionally load it as a new project.")
    parser.add_argument("genome", nargs="?", help="genome JSON to convert")
    parser.add_argument("-o", "--output", help="write the Designer project here")
    parser.add_argument("--name", help="project name (title block)")
    parser.add_argument("--client", help="client name (title block)")
    parser.add_argument("--load", help="POST this Designer JSON to a running instance as a new project")
    parser.add_argument("--base-url", default=os.environ.get("DESIGNER_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--email", default=os.environ.get("DESIGNER_EMAIL", ""))
    parser.add_argument("--password", default=os.environ.get("DESIGNER_PASSWORD", ""))
    args = parser.parse_args(argv)

    model = None
    if args.genome:
        with open(args.genome, encoding="utf-8") as handle:
            doc = json.load(handle)
        model, report = genome_to_project(doc, name=args.name, client=args.client)
        print(
            f"converted {report['name']}: rooms {report['rooms_by_story']}, "
            f"openings {report['openings_placed']} placed, {len(report['openings_skipped'])} skipped"
        )
        if args.output:
            _write(args.output, model)
            print(f"wrote {args.output}")
    if args.load:
        path = args.load
        if model is not None and args.genome and not os.path.exists(path):
            loaded = model
        else:
            with open(path, encoding="utf-8") as handle:
                loaded = json.load(handle)
        if not args.email or not args.password:
            raise SystemExit("Set --email and --password (or DESIGNER_EMAIL and DESIGNER_PASSWORD) to load a project.")
        body = load_new_project(loaded, args.base_url, args.email, args.password)
        project = body.get("project") or {}
        print(f"created project {project.get('id')} {project.get('name')}")
        print(f"open {args.base_url.replace(':8000', ':3000')}/projects/{project.get('id')}")
        return
    if model is None and not args.load:
        parser.error("give a genome file to convert, or --load a Designer JSON")


def _write(path, model):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(model, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
