"""Full-house trade (exploratory, added for the full-house run).

Single-story new construction built from rooms and walls. This is a thin layer to FIND gaps,
not a house engine: it reuses the wall geometry, plan, roof and quote code, and adds simple
foundation, elevation, wall-section, electrical/plumbing and schedule sheets.
"""
import math
from .trades import chk, tk, juris, roof as roof_trade, kitchen as kitchen_trade, FROST
from .model import poly_area
from .units import fmt_ftin
from .sheet import (View, INK, DARK, MUTED, POCHE, ACCENT, PT, FIELD_X0, FIELD_Y0, FIELD_X1, FIELD_Y1,
                    pick_scale, view_title, scale_bar, draw_table)
from . import render

M = 0.30 * PT

def _abs_pos(project, o):
    """Opening centre line in absolute model coords along its wall."""
    r = next(x for x in project.rooms if x.id == o.room)
    xs = [q[0] for q in r.poly]; ys = [q[1] for q in r.poly]
    if o.side in ("S", "N"):
        return min(xs) + o.offset, min(xs) + o.offset + o.width, (min(ys) if o.side == "S" else max(ys))
    return min(ys) + o.offset, min(ys) + o.offset + o.width, (min(xs) if o.side == "W" else max(xs))

def ext_openings(project, pieces):
    out = []
    for p in pieces:
        if p.exterior:
            for (o, lo, hi) in p.openings:
                out.append((p, o))
    return out

def outline(pieces):
    ext = [p for p in pieces if p.exterior]
    xs, ys = [], []
    for p in ext:
        x0, y0, x1, y1 = p.rect()
        xs += [x0, x1]; ys += [y0, y1]
    return min(xs), min(ys), max(xs), max(ys)

def egress_ok(o, grade=True):
    net = (o.width - 4) * (o.height / 2 - 3) / 144
    return net >= (5.0 if grade else 5.7) and o.sill <= 44 and o.width - 4 >= 20 and o.height / 2 - 3 >= 24, net

def _explicit_roofs(project):
    """Surveyed roof planes, folded into the same rinfo keys a single gable uses.

    The sample price book prices these codes. The numbers are still placeholders.
    """
    roofs = project.raw.get("roofs") or []
    roof_sf = eave = rake = ridge = gable_sf = 0.0
    pitches = []
    for roof in roofs:
        pitch = float(roof.get("pitch") or 6)
        pitches.append(pitch)
        fp = roof.get("footprint") or []
        n = len(fp)
        if n < 3:
            continue
        area = abs(sum(fp[i][0] * fp[(i + 1) % n][1] - fp[(i + 1) % n][0] * fp[i][1] for i in range(n))) / 2
        factor = math.sqrt(1 + (pitch / 12) ** 2)
        roles = roof.get("edges") or []
        ov = float(roof.get("overhang") or 0)
        rake_ov = float(roof.get("rake_overhang") or 0)
        extra = perim_eave = perim_rake = 0.0
        eave_edges = []
        for i in range(n):
            a, b = fp[i], fp[(i + 1) % n]
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            role = roles[i] if i < len(roles) else ""
            if role in ("eave", "flush-eave"):
                perim_eave += length
                if role == "eave":
                    extra += length * ov
                eave_edges.append((a, b, length))
            elif role == "rake":
                perim_rake += length
                extra += length * rake_ov
        roof_sf += (area + extra) / 144 * factor
        eave += perim_eave / 12
        rake += perim_rake / 12
        if (roof.get("form") or "gable") == "gable" and eave_edges:
            ridge += sum(edge[2] for edge in eave_edges) / len(eave_edges)
            span = _span_across(fp, eave_edges[0])
            rise = (span / 2 if len(eave_edges) >= 2 else span) * pitch / 12
            gable_sf += span * rise / 144
    sq = roof_sf / 100
    low = min(pitches) if pitches else 0
    T = [tk("SHINGLE", f"Architectural shingles on {len(roofs)} surveyed planes incl. 10% waste", sq * 1.10, "sq", f"{roof_sf:.0f} sf x 1.10 / 100"),
         tk("UNDERLAY", "Synthetic underlayment", roof_sf / 1000, "roll", "10 sq rolls"),
         tk("ICE", "Ice and water shield at eaves", eave * 3 / 200, "roll", "eaves x 3 ft / 200 sf rolls"),
         tk("DRIP", "Drip edge", eave + rake, "lf", "eaves + rakes"),
         tk("STARTER", "Starter strip", eave + rake, "lf", "eaves + rakes"),
         tk("RIDGECAP", "Ridge cap", ridge / 12, "lf", "gable ridges"),
         tk("RIDGEVENT", "Ridge vent", ridge / 12, "lf", "gable ridges")]
    note = f"{len(roofs)} roof planes from the survey"
    if low and low < 2:
        note += f"; the low slope is {low:.2f}:12 and needs a membrane, not shingles"
    C = [chk("warn", note + ". Prices are sample-book placeholders.", "RCO R905.2.2")]
    rinfo = {"sq": sq, "waste": 1.10, "roof_sf": roof_sf, "eave_lf": eave, "rake_lf": rake, "ridge": ridge,
             "Lo": max(ridge, 24), "Wo": 144.0, "rise": gable_sf, "slope_factor": 1, "hips_lf": 0}
    return T, C, rinfo

def _span_across(fp, eave):
    a, b, _length = eave
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy) or 1
    px, py = -dy / length, dx / length
    return max(abs((x - a[0]) * px + (y - a[1]) * py) for x, y in fp)

def house(project, pieces):
    h = project.raw.get("house", {})
    from .units import parse_length
    wall_h = parse_length(h.get("wall_height", "8'-0\""), "ft", "house.wall_height")[0]
    gar_id = h.get("garage")
    found = h.get("foundation", "slab")
    T, C, S = [], [], []
    living = [r for r in project.rooms if r.id != gar_id]
    gar = next((r for r in project.rooms if r.id == gar_id), None)
    net_sf = sum(poly_area(r.poly) for r in living) / 144
    # gross conditioned area: outer outline of the living rooms only
    lx = [q[0] for r in living for q in r.poly]; ly = [q[1] for r in living for q in r.poly]
    gross_sf = (max(lx) - min(lx) + 2 * project.ext_t) * (max(ly) - min(ly) + 2 * project.ext_t) / 144
    ext = [p for p in pieces if p.exterior]
    ext_lf = sum(p.hi - p.lo + p.ext_lo + p.ext_hi for p in ext) / 12
    part = [p for p in pieces if not p.exterior]
    part_lf = sum(p.hi - p.lo for p in part) / 12
    gar_sf = poly_area(gar.poly) / 144 if gar else 0
    eo = ext_openings(project, pieces)
    open_sf = sum(o.width * o.height for (_p, o) in eo) / 144
    wall_sf = ext_lf * wall_h / 12
    ceil_sf = net_sf
    story_ids = sorted({r.story for r in project.rooms if r.story})
    if story_ids:
        # Each story has its own footprint and its own ceiling. A single bounding box would
        # count stacked floors once and stretch every wall to one height.
        gross_sf = 0.0
        wall_sf = 0.0
        for sid in story_ids:
            group = [r for r in living if r.story == sid]
            if not group:
                continue
            xs = [q[0] for r in group for q in r.poly]
            ys = [q[1] for r in group for q in r.poly]
            gross_sf += (max(xs) - min(xs) + 2 * project.ext_t) * (max(ys) - min(ys) + 2 * project.ext_t) / 144
            ids = {r.id for r in group}
            lf = sum((p.hi - p.lo + p.ext_lo + p.ext_hi) / 12 for p in ext if any(ref[0] in ids for ref in p.refs))
            wall_sf += lf * max(r.ceiling for r in group) / 12
        if ext_lf:
            wall_h = wall_sf / ext_lf * 12
        ceil_sf = net_sf
    # --- checks
    C.append(chk("pass" if 1350 <= gross_sf <= 1650 else "warn", f"Conditioned area {gross_sf:,.0f} sf gross ({net_sf:,.0f} sf net of walls); target about 1,500 sf.", "program"))
    for r in living:
        xs = [q[0] for q in r.poly]; ys = [q[1] for q in r.poly]
        mn = min(max(xs) - min(xs), max(ys) - min(ys)); a = poly_area(r.poly) / 144
        if r.use == "bedroom":
            ok = a >= 70 and mn >= 84
            C.append(chk("pass" if ok else "fail", f"{r.name}: {a:.0f} sf, least dimension {fmt_ftin(mn)} (70 sf and 7 ft min).", "RCO R304.1, R304.2"))
            closet = any("closet" in x.name.lower() for x in project.rooms)
            if not closet:
                pass
        if r.name.lower().startswith("hall"):
            C.append(chk("pass" if mn >= 36 else "fail", f"{r.name} width {fmt_ftin(mn)} (36in min).", "RCO R311.6"))
        if r.ceiling < 84:
            C.append(chk("fail", f"{r.name} ceiling {fmt_ftin(r.ceiling)} is under 7 ft.", "RCO R305.1"))
    C.append(chk("warn", "No closets are modeled; bedrooms usually need one to be sold as bedrooms, and the app has no closet or storage room type.", "program"))
    C.append(chk("warn", "Primary bath opens to the hall, not the primary bedroom. The app can't check room-to-room access (no circulation check).", "design review"))
    if gar:
        C.append(chk("flag", "Garage/dwelling separation: 1/2in gypsum on the garage side of shared walls, and on the ceiling if there's habitable space above; ducts in the garage must be steel. Confirm with the plan reviewer.", "RCO R302.6, R302.5.2"))
        doors = [o for o in project.openings if o.kind == "door" and "garage" in (o.label or "").lower()]
        C.append(chk("pass" if doors else "fail", "House-to-garage door: solid wood or steel 1-3/8in, or 20-minute rated, self-closing." + (" Shown on the schedule." if doors else " Not shown."), "RCO R302.5.1"))
    C.append(chk("pass", f"Smoke alarms placed in each bedroom and the hall outside them, interconnected; CO alarm outside the bedrooms (attached garage).", "RCO R314.3, R315.2"))
    frost = FROST.get(project.meta.get("jurisdiction"))
    C.append(chk("pass" if frost else "flag", f"Footings to frost depth: {frost}in (City of Columbus)." if frost else "Frost depth to be confirmed with the building department.", "RCO R403.1.4"))
    C.append(chk("flag", "Roof trusses: design drawings by the truss manufacturer, sealed by their engineer, are required with the permit (house and garage trusses).", "RCO R802.10.1"))
    C.append(chk("flag", "Energy code: insulation, window U-factors and air sealing must show compliance (prescriptive table or REScheck). Values are not set in this tool.", "RCO Chapter 11"))
    C.append(chk("flag", "HVAC: equipment and duct sizing need Manual J/S/D load calcs; not modeled.", "RCO M1401.3"))
    C.append(chk("flag", "Site plan, setbacks, lot coverage and driveway are not drawn; a survey and Columbus zoning review are needed.", "Columbus Zoning Code Title 33"))
    C.append(chk("flag", "Water and sewer tap fees are carried from the Columbus DPU schedules (effective 4/1/2026); lot frontage and service lengths are assumed until there's a survey.", "Columbus DPU"))
    # windows: egress handled in common_checks; light and vent
    for r in living:
        wins = [o for o in project.openings if o.room == r.id and o.kind in ("window",)]
        doors_ext = [o for (_p, o) in eo if o.room == r.id and o.kind == "door" and o.width >= 60]
        glaze = sum(o.width * o.height for o in wins + doors_ext) / 144
        a = poly_area(r.poly) / 144
        if r.use == "bedroom" or "living" in r.name.lower():
            C.append(chk("pass" if glaze >= 0.08 * a else "fail", f"{r.name}: glazing {glaze:.1f} sf vs {0.08*a:.1f} sf (8% of floor area).", "RCO R303.1"))
        if "bath" in r.name.lower():
            C.append(chk("pass", f"{r.name}: exhaust fan to outdoors (50 cfm intermittent) carried in the takeoff.", "RCO R303.3, M1505.4"))
    # --- takeoff
    if project.raw.get("roofs"):
        roof_T, roof_C, rinfo = _explicit_roofs(project)
        C += roof_C
    else:
        roof_T, roof_C, _rs, rinfo = roof_trade(project, pieces)
        roof_T = [t for t in roof_T if t["code"] not in ("TEAROFF", "DUMP20")]
        C += [c for c in roof_C if "layer" not in c["text"]]
    kT, kC, _ks = kitchen_trade(project, pieces)[:3]
    kT = [t for t in kT if t["code"] in ("CABBASE", "CABUP", "CABISL", "QUARTZ", "SPLASH")]
    C += [c for c in kC if "Aisle" in c["text"] or "clear" in c["text"].lower()]
    T += house_takeoff(project, pieces, rinfo, kT, wall_h, gar, living, net_sf, gross_sf, gar_sf, ext_lf, part_lf, eo, open_sf, wall_sf, ceil_sf)
    groof = garage_roof(project, pieces, gar)
    baths = [r for r in living if "bath" in r.name.lower()]
    tail = ["Kitchen cabinets and quartz tops, LVP and tile floors, drywall and paint, 200A electrical, plumbing, gas furnace and central AC.",
            "City of Columbus building and trade permits, water and sewer tap fees, survey and plot plan, energy report, truss drawings, driveway, walk and stoop, landscaping and appliance allowances.",
            "NOT included: the lot; rock, unsuitable soil or dewatering; tree removal beyond the site-prep allowance; AEP Ohio and Columbia Gas service charges; driveway approach / right-of-way permit fee (not verified); window coverings; washer and dryer; low-voltage, security and data; fencing; financing, closing and HOA dues."]
    if story_ids:
        S += [f"As-built record of a {len(story_ids)}-level house, about {gross_sf:,.0f} sf gross ({net_sf:,.0f} sf of rooms)" + (f", with a {gar_sf:,.0f} sf garage wing." if gar else "."),
              f"Exterior walls follow each floor's ceiling. Roof area is the sum of the surveyed planes, {rinfo['sq']:.1f} squares. Prices are sample-book placeholders, not a bid."] + tail
    else:
        S += [f"Build a new single-story {len([r for r in living if r.use=='bedroom'])} bed / {len(baths)} bath ranch, about {gross_sf:,.0f} sf, on a {found} foundation" + (", with an attached 2-car garage." if gar else "."),
              f"2x6 exterior walls, {rinfo['sq'] + (groof['sq'] if groof else 0):.0f}-square {project.roof.get('pitch', 6)}:12 truss roof (house plus a separate lower garage gable), vinyl siding, vinyl windows."] + tail
    info = dict(rinfo); info.update({"wall_h": wall_h, "gross_sf": gross_sf, "net_sf": net_sf, "ext_lf": ext_lf, "part_lf": part_lf, "found": found, "gar": gar_id,
                                     "gar_sf": gar_sf, "garage_roof": groof, "rec": receptacles(project, pieces), "lights": light_points(project)})
    return T, C, S, info

def tw(code, desc, net, unit, basis, waste=0.0):
    """Takeoff line with waste: qty = net x (1 + waste); net and waste are kept for the takeoff document."""
    t = tk(code, desc, net * (1 + waste), unit, basis + (f"; +{waste*100:.0f}% waste" if waste else ""))
    t["net"] = round(net, 2); t["waste"] = waste
    return t

def garage_roof(project, pieces, gar):
    """Separate lower gable over the garage, ridge parallel to the house; it butts the house's gable wall.

    Surveyed roofs (project.roofs) already include the garage plane, so this east-wing
    gable is not added again. A house with no roof list keeps the original east-wing math.
    """
    if not gar or project.raw.get("roofs"):
        return None
    from .units import parse_length
    g = project.raw.get("house", {}).get("garage_roof") or {}
    pitch = float(g.get("pitch", project.roof.get("pitch", 6)))
    ov = parse_length(g.get("overhang", "12in"), "ft", "garage_roof.overhang")[0] if g.get("overhang") else 12.0
    gx = [q[0] for q in gar.poly]; gy = [q[1] for q in gar.poly]
    living = [r for r in project.rooms if r.id != gar.id]
    hx1 = max(q[0] for r in living for q in r.poly) + project.ext_t        # house outer east face
    X0, X1 = hx1, max(gx) + project.ext_t; Y0, Y1 = min(gy) - project.ext_t, max(gy) + project.ext_t
    Lw, Ww = X1 - X0, Y1 - Y0
    Lo, Wo = Lw + ov, Ww + 2 * ov                                          # no overhang where it meets the house
    sf_ = math.sqrt(1 + (pitch / 12) ** 2)
    roof_sf = Lo * Wo / 144 * sf_
    rake = (Wo / 2) * sf_ / 12
    return {"x0": X0, "x1": X1 + ov, "y0": Y0 - ov, "y1": Y1 + ov, "Lw": Lw, "Ww": Ww, "Lo": Lo, "Wo": Wo, "pitch": pitch, "ov": ov,
            "roof_sf": roof_sf, "sq": roof_sf / 100, "ridge": Lo, "eave_lf": 2 * Lo / 12, "rake_lf": 2 * rake, "wall_flash_lf": 2 * (Ww / 2) * sf_ / 12,
            "rise": (Wo / 2) * pitch / 12, "slope_factor": sf_, "trusses": math.ceil(Lw / 24) + 1, "plate": None}

def light_points(project):
    """Ceiling light points: 6 recessed + 2 island pendants in the kitchen/great room, 2 in the hall and garage, 1 elsewhere."""
    pts = []
    isl = (project.kitchen or {}).get("island")
    for rm in project.rooms:
        xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
        X0, Y0, X1, Y1 = min(xs), min(ys), max(xs), max(ys); nm = rm.name.lower()
        if "kitchen" in nm:
            pts += [(rm.id, X0 + (X1 - X0) * i / 4, Y0 + (Y1 - Y0) * j / 3, "recessed") for i in (1, 2, 3) for j in (1, 2)]
            if isl and isl["room"] == rm.id:
                ix, iy = X0 + isl["x"], Y0 + isl["y"]
                pts += [(rm.id, ix + isl["w"] * f, iy + isl["d"] / 2, "pendant") for f in (0.3, 0.7)]
        elif nm.startswith("hall") or "garage" in nm:
            pts += [(rm.id, X0 + (X1 - X0) * f, (Y0 + Y1) / 2, "surface") for f in (0.3, 0.7)]
        else:
            pts.append((rm.id, (X0 + X1) / 2, (Y0 + Y1) / 2, "surface"))
    return pts

def house_takeoff(project, pieces, rinfo, kT, wall_h, gar, living, net_sf, gross_sf, gar_sf, ext_lf, part_lf, eo, open_sf, wall_sf, ceil_sf):
    """Every quantity for the whole-house quote, by trade, with how it was measured and the waste carried."""
    site = project.raw.get("site", {})
    groof = garage_roof(project, pieces, gar)
    x0, y0, x1, y1 = outline(pieces)
    foot_sf = (x1 - x0) * (y1 - y0) / 144
    dist_sf = (x1 - x0 + 240) * (y1 - y0 + 240) / 144            # footprint + 10 ft all round
    perim_dist = 2 * ((x1 - x0 + 240) + (y1 - y0 + 240)) / 12
    gx = [q[0] for q in gar.poly] if gar else [0]; gy = [q[1] for q in gar.poly] if gar else [0]
    liv_perim = ext_lf - (((max(gx) - min(gx)) + 2 * (max(gy) - min(gy))) / 12 + 3 * project.ext_t / 12 if gar else 0)
    wins = [o for (_p, o) in eo if o.kind == "window"]
    win_sf = sum(o.width * o.height for o in wins) / 144
    ext_doors = [o for (_p, o) in eo if o.kind == "door"]
    ohd = [o for o in ext_doors if o.width >= 120]
    patio = [o for o in ext_doors if 60 <= o.width < 120]
    garsvc = [o for o in ext_doors if o.width < 60 and gar and o.room == gar.id]
    entry = [o for o in ext_doors if o.width < 60 and not (gar and o.room == gar.id)]
    ext_ids = {id(o) for o in ext_doors}
    int_doors = [o for o in project.openings if o.kind == "door" and id(o) not in ext_ids]
    fire = [o for o in int_doors if "garage" in (o.label or "").lower()]
    intd = [o for o in int_doors if o not in fire]
    bedrooms = [r for r in living if r.use == "bedroom"]
    baths = project.baths or []
    fx = [f for b in baths for f in b["fixtures"]]
    n = lambda t: sum(1 for f in fx if f.get("type") == t)
    bath_sf = sum(poly_area(r.poly) for r in living if "bath" in r.name.lower()) / 144
    lau_sf = sum(poly_area(r.poly) for r in living if "laundry" in r.name.lower()) / 144
    dry_sf = net_sf - bath_sf - lau_sf
    shower_wall = sum((f["width"] + f["depth"]) * 84 / 144 for f in fx if f.get("type") == "shower")
    tub_wall = sum((f["width"] + 2 * f["depth"]) * (84 - 18) / 144 for f in fx if f.get("type") == "tub")
    pan_sf = sum(f["width"] * f["depth"] / 144 for f in fx if f.get("type") == "shower")
    vanity_lf = sum(f.get("width", 0) for f in fx if f.get("type") == "vanity") / 12
    kit = project.kitchen or {}
    has_kit = bool(kit.get("base_runs"))
    plumb_fx = n("toilet") + n("vanity") + n("shower") + n("tub") + (1 if has_kit else 0) + (1 if has_kit else 0) + 1 + (1 if has_kit else 0)
    rec = receptacles(project, pieces)
    counter = sum(math.ceil(r["length"] / 48) + 1 for r in kit.get("base_runs", [])) + (1 if kit.get("island") else 0)
    gfci_dev = (2 if has_kit else 0) + len(baths) + (1 if lau_sf else 0) + (1 if gar else 0) + 2
    recept = rec["n_all"] + counter - gfci_dev
    lights = light_points(project)
    n_sw = sum(1 for o in project.openings if o.kind == "door" and o.width < 120) + 4      # + 3-ways at hall ends, garage, exterior
    ded = (7 if has_kit else 0) + 2 + len(baths) + 1 + 1 + (1 if ohd else 0) + (1 if gar else 0)
    regs = sum(3 if "kitchen" in r.name.lower() else (0 if "linen" in r.name.lower() or r.name.lower().startswith("hall") else 1) for r in living) + 2
    gar_wall_shared = (max(gy) - min(gy)) / 12 if gar else 0
    dw_sf = ext_lf * wall_h / 12 - (gar_wall_shared * 0) + part_lf * wall_h / 12 * 2 + ceil_sf
    if gar:   # garage walls are not in the house drywall figure: remove garage exterior wall inside faces from ext_lf share
        gar_ext_lf = ((max(gx) - min(gx)) + 2 * (max(gy) - min(gy))) / 12
        dw_sf -= gar_ext_lf * wall_h / 12
    gar_gyp = (gar_wall_shared * wall_h / 12 + gar_sf) if gar else 0
    trim_lf = sum(((max(q[0] for q in r.poly) - min(q[0] for q in r.poly)) + (max(q[1] for q in r.poly) - min(q[1] for q in r.poly))) * 2 for r in living) / 12 \
              - sum(o.width for o in project.openings if o.kind in ("door", "cased")) / 12 + (len(intd) + len(fire)) * 17 * 2 / 12 + len(entry + patio) * 17 / 12
    ice_rows = 1
    sq_house, sq_gar = rinfo["sq"] * rinfo["waste"], (groof["sq"] * 1.10 if groof else 0)
    drv, walk, stoop = site.get("driveway_sf", 0), site.get("walk_sf", 0), site.get("stoop_sf", 0)
    front = site.get("frontage_ft", 0)
    G = "garage" if gar else ""
    T = [
        # 01 permits, fees, soft costs
        tw("PERMITBLD", "Columbus building permit, new 1-3 family (includes plan review and 6 inspections)", 1, "ea", "1 per house"),
        tw("PERMITMEP", "Columbus electrical, plumbing and mechanical permits", 3, "ea", "1 per trade (assumed separate permits)"),
        tw("WCAP", "Water system capacity charge, 5/8in meter, inside Columbus", 1, "ea", "1 per service"),
        tw("WMETER", "Water meter charge, 5/8in", 1, "ea", "1 per service"),
        tw("WFRONT", "Water front-footage charge (if the lot was never assessed)", front, "lf", "lot frontage, ASSUMED (no survey)"),
        tw("SPERMIT", "Sanitary sewer permit", 1, "ea", "1 per lot"),
        tw("SCAP", "Sewer system capacity charge, 3/4in standard residential", 1, "ea", "1 per service"),
        tw("SFRONT", "Sewer front-footage charge (if the lot was never assessed)", front, "lf", "lot frontage, ASSUMED (no survey)"),
        tw("SURVEY", "Boundary survey, plot plan and stake-out", 1, "ea", "1 per lot"),
        tw("ENERGY", "Energy compliance report (REScheck) and blower-door test", 1, "ea", "1 per house"),
        tw("TRUSSENG", "Sealed truss design drawings (house + garage)", 1, "ea", "1 set"),
        tw("PELETTER", "PE letter (garage door header / foundation, if the reviewer asks)", 1, "ea", "allowance for 1 letter"),
        # 01 general conditions
        tw("SUPER", "Site supervision", 18, "wk", "18-week schedule, single-story slab ranch (assumed)"),
        tw("TEMPPOWER", "Temporary power pole and service", 1, "ea", "1 per job"),
        tw("PORTAJOHN", "Portable toilet", 5, "mo", "18 weeks rounded up"),
        tw("DUMP20", "Dumpster, 20 yd, haul and fees", math.ceil(gross_sf / 400), "ea", "1 per 400 sf conditioned (rule of thumb)"),
        tw("CLEAN", "Rough and final cleaning", gross_sf + gar_sf, "sf", "conditioned + garage floor area"),
        tw("BRISK", "Builder's risk insurance", 1, "ea", "% of hard cost (see price basis)"),
        # 02 site work
        tw("SITEPREP", "Clear, strip topsoil, rough grade (clear flat lot assumed)", dist_sf, "sf", "footprint + 10 ft all round"),
        tw("EXCAV", "Footing trench excavation and backfill", ext_lf + (0 if not gar else 0), "lf", "exterior wall length"),
        tw("SILT", "Silt fence / erosion control", perim_dist, "lf", "perimeter of disturbed area"),
        tw("WATERSVC", "Water service line, curb stop to meter", site.get("water_service_ft", 0), "lf", "ASSUMED length (no site plan)"),
        tw("SEWERLAT", "6in sanitary lateral to main", site.get("sewer_lateral_ft", 0), "lf", "ASSUMED length (no site plan)"),
        tw("FINALGRADE", "Final grade and topsoil respread", max(0, dist_sf - foot_sf - drv - walk - stoop), "sf", "disturbed area less footprint and flatwork"),
        # 03 foundation + slab
        tw("FTG", "Continuous footing 16 x 8 in, 2 #4 bars", ext_lf, "lf", "exterior wall length (concrete +5% in unit price)"),
        tw("FWALL", f"Frost wall 8 in to {FROST.get(project.meta.get('jurisdiction'), 32)}in below grade, anchor bolts", ext_lf, "lf", "exterior wall length"),
        tw("SLABH", "4in house slab, 4in stone, 10-mil vapor retarder", net_sf + (ext_lf - (gar_ext_lf if gar else 0)) * project.ext_t / 12 + part_lf * project.int_t / 12, "sf", "living rooms + wall footprints"),
        tw("SLABG", "4in garage slab, sloped to door", gar_sf, "sf", "garage room area") if gar else None,
        tw("SLABINS", "Slab-edge insulation R-10, 2 ft (energy code; verify value)", liv_perim, "lf", "living perimeter (not garage)"),
        # 06 framing
        tw("EXTWALL", "2x6 exterior walls @ 16in o.c., plates", ext_lf, "lf", f"exterior wall length, {fmt_ftin(wall_h)} plate; studs+plates+5% waste in unit price"),
        tw("INTWALL", "2x4 interior partitions @ 16in o.c.", part_lf, "lf", "partition length"),
        tw("HEADER", "Headers, built-up per RCO R602.7 (sized at framing)", sum(1 for (_p, o) in eo) + len(int_doors), "ea", "1 per opening"),
        tw("SHEATH", "7/16 OSB wall sheathing + house wrap", wall_sf, "sf", "ext lf x plate height, openings not deducted", 0.08),
        tw("TRUSS", "House roof trusses @ 24in, common 6:12", math.ceil(rinfo["Lo"] / 24) + 1, "ea", "house roof length / 24in + 1"),
        tw("GTRUSS", "Garage roof trusses @ 24in", groof["trusses"], "ea", "garage wall length / 24in + 1") if groof else None,
        tw("ROOFSHTG", "7/16 OSB roof sheathing", (rinfo["roof_sf"] + (groof["roof_sf"] if groof else 0)) / 32, "sheet", "roof sf / 32 (house + garage)", 0.10),
        tw("FRAMEHW", "Framing hardware: straps, hurricane ties, nails, adhesive, blocking", 1, "ea", "lump sum per house"),
        tw("CRANE", "Crane to set trusses", 1, "ea", "1 day"),
        # 07 roofing
        tw("SHINGLE", "Architectural shingles", rinfo["sq"] + (groof["sq"] if groof else 0), "sq", f"house {rinfo['sq']:.1f} + garage {groof['sq'] if groof else 0:.1f} sq", 0.10),
        tw("UNDERLAY", "Synthetic underlayment", (rinfo["roof_sf"] + (groof["roof_sf"] if groof else 0)) / 1000, "roll", "10-sq rolls", 0.05),
        tw("ICE", "Ice and water shield at eaves", (rinfo["eave_lf"] + (groof["eave_lf"] if groof else 0)) * 3 * ice_rows / 200, "roll", "eaves x 3 ft / 200 sf rolls"),
        tw("DRIP", "Drip edge", rinfo["eave_lf"] + rinfo["rake_lf"] + (groof["eave_lf"] + groof["rake_lf"] if groof else 0), "lf", "eaves + rakes, house + garage", 0.05),
        tw("STARTER", "Starter strip", rinfo["eave_lf"] + rinfo["rake_lf"] + (groof["eave_lf"] + groof["rake_lf"] if groof else 0), "lf", "eaves + rakes", 0.05),
        tw("RIDGECAP", "Ridge cap", (rinfo["ridge"] + (groof["ridge"] if groof else 0)) / 12, "lf", "both ridges"),
        tw("RIDGEVENT", "Ridge vent", (rinfo["ridge"] + (groof["ridge"] if groof else 0)) / 12, "lf", "both ridges"),
        tw("WALLFLASH", "Step and counter flashing, garage roof to house wall", groof["wall_flash_lf"], "lf", "both garage roof slopes at the house wall") if groof else None,
        # 08 windows + doors
        tw("WIN", "Window install, flashing tape and sill pan", len(wins), "ea", "window schedule"),
        tw("WINUNIT", "Vinyl windows, low-E (unit cost by size)", win_sf, "sf", "sum of window rough sizes"),
        tw("ENTRY", "Fiberglass entry door, prehung, lockset", len(entry), "ea", "door schedule"),
        tw("PATIO", "Vinyl patio slider 6 ft", len(patio), "ea", "door schedule"),
        tw("FIREDOOR", "House-to-garage door, 20-min, self-closing", len(fire), "ea", "door schedule (RCO R302.5.1)"),
        tw("GARSVC", "Garage service door, steel prehung", len(garsvc), "ea", "door schedule"),
        tw("OHDOOR", "Garage overhead door 16x7, insulated, with opener", len(ohd), "ea", "door schedule"),
        # 07 exterior
        tw("SIDING", "Vinyl siding with corners, J-channel and window trim", wall_sf - open_sf + (groof["Ww"] / 2 * groof["rise"] / 144 if groof else 0) + rinfo["Wo"] / 2 * rinfo["rise"] / 144 * 2, "sf", "walls less openings + gable triangles", 0.10),
        tw("SOFFIT", "Vented vinyl soffit + aluminum fascia", rinfo["eave_lf"] + rinfo["rake_lf"] + (groof["eave_lf"] + groof["rake_lf"] if groof else 0), "lf", "eaves + rakes"),
        tw("GUTTER", "5in seamless gutters + downspouts", rinfo["eave_lf"] + (groof["eave_lf"] if groof else 0), "lf", "eave length"),
        # 07 insulation
        tw("INSWALL", "Wall insulation R-20 batts (2x6) incl. garage shared wall", wall_sf - open_sf - ((gar_ext_lf if gar else 0) * wall_h / 12) + gar_wall_shared * wall_h / 12, "sf", "conditioned ext walls less openings + shared garage wall", 0.05),
        tw("INSATTIC", "Attic insulation R-49 blown", net_sf, "sf", "conditioned ceiling area"),
        tw("AIRSEAL", "Air sealing package and attic baffles", 1, "ea", "per house (energy code)"),
        # 09 drywall
        tw("DRYWALL", "1/2in drywall hung and finished, walls + ceilings", dw_sf, "sf", "ext inside faces + both sides of partitions + ceilings (living only)", 0.12),
        tw("GARGYP", "Garage gypsum: shared wall (1/2in min) + ceiling, taped", gar_gyp, "sf", "shared wall + garage ceiling (RCO R302.6)", 0.12) if gar else None,
        # 06 interior trim + doors
        tw("INTDOOR", "Interior doors, prehung", len(intd), "ea", "door schedule"),
        tw("CLOSETALW", "Closets: framing, bi-fold door and shelving (NOT drawn)", len(bedrooms) + 1, "ea", "1 per bedroom + linen (closets are not in the plan)"),
        tw("TRIM", "Base 3-1/4in + door casing, MDF", trim_lf, "lf", "room perimeters less door widths + casing", 0.10),
        tw("HARDWARE", "Door levers, hinges, stops", len(intd) + len(fire) + len(bedrooms) + 1, "ea", "interior + closet doors"),
        tw("BATHACC", "Bath accessories: mirror, towel bars, paper holder", len(baths), "ea", "1 set per bath"),
        # 12 cabinets + tops
    ] + [t for t in kT if t["code"] in ("CABBASE", "CABUP", "CABISL", "QUARTZ")] + [
        tw("VANITY", "Bath vanity with cultured-marble top", vanity_lf, "lf", "vanity widths from the bath layouts"),
        # 09 flooring + tile
        tw("FLOORLVP", "LVP flooring", dry_sf, "sf", "dry rooms (all but baths + laundry)", 0.08),
        tw("TILEFLR", "Porcelain floor tile", bath_sf + lau_sf, "sf", "baths + laundry", 0.12),
        tw("TILEWALL", "Shower walls + tub surround tile to 84in", shower_wall + tub_wall, "sf", "shower walls to 84in + tub surround above the tub", 0.12),
        tw("SPLASH", "Kitchen tile backsplash", next((t["qty"] for t in kT if t["code"] == "SPLASH"), 0), "sf", "base lf x 18in", 0.12),
        tw("WPROOF", "Cement board + waterproofing membrane", shower_wall + tub_wall + pan_sf, "sf", "tiled wet walls + shower pan"),
        tw("SHOWERPAN", "Tiled shower pan with liner and drain", n("shower"), "ea", "bath layouts"),
        # 09 paint
        tw("PAINT", "Prime + 2 coats walls, ceilings flat", dw_sf, "sf", "= drywall area (net)"),
        tw("PAINTDOOR", "Paint doors and trim, per door", len(intd) + len(fire) + len(entry), "ea", "door count"),
        # 22 plumbing
        tw("PLROUGH", "Plumbing rough-in per fixture: DWV under slab, PEX supply, vents", plumb_fx, "ea", f"{n('toilet')} toilets + {n('vanity')} lavs + {n('shower')} shower + {n('tub')} tub + kitchen sink + DW + washer box + fridge line"),
        tw("PLFIXALW", "Plumbing fixture allowance (toilet, faucets, lav sinks, valve trim)", n("toilet") + n("vanity") + n("shower") + n("tub") + (1 if has_kit else 0), "ea", "per fixture"),
        tw("PLSET", "Set and trim fixtures", n("toilet") + n("vanity") + n("shower") + n("tub"), "ea", "bath fixtures"),
        tw("TUBSHWR", "60in tub with shower valve", n("tub"), "ea", "bath layouts"),
        tw("VALVE", "Shower valve, pressure-balance", n("shower"), "ea", "bath layouts"),
        tw("SINKHOOK", "Kitchen sink, faucet + disposal set and connect", 1 if has_kit else 0, "ea", "1 kitchen sink"),
        tw("DWHOOK", "Dishwasher supply, drain and air gap/high loop", 1 if has_kit else 0, "ea", "1 dishwasher"),
        tw("WH", "Water heater, 50 gal gas, vent + expansion tank", 1, "ea", "1 per house"),
        tw("GASPIPE", "Gas piping: furnace, water heater, range, dryer", 1, "ea", "4 appliances"),
        tw("HOSEBIB", "Frost-free hose bibs", 2, "ea", "front + rear"),
        # 26 electrical
        tw("ELECSVC", "200A service: meter base, panel, grounding", 1, "ea", "1 per house"),
        tw("ELECWIRE", "General branch wiring and boxes (lighting + receptacle circuits)", gross_sf, "sf", "conditioned gross sf"),
        tw("RECEPT", "Receptacles, 15/20A (incl. GFCI/AFCI-protected downstream)", recept, "ea", f"6-ft rule ({rec['n_all']}) + counter ({counter}) less GFCI devices"),
        tw("GFCI", "GFCI devices (kitchen 2, baths, laundry, garage, 2 exterior)", gfci_dev, "ea", "first device on each protected circuit"),
        tw("SWITCH", "Switches incl. 3-ways", n_sw, "ea", "1 per door + 4 (hall 3-ways, garage, exterior)"),
        tw("LIGHT", "Ceiling light box, wiring and install", len(lights), "ea", "light plan (same points as the 3D)"),
        tw("LIGHTALW", "Light fixture allowance", len(lights) + 4, "ea", "interior points + 4 exterior"),
        tw("EXTLIGHT", "Exterior light install (front, rear, garage x2)", 4, "ea", "1 per exterior door + garage"),
        tw("DEDCKT", "Dedicated circuits: kitchen (2 SA, DW, disposal, micro, fridge, range), laundry 2, baths, furnace, AC, opener, garage", ded, "ea", "NEC 210.11(C) + appliances"),
        tw("SMOKE", "Smoke + CO alarms, hardwired, interconnected", rec["sd"] + 1, "ea", "each bedroom + hall + 1 CO"),
        tw("FAN", "Bath exhaust fan ducted outdoors", len(baths), "ea", "1 per bath (RCO R303.3)"),
        # 23 HVAC
        tw("LOADCALC", "Manual J/S/D load and duct design", 1, "ea", "required before sizing (RCO M1401.3)"),
        tw("FURNACE", "Gas furnace 96% AFUE, vented (size by Manual J)", 1, "ea", "1 per house"),
        tw("ACUNIT", "Central AC 2.5 ton, coil + line set (size by Manual J)", 1, "ea", "1 per house; about 600 sf/ton (rule of thumb only)"),
        tw("DUCT", "Supply trunk, flex runs, boots, returns", gross_sf, "sf", "conditioned gross sf"),
        tw("REGISTER", "Supply registers + 2 returns", regs, "ea", "1 per room, 3 in the great room, + 2 returns"),
        tw("DRYERVENT", "Dryer vent to exterior", 1 if lau_sf else 0, "ea", "1 laundry"),
        tw("HOODVENT", "Range hood duct to exterior", 1 if has_kit else 0, "ea", "1 kitchen"),
        # 11 appliances
        tw("APPLALW", "Appliance allowance: range, refrigerator, dishwasher, microwave-hood", 1, "ea", "allowance"),
        # 32 driveway + flatwork, landscaping
        tw("DRIVEWAY", "Concrete driveway 4in on stone (6in apron)", drv, "sf", "ASSUMED 24 x 24 ft (no site plan)"),
        tw("WALK", "Front walk, concrete", walk, "sf", "ASSUMED 4 x 20 ft"),
        tw("STOOP", "Front stoop + rear landing, concrete", stoop, "sf", "ASSUMED 2 x 16 sf"),
        tw("LANDALW", "Landscaping allowance: seed and straw, foundation plantings", 1, "ea", "allowance"),
    ]
    return [t for t in T if t and t["qty"] > 0]

def receptacles(project, pieces):
    """Receptacle points along room walls: first 6 ft from a corner, then every 12 ft (NEC 210.52 6-ft rule)."""
    pts, gfci, sd = [], 0, 0
    for r in project.rooms:
        nm = r.name.lower()
        if nm.startswith("hall") or "linen" in nm:
            if nm.startswith("hall"): sd += 1
            continue
        xs = [q[0] for q in r.poly]; ys = [q[1] for q in r.poly]
        X0, Y0, X1, Y1 = min(xs), min(ys), max(xs), max(ys)
        wet = any(k in nm for k in ("bath", "kitchen", "laundry", "garage"))
        n_room = 0
        for (a, b, fixed, axis, inward) in [(X0, X1, Y0, "h", 1), (X0, X1, Y1, "h", -1), (Y0, Y1, X0, "v", 1), (Y0, Y1, X1, "v", -1)]:
            L = b - a; k = 0
            pos = a + 72
            while pos < b - 24:
                pts.append((r.id, axis, fixed, pos, inward, wet)); pos += 144; k += 1
            if k == 0 and L > 48: pts.append((r.id, axis, fixed, (a + b) / 2, inward, wet)); k = 1
            n_room += k
        if r.use == "bedroom": sd += 1
    gfci = sum(1 for q in pts if q[5]) + 2   # wet-room points + exterior front and rear
    return {"pts": pts, "n": sum(1 for q in pts if not q[5]), "n_all": len(pts), "gfci": gfci, "sd": sd}

# ---------------------------------------------------------------- sheets
def _field():
    return (FIELD_X1 - FIELD_X0) - 2 * M, (FIELD_Y1 - FIELD_Y0) - 2 * M - 42

def foundation_plan(c, project, pieces, info, num, sheet_no):
    x0, y0, x1, y1 = outline(pieces)
    bw, bh = _field()
    s, label = pick_scale(x1 - x0 + 60, y1 - y0 + 60, bw - 80, bh - 110)
    k = s * PT / 12
    v = View(c, s, x0, y0, (FIELD_X0 + FIELD_X1) / 2 - (x1 - x0) * k / 2, FIELD_Y0 + 42 + M + 50 + (bh - 110 - (y1 - y0) * k) / 2)
    for p in pieces:
        if not p.exterior: continue
        a0, b0, a1, b1 = p.rect()
        v.rect(a0, b0, a1, b1, w=0.9, fill=POCHE)               # frost wall
        if p.axis == "h":
            v.line(a0 - 4.75, p.center - 8, a1 + 4.75, p.center - 8, w=0.5, dash=([3, 2], 0)); v.line(a0 - 4.75, p.center + 8, a1 + 4.75, p.center + 8, w=0.5, dash=([3, 2], 0))
        else:
            v.line(p.center - 8, a1 - 4.75 if False else b0 - 4.75, p.center - 8, b1 + 4.75, w=0.5, dash=([3, 2], 0)); v.line(p.center + 8, b0 - 4.75, p.center + 8, b1 + 4.75, w=0.5, dash=([3, 2], 0))
    gar = next((r for r in project.rooms if r.id == info.get("gar")), None)
    living = [r for r in project.rooms if r.id != info.get("gar")]
    lx = [q[0] for r in living for q in r.poly]; ly = [q[1] for r in living for q in r.poly]
    v.text((min(lx) + max(lx)) / 2, (min(ly) + max(ly)) / 2 + 10 / v.k, "4\" CONCRETE SLAB ON VAPOR RETARDER", size=7, font="Helvetica-Bold")
    v.text((min(lx) + max(lx)) / 2, (min(ly) + max(ly)) / 2 - 2 / v.k, "OVER 4\" COMPACTED GRAVEL \u00b7 EDGE INSULATION PER ENERGY CODE", size=6.2)
    if gar:
        gx = [q[0] for q in gar.poly]; gy = [q[1] for q in gar.poly]
        v.text((min(gx) + max(gx)) / 2, (min(gy) + max(gy)) / 2 + 4 / v.k, "GARAGE SLAB", size=7, font="Helvetica-Bold")
        v.text((min(gx) + max(gx)) / 2, (min(gy) + max(gy)) / 2 - 7 / v.k, "SLOPE TO DOOR \u00b7 4\" STEP DOWN (VERIFY)", size=6.2)
    v.dim((x0, y1), (x1, y1), +1, 26, fmt_ftin(x1 - x0))
    v.dim((x0, y0), (x0, y1), -1, 26, fmt_ftin(y1 - y0))
    lp = next(p for p in pieces if p.exterior and p.axis == "h")
    v.leader(lp.lo + 40, lp.center - 8, v.P(lp.lo + 40, 0)[0] + 10, v.P(0, y0)[1] - 30, f"16 x 8 FOOTING (DASHED) + 8\" FROST WALL\nBOTTOM {FROST.get(project.meta.get('jurisdiction'), 32)}\" MIN. BELOW GRADE")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Foundation plan", label, f"{info['found']} on grade; footing sizes to be confirmed (soils not tested)")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)
    render.north_arrow(c, FIELD_X1 - M - 10, FIELD_Y1 - M - 4)
    return v, s

def elevations(c, project, pieces, info, num, sheet_no, sides=("S", "N")):
    x0, y0, x1, y1 = outline(pieces)
    wall_h = info["wall_h"]; pitch = float(project.roof.get("pitch", 6)); ov = project.roof.get("overhang", 12) or 0
    living = [r for r in project.rooms if r.id != info.get("gar")]
    hx0 = min(q[0] for r in living for q in r.poly) - project.ext_t; hx1 = max(q[0] for r in living for q in r.poly) + project.ext_t
    hy0 = min(q[1] for r in living for q in r.poly) - project.ext_t; hy1 = max(q[1] for r in living for q in r.poly) + project.ext_t
    rise = ((hy1 - hy0) / 2 + ov) * pitch / 12
    H = wall_h + 12 + rise + 12
    bw, bh = _field()
    cw, ch = bw, (bh - 30) / 2     # 2 elevations per sheet: 4 didn't fit on 11x8.5 even at 1/16"
    Lmax = max(x1 - x0, y1 - y0) + 2 * ov
    s, label = pick_scale(Lmax, H + 24, cw - 20, ch - 34)
    k = s * PT / 12
    views = [v_ for v_ in [("South (front)", "S"), ("North (rear)", "N"), ("East", "E"), ("West", "W")] if v_[1] in sides]
    eo = ext_openings(project, pieces)
    for i, (title, side) in enumerate(views):
        cx = FIELD_X0 + M; cy = FIELD_Y0 + 42 + M + 20 + (1 - i) * (ch + 10)
        if side in ("S", "N"): a0, a1 = x0, x1
        else: a0, a1 = y0, y1
        L = a1 - a0
        v = View(c, s, 0, -12, cx + (cw - L * k) / 2, cy + 24)
        flip = side in ("N", "W")
        X = (lambda u: (a1 - u) if flip else (u - a0))
        v.line(-24, 0, L + 24, 0, w=0.9)                       # grade
        v.text(-20, 3, "GRADE", size=5.6, align="l")
        v.rect(0, 0, L, wall_h + 8, w=0.9)                     # wall (8in slab/heel allowance)
        # house roof (gable, ridge E-W)
        if side in ("S", "N"):
            ha, hb = sorted([X(hx0), X(hx1)])
            v.line(ha - ov, wall_h + 8, hb + ov, wall_h + 8, w=0.9); v.line(ha - ov, wall_h + 8 + rise, hb + ov, wall_h + 8 + rise, w=0.9)
            v.line(ha - ov, wall_h + 8, ha - ov, wall_h + 8 + rise * 0.15, w=0.6); v.line(hb + ov, wall_h + 8, hb + ov, wall_h + 8 + rise * 0.15, w=0.6)
            v.line(ha - ov, wall_h + 8 + rise * 0.15, ha - ov, wall_h + 8 + rise, w=0.4); v.line(hb + ov, wall_h + 8 + rise * 0.15, hb + ov, wall_h + 8 + rise, w=0.4)
            if info.get("gar"):
                ga, gb = sorted([X(x1), X(hx1)])
                v.rect(ga, wall_h + 8, gb, wall_h + 8 + 18, w=0.4, dash=([3, 2], 0))
                v.text((ga + gb) / 2, wall_h + 8 + 30, "GARAGE ROOF NOT MODELED", size=5.8, color=DARK)
        else:
            ha, hb = sorted([(hy1 - u) if flip else (u - y0) for u in (hy0, hy1)])
            m = (ha + hb) / 2
            v.line(ha - ov, wall_h + 8 - ov * pitch / 12, m, wall_h + 8 + rise, w=0.9); v.line(m, wall_h + 8 + rise, hb + ov, wall_h + 8 - ov * pitch / 12, w=0.9)
        for (p, o) in eo:
            if o.side != side: continue
            lo, hi, _f = _abs_pos(project, o)
            u0, u1 = sorted([X(lo), X(hi)])
            sill = o.sill if o.kind == "window" else 0
            v.rect(u0, sill + 8, u1, sill + 8 + o.height, w=0.6)
            if o.kind == "window": v.line(u0, sill + 8 + o.height / 2, u1, sill + 8 + o.height / 2, w=0.3)
        v.dim((0, 0), (L, 0), -1, 12, fmt_ftin(L))
        v.dim((L, 0), (L, wall_h + 8), +1, 10, fmt_ftin(wall_h) + " plate")
        c.setFont("Helvetica-Bold", 7.2); c.setFillColor(INK); c.drawString(cx, cy + ch - 16, title.upper() + " ELEVATION")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Exterior elevations", label, f"{pitch:g}:12 gable; vinyl siding; window heads and grades to be confirmed")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)

def wall_section(c, project, info, num, sheet_no):
    wall_h = info["wall_h"]; fd = FROST.get(project.meta.get("jurisdiction"), 32); pitch = float(project.roof.get("pitch", 6)); ov = project.roof.get("overhang", 12) or 0
    bw, bh = _field()
    Htot = fd + 8 + 8 + wall_h + 30
    s, label = pick_scale(110, Htot, bw - 260, bh - 40)
    k = s * PT / 12
    v = View(c, s, -40, -fd - 10, FIELD_X0 + M + 60, FIELD_Y0 + 42 + M + 20)
    v.line(-40, 0, 0, 0, w=0.9); v.text(-38, 3, "GRADE", size=6, align="l")
    v.rect(-4, -fd - 8, 12, -fd, w=0.9, fill=POCHE)       # footing 16x8 centred on frost wall
    v.rect(0, -fd, 8, 8, w=0.9, fill=POCHE)               # frost wall
    v.rect(8, 4, 70, 8, w=0.9, fill=POCHE)                # slab
    v.rect(8, 0, 70, 4, w=0.3, dash=([1, 1.5], 0))        # gravel
    v.rect(0.75, 8, 6.25, 9.5, w=0.6)                     # sill plate
    v.rect(0.75, 9.5, 6.25, 8 + wall_h - 3, w=0.7)        # studs
    v.rect(0.75, 8 + wall_h - 3, 6.25, 8 + wall_h, w=0.6) # double top plate
    v.line(0, 9.5, 0, 8 + wall_h, w=0.5); v.line(-0.5, 9.5, -0.5, 8 + wall_h, w=0.3)   # sheathing + siding
    v.line(6.75, 9.5, 6.75, 8 + wall_h, w=0.5)            # drywall
    top = 8 + wall_h
    v.line(-ov, top - ov * pitch / 12 + 4, 70, top + 70 * pitch / 12 + 4, w=1.0)   # top chord
    v.line(0.75, top, 70, top, w=0.8)                     # bottom chord
    v.line(6, top + 1, 70, top + 1 + 0, w=0.2)
    v.text(40, top + 8, "BLOWN INSULATION", size=6)
    lx = v.P(70, 0)[0] + 30
    notes = [(top + 70 * pitch / 12, f"SHINGLES, UNDERLAYMENT, SHEATHING ON {pitch:g}:12 TRUSSES @ 24\" O.C. (MFR. DESIGN)"),
             (top + 4, "CEILING INSULATION PER RCO CH. 11 (REScheck TO CONFIRM)"),
             (top - 2, "DOUBLE 2x6 TOP PLATE"),
             (8 + wall_h * 0.6, "2x6 STUDS @ 16\" O.C., INSULATION PER RCO CH. 11"),
             (8 + wall_h * 0.4, "SIDING, HOUSE WRAP, 7/16\" SHEATHING"),
             (8 + wall_h * 0.25, "1/2\" DRYWALL"),
             (9, "TREATED SILL PLATE, ANCHOR BOLTS PER RCO R403.1.6"),
             (6, "4\" SLAB, VAPOR RETARDER, 4\" GRAVEL"),
             (-fd / 2, "8\" CONCRETE FROST WALL"),
             (-fd - 4, f"16 x 8 FOOTING, BOTTOM {fd}\" MIN. BELOW GRADE")]
    xs = {0: 3, 1: 3, 2: 3.5, 3: 3.5, 4: 0, 5: 6.75, 6: 3.5, 7: 40, 8: 4, 9: 4}
    for i, (yy, t) in enumerate(notes):
        v.leader(xs[i], yy, lx, v.P(0, yy)[1], t)
    v.dim((0, 0), (0, -fd - 8), -1, 18, fmt_ftin(fd + 8))
    v.dim((70, 8), (70, top), +1, 10, fmt_ftin(wall_h) + " plate")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Typical wall section", label, "generic; truss, insulation and anchor details to be confirmed")
    scale_bar(c, FIELD_X1 - M - 4 * s * PT - 6, FIELD_Y0 + 14, s)

def mep_plan(c, project, pieces, info, num, sheet_no):
    v, s, sb = render.plan_view(c, project, pieces, "proposed", "Electrical + plumbing layout", num, sheet_no, items=True)
    rec = info["rec"]
    r_ = 4.5 / v.k
    for (rid, axis, fixed, pos, inward, wet) in rec["pts"]:
        x, y = (pos, fixed + inward * 6 / v.k) if axis == "h" else (fixed + inward * 6 / v.k, pos)
        a, b = v.P(x, y); c.setStrokeColor(INK); c.setLineWidth(0.6); c.circle(a, b, 3, stroke=1, fill=0)
        c.line(a - 1.2, b - 2, a - 1.2, b + 2); c.line(a + 1.2, b - 2, a + 1.2, b + 2)
        if wet: c.setFont("Helvetica-Bold", 4.5); c.drawString(a + 3.5, b + 1, "GFI")
    for r in project.rooms:
        xs = [q[0] for q in r.poly]; ys = [q[1] for q in r.poly]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        a, b = v.P(cx, max(ys) - 18)
        c.setLineWidth(0.5); c.circle(a, b, 3.2); c.line(a - 2.2, b - 2.2, a + 2.2, b + 2.2); c.line(a - 2.2, b + 2.2, a + 2.2, b - 2.2)
        nm = r.name.lower()
        if r.use == "bedroom" or nm.startswith("hall"):
            a2, b2 = v.P(cx + 30, max(ys) - 18); c.circle(a2, b2, 4); c.setFont("Helvetica-Bold", 4.5); c.drawCentredString(a2, b2 - 1.5, "SD")
        if nm.startswith("hall"):
            a3, b3 = v.P(cx + 70, max(ys) - 18); c.circle(a3, b3, 4); c.setFont("Helvetica-Bold", 4.5); c.drawCentredString(a3, b3 - 1.5, "CO")
        tags = []
        if "laundry" in nm: tags = ["WB", "DRYER VENT"]
        if "linen" in nm: tags = ["WH", "FURNACE", "PANEL?"]
        if "kitchen" in nm: tags = ["SINK", "DW"]
        for j, t in enumerate(tags):
            a4, b4 = v.P(min(xs) + 20, min(ys) + 30); c.setFont("Helvetica-Bold", 5.5); c.setFillColor(ACCENT); c.drawString(a4, b4 + j * 7, t); c.setFillColor(INK)
    c.setFont("Helvetica", 6.0); c.setFillColor(INK)
    yy = FIELD_Y0 + 62
    c.drawString(FIELD_X0 + M, yy, f"Receptacles {rec['n']} + GFCI {rec['gfci']} (6 ft rule) \u00b7 smoke alarms {rec['sd']} + 1 CO, interconnected \u00b7 lights 1 per room \u00b7 WB washer box \u00b7 WH water heater \u00b7 HB hose bibbs front and rear")
    c.drawString(FIELD_X0 + M, yy - 8, "Layout only. Circuits, panel schedule, load calc and DWV/supply sizing by the licensed electrician and plumber.")

def schedules(c, project, pieces, num, sheet_no):
    eo = {id(o) for (_p, o) in ext_openings(project, pieces)}
    doors, wins = [], []
    di = wi = 0
    for o in project.openings:
        room = next(r.name for r in project.rooms if r.id == o.room)
        if o.kind in ("door", "cased"):
            di += 1
            typ = "cased opening" if o.kind == "cased" else ("overhead" if o.width >= 120 else ("slider" if "slider" in (o.label or "").lower() else "swing " + o.swing))
            doors.append((f"D{di}", room, f"{fmt_ftin(o.width)} x {fmt_ftin(o.height)}", "exterior" if id(o) in eo else "interior", typ, (o.label or "")[:40]))
        else:
            wi += 1
            ok, net = egress_ok(o)
            wins.append((f"W{wi}", room, f"{fmt_ftin(o.width)} x {fmt_ftin(o.height)}", fmt_ftin(o.sill), "double-hung", f"{net:.1f} sf" + (" EGRESS" if ok else ""), o.label or ""))
    x = FIELD_X0 + M; y = FIELD_Y1 - M - 6
    c.setFont("Helvetica-Bold", 8.5); c.setFillColor(INK); c.drawString(x, y, "DOOR SCHEDULE"); y -= 12
    y = draw_table(c, x, y, [30, 110, 70, 50, 70, 170], ["TAG", "ROOM", "SIZE", "LOCATION", "TYPE", "NOTES"], doors, size=6.3, lead=9) or (y - 9 * (len(doors) + 1))
    y -= 18
    c.setFont("Helvetica-Bold", 8.5); c.drawString(x, y, "WINDOW SCHEDULE"); y -= 12
    y2 = draw_table(c, x, y, [30, 110, 70, 46, 64, 80, 60], ["TAG", "ROOM", "SIZE", "SILL", "TYPE", "NET CLEAR (EST.)", "MARK"], wins, size=6.3, lead=9) or (y - 9 * (len(wins) + 1))
    c.setFont("Helvetica-Oblique", 6.0); c.setFillColor(DARK)
    c.drawString(x, FIELD_Y0 + 40, "Net clear opening estimated for a double-hung unit; confirm with the window maker's egress data. U-factor and SHGC per energy code (not set).")
    view_title(c, FIELD_X0 + M, FIELD_Y0 + 22, num, sheet_no, "Door + window schedules", "no scale", "tags follow plan order; sizes nominal")
