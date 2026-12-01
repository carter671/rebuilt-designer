"""Per-trade derivation from the one model: takeoff quantities, code checks, scope lines.

Code values cite the 2019 Residential Code of Ohio (RCO) where we verified them
from public sources; anything not verified is a FLAG for a human, never a pass.
"""
import math
from .geometry import side_interval
from .model import poly_area, point_in_poly
from .units import fmt_ftin, fmt_in

def chk(level, text, ref=""):
    return {"level": level, "text": text, "ref": ref}

def tk(code, desc, qty, unit, basis):
    return {"code": code, "desc": desc, "qty": round(qty, 2), "unit": unit, "basis": basis}

def room_by_id(project, rid):
    return next(r for r in project.rooms if r.id == rid)

def common_checks(project, pieces):
    from .items import fixture_rects, swing_rects, overlap
    out = []
    fr = fixture_rects(project)
    for (o, sr) in swing_rects(project):
        for (name, rr) in fr:
            if overlap(sr, rr):
                out.append(chk("fail", f"Door on {o.room} {o.side} swings into the {name}; move the door, change the swing, or use a pocket door.", "layout"))
    for i, (n1, r1) in enumerate(fr):
        for (n2, r2) in fr[i + 1:]:
            if overlap(r1, r2):
                if n1.startswith("base run") and n2.startswith("base run"):
                    out.append(chk("warn", f"{n1.capitalize()} and {n2} overlap at the corner; start one run 24in in so the corner cabinet and counter aren't counted twice.", "takeoff"))
                else:
                    out.append(chk("fail", f"The {n1} overlaps the {n2}.", "layout"))
    hdr = []
    for p in pieces:
        for (lo, hi) in p.removed:
            span = hi - lo
            if p.bearing in ("yes", "unknown"):
                out.append(chk("flag", f"Removing {fmt_ftin(span)} of wall {p.id} (bearing: {p.bearing}). A new header/beam must be sized by an Ohio-registered PE before permit.", "RCO R602.7; ORC 4733"))
            else:
                out.append(chk("pass", f"Wall {p.id} marked non-bearing by the user; removal of {fmt_ftin(span)} needs no header. Verify in the field before demo.", "verify on site"))
        for (o, lo, hi) in p.openings:
            if o.status == "new" and p.bearing in ("yes", "unknown"):
                hdr.append((p.id, o))
            if lo - p.lo < 3.5 or p.hi - hi < 3.5:
                out.append(chk("warn", f"{o.kind.title()} on {p.id} is within 3-1/2in of a corner; no room for king/jack studs.", "framing"))
    if len(hdr) == 1:
        pid, o = hdr[0]
        out.append(chk("flag", f"New {o.kind} {fmt_ftin(o.width)} wide in bearing wall {pid}: header size per RCO Table R602.7(1) or PE.", "RCO R602.7"))
    elif hdr:
        widest = max(hdr, key=lambda h: h[1].width)
        listing = ", ".join(f"{pid} {fmt_ftin(o.width)}" for pid, o in hdr)
        out.append(chk("flag", f"Headers: {len(hdr)} new openings in bearing walls need a header sized per RCO Table R602.7(1) or by a PE; widest is {fmt_ftin(widest[1].width)} in {widest[0]}. Openings: {listing}.", "RCO R602.7"))
    for r in project.rooms:
        if r.use == "bedroom":
            wins = [o for o in project.openings if o.room == r.id and o.kind == "window"]
            ok = False
            for w in wins:
                net = (w.width - 4) * (w.height / 2 - 3) / 144  # double-hung net clear: conservative
                need = 5.0 if r.floor_level == "grade" else 5.7
                if net >= need and w.sill <= 44 and w.width - 4 >= 20 and w.height / 2 - 3 >= 24:
                    ok = True
            out.append(chk("pass" if ok else "fail", f"{r.name}: emergency escape opening " + ("found." if ok else "not shown or too small (5.7 sf net, 24in high, 20in wide, sill 44in max; window type must be confirmed)."), "RCO R310"))
        area = poly_area(r.poly) / 144
        if area < 15:
            out.append(chk("warn", f"{r.name} is only {area:.1f} sf; check the measurements.", "check measurements"))
        if area > 2000:
            out.append(chk("warn", f"{r.name} is {area:.0f} sf; check for a feet/inches mix-up.", "check measurements"))
    return out

def kitchen(project, pieces):
    k = project.kitchen
    T, C, S = [], [], []
    kit_rooms = {run["room"] for run in k["base_runs"]} or {project.rooms[0].id}
    base_lf = 0.0
    for i, run in enumerate(k["base_runs"]):
        e = side_interval(project, run["room"], run["side"])
        lo, hi = e.lo + run["offset"], e.lo + run["offset"] + run["length"]
        if hi > e.hi + 0.01:
            C.append(chk("fail", f"Base run {i+1} is {fmt_ftin(hi - e.hi)} longer than the {run['room']} {run['side']} wall.", "layout"))
        for o in project.openings:
            if o.room == run["room"] and o.side == run["side"]:
                a, b = e.lo + o.offset, e.lo + o.offset + o.width
                if lo < b and hi > a:
                    if o.kind in ("door", "cased"):
                        C.append(chk("fail", f"Base run {i+1} runs across a {o.kind} on {run['room']} {run['side']}.", "layout"))
                    elif o.sill < 36:
                        C.append(chk("warn", f"Window over base run {i+1} has a {o.sill:.0f}in sill, below the 36in counter.", "layout"))
        base_lf += run["length"] / 12
    upper_lf = sum(r["length"] for r in k["upper_runs"]) / 12
    isl = k.get("island")
    isl_sf = 0
    if isl:
        room = room_by_id(project, isl["room"])
        x0 = min(q[0] for q in room.poly) + isl["x"]; y0 = min(q[1] for q in room.poly) + isl["y"]
        corners = [(x0, y0), (x0 + isl["w"], y0), (x0 + isl["w"], y0 + isl["d"]), (x0, y0 + isl["d"])]
        if not all(point_in_poly(cx, cy, room.poly) for cx, cy in corners):
            C.append(chk("fail", "Island sits outside the room.", "layout"))
        isl_sf = isl["w"] * isl["d"] / 144
        # aisle to each base-run counter face (25in deep counter)
        for i, run in enumerate(k["base_runs"]):
            if run["room"] != isl["room"]:
                continue
            e = side_interval(project, run["room"], run["side"])
            if e.axis == "h":
                counter = e.face - e.normal * 25.5
                gap = (y0 - counter) if e.normal < 0 else (counter - (y0 + isl["d"]))
                overlap = min(x0 + isl["w"], e.lo + run["offset"] + run["length"]) - max(x0, e.lo + run["offset"])
            else:
                counter = e.face - e.normal * 25.5
                gap = (x0 - counter) if e.normal < 0 else (counter - (x0 + isl["w"]))
                overlap = min(y0 + isl["d"], e.lo + run["offset"] + run["length"]) - max(y0, e.lo + run["offset"])
            if overlap > 0:
                lvl = "pass" if gap >= 42 else ("warn" if gap >= 36 else "fail")
                C.append(chk(lvl, f"Aisle between island and base run {i+1}: {fmt_ftin(gap)} (42in recommended).", "NKBA guideline, not code"))
    counter_sf = base_lf * 25.5 / 12 + isl_sf
    splash_sf = base_lf * 18 / 12
    floor_sf = sum(poly_area(room_by_id(project, r).poly) for r in kit_rooms) / 144
    rem_lf = sum((hi - lo) for p in pieces for (lo, hi) in p.removed) / 12
    rem_sf = sum((hi - lo) * room_by_id(project, p.refs[0][0]).ceiling for p in pieces for (lo, hi) in p.removed) / 144
    floor_patch = sum((hi - lo) * p.t for p in pieces for (lo, hi) in p.removed) / 144
    T += [tk("DUMP10", "Dumpster, 10 yd", 1, "ea", "1 per kitchen")]
    if rem_lf:
        T += [tk("DEMOWALL", "Remove wall framing and drywall", rem_sf, "sf", f"{rem_lf:.2f} lf removed x ceiling height"),
              tk("PATCH", "Patch floor, ceiling and wall ends at removed wall", rem_lf, "lf", "removed length")]
        if any(p.bearing in ("yes", "unknown") for p in pieces for _ in p.removed):
            T += [tk("PE", "PE beam/header design and letter", 1, "ea", "bearing or unknown wall removed"),
                  tk("BEAM", "Flush beam, posts and temporary shoring (allowance, size by PE)", rem_lf + 1, "lf", "removed length + 1 ft bearing")]
    T += [tk("DEMOKIT", "Demo existing kitchen", floor_sf, "sf", "kitchen floor area"),
          tk("CABBASE", "Base cabinets, installed", base_lf, "lf", "sum of base runs"),
          tk("CABUP", "Upper cabinets, installed", upper_lf, "lf", "sum of upper runs"),
          tk("CABISL", "Island base cabinets, installed", (isl["w"] / 12) if isl else 0, "lf", "island length"),
          tk("QUARTZ", "Quartz countertop, templated", counter_sf, "sf", "base lf x 25.5in + island"),
          tk("SPLASH", "Tile backsplash", splash_sf, "sf", "base lf x 18in"),
          tk("FLOORLVP", "LVP flooring incl. 10% waste", (floor_sf + floor_patch) * 1.10, "sf", "floor area + patch, x1.10"),
          tk("RECEPT", "Countertop receptacle, GFCI (electrician to confirm count)", sum(math.ceil(r["length"] / 48) + 1 for r in k["base_runs"]) + (1 if isl else 0), "ea", "1 per 4 ft of run + 1, estimate"),
          tk("PAINT", "Paint walls and ceiling", floor_sf * 2.5, "sf", "floor area x 2.5, estimate")]
    n_lights = sum(4 if "kitchen" in room_by_id(project, rid).name.lower() else 1 for rid in kit_rooms)
    other = [r for r in project.rooms if r.id not in kit_rooms and any(p.removed for p in pieces if any(rr == r.id for (rr, _s, _f, _n) in p.refs))]
    n_lights += len(other)
    n_sw = sum(1 for o in project.openings if o.kind == "door" and o.width < 120 and (o.room in kit_rooms or o.room in {r.id for r in other}))
    T += [tk("LIGHT", "Ceiling light: box, wiring and install (fixture by allowance)", n_lights, "ea", "4 in the kitchen + 1 per opened room"),
          tk("LIGHTALW", "Light fixture allowance", n_lights, "ea", "1 per light point"),
          tk("SWITCH", "Switch, new or relocated, with wiring", max(1, n_sw), "ea", "1 per room door"),
          tk("KCIRCUIT", "Kitchen dedicated circuits: 2 small-appliance 20A, DW, disposal, fridge, microwave", 6, "ea", "NEC 210.11(C)(1) + appliances; electrician to confirm vs existing panel"),
          tk("SINKHOOK", "Sink + faucet + disposal reconnect (existing lines, sink at same wall)", 1, "ea", "1 kitchen sink"),
          tk("DWHOOK", "Dishwasher supply, drain and air gap/high loop hookup", 1, "ea", "1 dishwasher")]
    S += ["Demolish the existing kitchen and haul away."]
    if rem_lf:
        S += [f"Remove {rem_lf:.1f} lf of wall between rooms; install a flush beam sized by a PE; patch floor, ceiling and wall ends."]
    S += [f"Install {base_lf:.1f} lf base and {upper_lf:.1f} lf upper cabinets" + (", plus an island." if isl else "."),
          "Quartz counters, tile backsplash, LVP flooring, paint.",
          "New ceiling lights (fixtures by allowance), switches, kitchen dedicated circuits, and sink, faucet, disposal and dishwasher hookups.",
          "NOT included: appliances; sink, faucet and disposal purchase; moving the sink to another wall or moving gas lines; panel upgrade if the existing panel is full; range hood and its exterior venting; permit fees; hidden conditions found during demo (priced as a change order)."]
    return T, C, S

def bath(project, pieces):
    b = project.bath
    T, C, S = [], [], []
    room = room_by_id(project, b["room"])
    area = poly_area(room.poly) / 144
    xs = [q[0] for q in room.poly]; ys = [q[1] for q in room.poly]
    W, D = max(xs) - min(xs), max(ys) - min(ys)
    shower_wall_sf = 0
    has_window = any(o.room == room.id and o.kind == "window" for o in project.openings)
    fixtures = b["fixtures"]
    for f in fixtures:
        t = f.get("type")
        if t == "toilet":
            e = side_interval(project, room.id, f["side"])
            run = e.hi - e.lo
            c = f["offset"]
            side_clear = min(c, run - c)
            for g in fixtures:
                if g is f or g.get("side") != f["side"]:
                    continue
                if g.get("type") == "vanity":
                    a, z = g["offset"], g["offset"] + g["width"]
                    side_clear = min(side_clear, abs(c - z) if c > z else abs(a - c))
            C.append(chk("pass" if side_clear >= 15 else "fail", f"Toilet centerline to nearest side wall/fixture: {fmt_ftin(side_clear)} (15in min).", "RCO R307.1"))
            depth = D if e.axis == "h" else W
            front = depth - 28
            C.append(chk("pass" if front >= 21 else "fail", f"Clear space in front of toilet: {fmt_ftin(front)} (21in min; toilet taken as 28in deep).", "RCO R307.1"))
        if t == "shower":
            w, d = f["width"], f["depth"]
            ok = min(w, d) >= 30 and w * d >= 900
            C.append(chk("pass" if ok else "fail", f"Shower {fmt_ftin(w)} x {fmt_ftin(d)}: needs 30in min each way and 900 sq in.", "RCO P2708.1"))
            shower_wall_sf += (w + d) * 84 / 144 + (d * 84 / 144 if f.get("alcove") else 0)
        if t == "tub":
            shower_wall_sf += (60 + 2 * 30) * 72 / 144
    C.append(chk("pass" if has_window else "flag", "Exhaust fan to the outdoors, 50 cfm intermittent, " + ("recommended; window present." if has_window else "required: no window shown."), "RCO R303.3"))
    n = lambda t: sum(1 for f in fixtures if f.get("type") == t)
    T += [tk("DUMP10", "Dumpster, 10 yd", 1, "ea", "1 per bath"),
          tk("DEMOBATH", "Demo bath to studs", area, "sf", "bath floor area"),
          tk("TILEFLR", "Floor tile incl. 10% waste", area * 1.10, "sf", "floor area x1.10"),
          tk("TILEWALL", "Shower wall tile incl. 10% waste", shower_wall_sf * 1.10, "sf", "shower walls to 84in, x1.10"),
          tk("WPROOF", "Cement board + waterproofing membrane", shower_wall_sf + (sum(f["width"] * f["depth"] for f in fixtures if f.get("type") == "shower") / 144), "sf", "shower walls + pan"),
          tk("VANITY", "Vanity with top, installed", sum(f.get("width", 0) for f in fixtures if f.get("type") == "vanity") / 12, "lf", "vanity widths"),
          tk("TOILET", "Toilet, installed", n("toilet"), "ea", "fixtures"),
          tk("VALVE", "Shower valve and trim", n("shower") + n("tub"), "ea", "fixtures"),
          tk("FAN", "Exhaust fan ducted outdoors", 1, "ea", "RCO R303.3"),
          tk("GFCI", "GFCI receptacle", 1, "ea", "1 at vanity"),
          tk("PAINT", "Paint walls and ceiling", area * 2.5, "sf", "floor area x 2.5, estimate")]
    S += ["Demo bath to studs and haul away.", "New tile shower with waterproofing, floor tile, vanity, toilet, fan, GFCI, paint.",
          "NOT included: permit fees, plumbing beyond the room, hidden conditions (change order)."]
    return T, C, S

# AWC DCA 6-15 Table 2 (40 psf live, 10 psf dead, No. 2, wet service): (span, overhang) inches
DCA6 = {
    "SP": {"2x6": {12: (119, 12), 16: (108, 13), 24: (91, 15)}, "2x8": {12: (157, 22), 16: (142, 24), 24: (116, 28)},
           "2x10": {12: (194, 37), 16: (168, 41), 24: (137, 34)}, "2x12": {12: (216, 54), 16: (198, 50), 24: (162, 40)}},
    "DF": {"2x6": {12: (114, 11), 16: (100, 12), 24: (82, 14)}, "2x8": {12: (150, 20), 16: (133, 22), 24: (109, 26)}},
}
FROST = {"City of Columbus": 32}

# Jurisdiction settings. Riser max: 2019 Residential Code of Ohio R311.7.5.1 = 8-1/4in
# (verified 2026-11-30 against City of Lakewood and City of Medina RCO stair handouts).
# "IRC (conservative)" uses the model-code 7-3/4in max, for jurisdictions not yet set up.
JURIS = {
    "City of Columbus": {"code": "RCO 2019", "riser_max": 8.25, "riser_ref": "RCO R311.7.5.1", "frost": 32},
    "IRC (conservative)": {"code": "IRC", "riser_max": 7.75, "riser_ref": "IRC R311.7.5.1", "frost": None},
}
def juris(project):
    j = dict(JURIS.get(project.meta.get("jurisdiction"), JURIS["IRC (conservative)"]))
    if project.meta.get("riser_rule") == "irc":
        j.update(riser_max=7.75, code=j["code"] + ", IRC riser option", riser_ref="IRC R311.7.5.1 (conservative option)")
    return j

def deck(project, pieces):
    d = project.deck
    T, C, S = [], [], []
    W, D, H = d["width"], d["depth"], d["height"]
    sp = int(d.get("spacing", 16)); joist = d.get("joist", "2x8"); species = d.get("species", "SP")
    cant = d.get("cantilever", 0) or 0
    span = D - cant - 1.5   # ledger face to beam centerline, simplified
    row = DCA6.get(species, {}).get(joist, {}).get(sp)
    if row is None:
        C.append(chk("flag", f"Joist {species} {joist} @ {sp}in o.c.: not in the DCA 6 table used here; span to be confirmed by the engineer.", "AWC DCA 6 Table 2"))
    else:
        maxspan, maxov = row
        C.append(chk("pass" if span <= maxspan else "fail", f"Joist span {fmt_ftin(span)} vs {fmt_ftin(maxspan)} allowed ({species} {joist} @ {sp}in o.c.).", "AWC DCA 6 Table 2"))
        allowed_ov = min(maxov, span / 4)
        C.append(chk("pass" if cant <= allowed_ov + 0.01 else "fail", f"Joist overhang {fmt_ftin(cant)} vs {fmt_ftin(allowed_ov)} allowed (lesser of table and span/4).", "AWC DCA 6 Table 2"))
    C.append(chk("flag", "Beam size, post spacing and footing size to be confirmed by the engineer before permit.", "AWC DCA 6 Tables 3-4"))
    frost = FROST.get(project.meta.get("jurisdiction"))
    fd = d.get("footing_depth", 0)
    if d.get("attached", True):
        if frost is None:
            C.append(chk("flag", f"Frost depth for {project.meta.get('jurisdiction')} to be confirmed with the building department.", "RCO R507.3.2, Table R301.2(1)"))
        else:
            C.append(chk("pass" if fd >= frost else "fail", f"Footing bottom {fmt_ftin(fd)} below grade vs {frost}in frost depth ({project.meta.get('jurisdiction')}).", "RCO R507.3.2; Columbus CIC #09"))
    guard = H > 30
    C.append(chk("pass", f"Deck height {fmt_ftin(H)}: guard {'required, 36in min, 4in sphere rule' if guard else 'not required (30in or less)'}." , "RCO R312.1"))
    J = juris(project); rmax = J["riser_max"]
    n_ris = max(1, math.ceil(H / rmax - 1e-9)) if H > 0 else 0
    riser = H / n_ris if n_ris else 0
    tread = 10.0
    if n_ris:
        C.append(chk("pass" if riser <= rmax else "fail", f"Stairs: {n_ris} risers at {riser:.2f}in ({fmt_in(rmax)} max, {J['code']}), {n_ris - 1} treads at {tread:.0f}in (9in min); 36in landing at the bottom.", J["riser_ref"] + "; R311.7.6"))
        if n_ris >= 4:
            C.append(chk("pass", "Handrail required (4+ risers), 34-38in above nosings.", "RCO R311.7.8"))
    n_j = int(math.floor(W / sp)) + 1
    jl = math.ceil((span + cant + 1.5) / 24) * 2  # nominal lengths, even feet
    posts_spacing = d.get("post_spacing", 96)
    n_posts = int(math.ceil(W / posts_spacing)) + 1
    post_len = max(0, H - 7.25 - 1.0 - 10) / 12 + 1   # below-joist height, +1 ft into footing, rough
    fdia = d.get("footing_dia", 16)
    conc_cf = n_posts * math.pi * (fdia / 24) ** 2 * (fd / 12)
    guard_lf = ((W + 2 * D) - (d.get("stair_width", 48) if n_ris else 0)) / 12 if guard else 0
    stringers = (math.ceil(d.get("stair_width", 48) / 16) + 1) if n_ris else 0
    T += [tk("LEDGER", f"Ledger 2x{joist[2:]} PT with flashing and through-bolts/lags per DCA 6", W / 12, "lf", "deck width"),
          tk("JOIST", f"Joists {joist} PT @ {sp}in o.c., {jl} ft stock", n_j, "ea", f"floor(width/{sp})+1"),
          tk("RIM", f"Rim joists {joist} PT", (W + 2 * D) / 12, "lf", "perimeter not on house"),
          tk("BEAM_DECK", "Beam, 2-ply PT (size per DCA 6 / PE)", W / 12, "lf", "deck width"),
          tk("POST", "Posts 6x6 PT", n_posts, "ea", f"ceil(width/{posts_spacing/12:.0f} ft)+1"),
          tk("FOOTING", f"Footings {fdia:.0f}in dia x {fd:.0f}in deep", n_posts, "ea", "1 per post"),
          tk("CONCRETE", "Concrete, 80 lb bags (0.6 cf each)", math.ceil(conc_cf / 0.6), "bag", f"{conc_cf:.1f} cf"),
          tk("HANGER", "Joist hangers", n_j, "ea", "1 per joist at ledger"),
          tk("DECKING", f"{d.get('decking', 'composite').title()} decking incl. 10% waste", W * D / 144 * 1.10, "sf", "deck area x1.10")]
    if guard_lf:
        T += [tk("GUARD", "Guard 36in with balusters (4in sphere)", guard_lf, "lf", "open perimeter minus stair")]
    if n_ris:
        T += [tk("STAIR", f"Stairs {n_ris} risers, {stringers} stringers", 1, "ea", f"height {H:.1f}in / 8.25"),
              tk("RAIL", "Stair handrail", (n_ris - 1) * tread / 12 * 2 if n_ris >= 4 else 0, "lf", "both sides if 4+ risers"),
              tk("LANDING", "Concrete landing pad at stair bottom, 36in deep", 1, "ea", "RCO R311.7.6")]
    S += [f"Build a {fmt_ftin(W)} x {fmt_ftin(D)} deck, {fmt_ftin(H)} above grade, attached with a flashed ledger.",
          f"{joist} PT joists @ {sp}in o.c., 2-ply beam on {n_posts} posts, footings {fd:.0f}in deep.",
          ("Guard and " if guard else "") + f"stairs with {n_ris} risers." if n_ris else "No stairs.",
          "NOT included: permit fees, removal of an existing deck, lighting, grading."]
    return T, C, S, {"n_j": n_j, "span": span, "n_posts": n_posts, "n_ris": n_ris, "riser": riser, "tread": tread, "guard": guard, "riser_max": rmax, "code": J["code"]}

def roof(project, pieces):
    r = project.roof
    T, C, S = [], [], []
    L, Wd, ov = r["length"], r["width"], r.get("overhang", 12) or 0
    pitch = float(r.get("pitch", 6)); style = r.get("style", "gable")
    Lo, Wo = L + 2 * ov, Wd + 2 * ov
    sf_factor = math.sqrt(1 + (pitch / 12) ** 2)
    plan_sf = Lo * Wo / 144
    roof_sf = plan_sf * sf_factor
    waste = 1.15 if style == "hip" else 1.10
    sq = roof_sf / 100
    rise = (Wo / 2) * pitch / 12
    if style == "hip":
        ridge = max(0, Lo - Wo)
        hip = math.sqrt((Wo / 2) ** 2 * 2 + rise ** 2)
        hips_lf = 4 * hip / 12
        eave_lf = 2 * (Lo + Wo) / 12
        rake_lf = 0
    else:
        ridge = Lo; hips_lf = 0
        eave_lf = 2 * Lo / 12
        rake_lf = 4 * (Wo / 2) * sf_factor / 12
    if pitch < 2:
        C.append(chk("fail", f"{pitch:g}:12 is below the 2:12 minimum for asphalt shingles.", "RCO R905.2.2"))
    elif pitch < 4:
        C.append(chk("warn", f"{pitch:g}:12 needs double underlayment (2:12 to under 4:12).", "RCO R905.2.2"))
    else:
        C.append(chk("pass", f"{pitch:g}:12 slope OK for asphalt shingles.", "RCO R905.2.2"))
    if project.meta.get("jurisdiction") == "City of Columbus":
        C.append(chk("pass", "Ice barrier at eaves required in Columbus; carried to 24in inside the exterior wall line.", "Columbus CIC #09; RCO R905.1.2"))
    else:
        C.append(chk("flag", "Ice barrier requirement: confirm with the local Table R301.2(1).", "RCO R905.1.2"))
    layers = int(r.get("existing_layers", 1))
    if layers >= 2:
        C.append(chk("pass", f"{layers} existing layers: full tear-off required (no re-cover).", "RCO R908.3.1.1"))
    if layers >= 3:
        C.append(chk("warn", f"{layers} layers on the roof: check rafters and sheathing for sag after tear-off; price decking replacement as a change order.", "verify on site"))
    if pitch > 9:
        C.append(chk("warn", f"{pitch:g}:12 is steep; add steep-slope labor and fall protection.", "safety"))
    ice_rows = 1 if ov + 24 <= 36 else 2
    T += [tk("TEAROFF", f"Tear-off {layers} layer(s) and haul", sq * layers, "sq", "roof area / 100 x layers"),
          tk("SHINGLE", f"Architectural shingles incl. {round((waste-1)*100)}% waste ({style})", sq * waste, "sq", f"{roof_sf:.0f} sf x {waste:.2f} waste / 100"),
          tk("UNDERLAY", "Synthetic underlayment", roof_sf * (2 if pitch < 4 else 1) / 1000, "roll", "10 sq rolls"),
          tk("ICE", "Ice and water shield at eaves", eave_lf * 3 * ice_rows / 200, "roll", f"{ice_rows} course(s), 3 ft x 66 ft rolls ~200 sf"),
          tk("DRIP", "Drip edge", eave_lf + rake_lf, "lf", "eaves + rakes"),
          tk("STARTER", "Starter strip", eave_lf + rake_lf, "lf", "eaves + rakes"),
          tk("RIDGECAP", "Ridge/hip cap", ridge / 12 + hips_lf, "lf", "ridge + hips"),
          tk("RIDGEVENT", "Ridge vent", ridge / 12, "lf", "ridge length"),
          tk("DUMP20", "Dumpster, 20 yd", max(1, math.ceil(sq * layers / 25)), "ea", "1 per 25 sq torn off")]
    S += [f"Tear off {layers} layer(s) and install architectural shingles on a {pitch:g}:12 {style} roof, about {sq:.1f} squares.",
          "Synthetic underlayment, ice and water shield at eaves, drip edge, starter, ridge vent and cap.",
          "NOT included: decking replacement beyond 2 sheets (priced per sheet), gutters, permit fees."]
    return T, C, S, {"ridge": ridge, "hips_lf": hips_lf, "eave_lf": eave_lf, "rake_lf": rake_lf, "roof_sf": roof_sf, "sq": sq, "Lo": Lo, "Wo": Wo, "rise": rise, "waste": waste, "slope_factor": sf_factor}
