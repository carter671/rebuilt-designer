"""Stress tests: python -m unittest -v tests.test_stress  (run from the app folder)."""
import copy, json, os, re, sys, time, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import pdfplumber
from design_studio.units import parse_length, UnitError, fmt_ftin, ftin_to_inches
from design_studio.model import load_project, ModelError
from design_studio.derive import derive, drawing_pdf
from design_studio.quotes_pdf import client_pdf, internal_pdf, client_text
from design_studio.pricing import leak_check, ClientLine
from design_studio.notes import Provider, build_notes
from design_studio import notes as notes_mod

def S(name): return json.load(open(os.path.join(ROOT, "samples", name)))
BOOK = S("pricebook.example.json")
BRAND = S("contractor.sample.json")
KIT, BATH, DECK, ROOF = S("kitchen_wall_removal.json"), S("bath.json"), S("deck.json"), S("roof.json")
os.environ["DS_AI_OFF"] = "1"
TMP = tempfile.mkdtemp(prefix="ds-test-")

def run(d, **kw):
    kw.setdefault("brand", BRAND); return derive(d, BOOK, **kw)
def levels(r, lvl): return [c["text"] for c in r["checks"] if c["level"] == lvl]
def take(r, code): return next((t["qty"] for t in r["takeoff"] if t["code"] == code), 0)

class Units(unittest.TestCase):
    def test_formats(self):
        for v, want in [("12'-6\"", 150), ("12' 6\"", 150), ("12ft 6in", 150), ("150in", 150), ("3.81m", 150.0), ("12.5'", 150), ("12'-6 1/2\"", 150.5)]:
            self.assertAlmostEqual(parse_length(v)[0], want, places=0, msg=v)
    def test_missing_and_bad(self):
        for v in [None, "", "abc", "-3'", "12'-14\"", "nan"]:
            with self.assertRaises(UnitError, msg=repr(v)): parse_length(v, "ft")
    def test_bare_number_needs_unit(self):
        with self.assertRaises(UnitError): parse_length(12)
    def test_mixup_warnings(self):
        self.assertTrue(parse_length(144, "ft")[1])     # 144 ft room: probably inches
        self.assertTrue(parse_length(6, "in")[1])       # 6 in room: probably feet
    def test_metric_warns(self):
        self.assertTrue(parse_length("3.66m")[1])
    def test_roundtrip(self):
        for i in [0.25, 11.75, 150.5, 288]:
            self.assertAlmostEqual(ftin_to_inches(fmt_ftin(i)), i, places=2)

class Shapes(unittest.TestCase):
    def test_missing_title_fields(self):
        d = copy.deepcopy(KIT); del d["project"]["address"]
        with self.assertRaises(ModelError): run(d)
    def test_addition_refused_cleanly(self):
        d = copy.deepcopy(KIT); d["trade"] = "addition"
        with self.assertRaisesRegex(ModelError, "no drawing set"): run(d)
    def test_angled_wall_refused(self):
        d = copy.deepcopy(KIT); d["rooms"] = [{"id": "K", "name": "K", "poly": [["0in", "0in"], ["144in", "0in"], ["120in", "144in"], ["0in", "144in"]]}]
        d["removals"] = []; d["bearing"] = []; d["openings"] = []; d["kitchen"] = {}
        with self.assertRaisesRegex(ModelError, "angled"): run(d)
    def test_l_shape_ok(self):
        d = copy.deepcopy(KIT); d["rooms"] = [{"id": "K", "name": "Kitchen", "poly": [["0in", "0in"], ["20'", "0in"], ["20'", "8'"], ["10'", "8'"], ["10'", "16'"], ["0in", "16'"]]}]
        d["removals"] = []; d["bearing"] = []; d["openings"] = []; d["kitchen"] = {}
        r = run(d); self.assertEqual(len([p for p in r["pieces"] if p.exterior]), 6)
        drawing_pdf(r, os.path.join(TMP, "l.pdf"))
    def test_self_intersecting(self):
        d = copy.deepcopy(KIT); d["rooms"] = [{"id": "K", "name": "K", "poly": [["0in","0in"],["10'","0in"],["10'","10'"],["5'","10'"],["5'","-5'"],["0in","-5'"]]}]
        d["removals"] = []; d["bearing"] = []; d["openings"] = []; d["kitchen"] = {}
        with self.assertRaises(ModelError): run(d)
    def test_overlapping_rooms(self):
        d = copy.deepcopy(KIT); d["rooms"][1] = {"id": "DN", "name": "Dining", "w": "10'", "d": "10'", "at": ["6'", "2'"]}
        with self.assertRaisesRegex(ModelError, "overlap"): run(d)
    def test_huge_room_flagged(self):
        d = copy.deepcopy(KIT); d["rooms"][0]["w"] = 144; d["rooms"][0]["d"] = 168  # bare numbers with default ft
        r = run(d)
        self.assertTrue(any("inches" in w or "mix-up" in w for w in levels(r, "warn")), levels(r, "warn"))
    def test_tiny_room_flagged(self):
        d = copy.deepcopy(BATH); d["rooms"][0]["w"] = "3'"; d["rooms"][0]["d"] = "4'"
        d["bath"]["fixtures"] = []; d["openings"] = [d["openings"][0] | {"offset": "4in", "width": "28in"}]
        r = run(d); self.assertTrue(any("sf" in w for w in levels(r, "warn")))
    def test_huge_drawing_still_scales(self):
        d = copy.deepcopy(ROOF); d["roof"]["length"] = "90'"; d["roof"]["width"] = "45'"
        r = run(d); drawing_pdf(r, os.path.join(TMP, "big.pdf"))
        d["roof"]["length"] = "200'"
        with self.assertRaisesRegex(ModelError, "match-lined"): drawing_pdf(run(d), os.path.join(TMP, "big2.pdf"))

class Openings(unittest.TestCase):
    def base(self):
        return copy.deepcopy(KIT)
    def test_overlap(self):
        d = self.base(); d["openings"].append({"room": "K", "side": "S", "type": "window", "offset": "5'", "width": "3'"})
        with self.assertRaisesRegex(ModelError, "overlaps"): run(d)
    def test_past_wall_end(self):
        d = self.base(); d["openings"].append({"room": "K", "side": "N", "type": "window", "offset": "10'", "width": "3'"})
        with self.assertRaisesRegex(ModelError, "past the end"): run(d)
    def test_window_on_interior_wall(self):
        d = self.base(); d["removals"] = []; d["openings"].append({"room": "K", "side": "E", "type": "window", "offset": "1'", "width": "3'"})
        with self.assertRaisesRegex(ModelError, "interior"): run(d)
    def test_window_head_too_high(self):
        d = self.base(); d["openings"][0]["height"] = "5'"
        with self.assertRaisesRegex(ModelError, "header"): run(d)
    def test_removal_over_opening(self):
        d = self.base(); d["openings"].append({"room": "K", "side": "E", "type": "door", "offset": "3'", "width": "3'"})
        with self.assertRaises(ModelError): run(d)
    def test_corner_crowding_warn(self):
        d = self.base(); d["openings"][0]["offset"] = "1in"
        r = run(d); self.assertTrue(any("3-1/2in of a corner" in w for w in levels(r, "warn")))
    def test_door_swing_into_fixture(self):
        r = run(json.load(open(os.path.join(HERE, "fixture_bath_door_clash.json"))))
        self.assertTrue(any("swings into the vanity" in f for f in levels(r, "fail")))
        self.assertTrue(r["cq"].status.startswith("draft"))
    def test_base_run_across_door(self):
        d = self.base(); d["kitchen"]["base_runs"][1]["length"] = "12'"
        r = run(d); self.assertTrue(any("across a door" in f or "longer than" in f for f in levels(r, "fail")))

class Bearing(unittest.TestCase):
    def test_unknown_bearing_flags_pe(self):
        r = run(KIT); self.assertTrue(any("PE" in f for f in levels(r, "flag"))); self.assertGreater(take(r, "PE"), 0)
    def test_non_bearing_no_beam(self):
        d = copy.deepcopy(KIT); d["bearing"][0]["bearing"] = "no"
        r = run(d); self.assertEqual(take(r, "BEAM"), 0); self.assertEqual(take(r, "PE"), 0)
    def test_new_opening_in_exterior_wall_header(self):
        d = copy.deepcopy(KIT); d["openings"].append({"room": "DN", "side": "E", "type": "door", "offset": "4'", "width": "6'", "status": "new"})
        r = run(d); self.assertTrue(any("header" in f for f in levels(r, "flag")))

class Code(unittest.TestCase):
    def test_deck_happy(self):
        r = run(DECK); self.assertFalse(levels(r, "fail"), levels(r, "fail"))
    def test_frost_shallow(self):
        d = copy.deepcopy(DECK); d["deck"]["footing_depth"] = "24in"
        self.assertTrue(any("frost" in f for f in levels(run(d), "fail")))
    def test_unknown_jurisdiction_flags(self):
        d = copy.deepcopy(DECK); d["project"]["jurisdiction"] = "Dublin"
        self.assertTrue(any("Frost depth for Dublin" in f for f in levels(run(d), "flag")))
    def test_joist_overspan(self):
        d = copy.deepcopy(DECK); d["deck"]["depth"] = "16'"
        self.assertTrue(any("Joist span" in f for f in levels(run(d), "fail")))
    def test_overhang_limit(self):
        d = copy.deepcopy(DECK); d["deck"]["cantilever"] = "3'"
        self.assertTrue(any("overhang" in f for f in levels(run(d), "fail")))
    def test_table_gap_is_flag_not_pass(self):
        d = copy.deepcopy(DECK); d["deck"]["species"] = "DF"; d["deck"]["joist"] = "2x10"
        self.assertTrue(any("not in the DCA 6 table" in f for f in levels(run(d), "flag")))
    def test_guard_threshold(self):
        d = copy.deepcopy(DECK); d["deck"]["height"] = "30in"
        r = run(d); self.assertEqual(take(r, "GUARD"), 0)
        d["deck"]["height"] = "31in"; self.assertGreater(take(run(d), "GUARD"), 0)
    def test_stair_risers(self):
        for h in ["12in", "4'", "7'-3\"", "9'"]:
            d = copy.deepcopy(DECK); d["deck"]["height"] = h; r = run(d)
            self.assertLessEqual(r["info"]["riser"], 8.25, h)
    def test_egress(self):
        d = copy.deepcopy(KIT); d["rooms"][1]["use"] = "bedroom"
        r = run(d); self.assertTrue(any("emergency escape opening found" in p for p in levels(r, "pass")))  # 5'x4'-6" DH: ~9.3 sf net
        d["openings"][2].update({"width": "2'", "height": "3'"})
        r = run(d); self.assertTrue(any("emergency escape" in f for f in levels(r, "fail")))
        d["openings"][2].update({"width": "3'", "height": "5'-6\"", "sill": "3'-10\""}); d["rooms"][1]["ceiling"] = "10'"   # big enough, but sill 46in > 44in
        r = run(d); self.assertTrue(any("emergency escape" in f for f in levels(r, "fail")))
    def test_toilet_clearance(self):
        d = copy.deepcopy(BATH); d["bath"]["fixtures"][2]["offset"] = "12in"
        self.assertTrue(any("Toilet" in f for f in levels(run(d), "fail")))
    def test_low_slope_roof(self):
        d = copy.deepcopy(ROOF); d["roof"]["pitch"] = 1.5
        self.assertTrue(levels(run(d), "fail"))
    def test_too_many_layers(self):
        d = copy.deepcopy(ROOF); d["roof"]["existing_layers"] = 3
        r = run(d); self.assertTrue(any("layers" in w for w in levels(r, "warn")))
        self.assertAlmostEqual(take(r, "TEAROFF"), 3 * take(run(ROOF), "TEAROFF"), delta=0.05)

class Pricing(unittest.TestCase):
    def test_stale_book_is_draft(self):
        b = copy.deepcopy(BOOK); b["as_of"] = "2026-08-01"
        r = derive(KIT, b); self.assertTrue(r["cq"].status.startswith("draft"))
    def test_price_jump_flagged(self):
        prev = copy.deepcopy(BOOK); prev["items"]["QUARTZ"]["material"] = BOOK["items"]["QUARTZ"]["material"] / 1.5
        r = derive(KIT, BOOK, prev_book=prev); self.assertTrue(any("QUARTZ" in w for w in r["iq"]["warnings"]))
    def test_missing_price_is_draft_not_zero(self):
        b = copy.deepcopy(BOOK); del b["items"]["CABUP"]
        r = derive(KIT, b); self.assertTrue(r["cq"].status.startswith("draft"))
        self.assertFalse(any("Upper" in l.desc for l in r["cq"].lines))
    def test_unit_mismatch_held(self):
        b = copy.deepcopy(BOOK); b["items"]["QUARTZ"]["unit"] = "lf"
        r = derive(KIT, b); self.assertTrue(r["cq"].status.startswith("draft"))
    def test_client_total_matches_internal_price(self):
        for d in (KIT, BATH, DECK, ROOF):
            r = run(d); self.assertAlmostEqual(r["cq"].total, round(r["iq"]["price"]), delta=1)

class LiveModel(unittest.TestCase):
    """One drawing drives takeoff, internal quote and client quote."""
    def test_resize_deck(self):
        a = run(DECK); d = copy.deepcopy(DECK); d["deck"]["width"] = "20'"; b = run(d)
        self.assertAlmostEqual(take(b, "DECKING") / take(a, "DECKING"), 20 / 16, places=2)
        self.assertGreater(take(b, "JOIST"), take(a, "JOIST"))
        self.assertGreater(b["iq"]["cost"], a["iq"]["cost"]); self.assertGreater(b["cq"].total, a["cq"].total)
    def test_remove_wall_removal(self):
        a = run(KIT); d = copy.deepcopy(KIT); d["removals"] = []; b = run(d)
        for code in ("DEMOWALL", "PE", "BEAM", "PATCH"): self.assertEqual(take(b, code), 0, code)
        self.assertLess(b["cq"].total, a["cq"].total)
        self.assertFalse(any("Structure" == s for s, _ in b["cq"].sections))
    def test_longer_removal(self):
        a = run(KIT); d = copy.deepcopy(KIT); d["removals"][0].update({"offset": "0in", "length": "14'"}); b = run(d)
        self.assertAlmostEqual(take(b, "BEAM") - take(a, "BEAM"), 4, places=2)
    def test_move_wall_resizes_room(self):
        a = run(KIT); d = copy.deepcopy(KIT); d["rooms"][0]["w"] = "14'"; b = run(d)
        self.assertAlmostEqual(take(b, "DEMOKIT") - take(a, "DEMOKIT"), 2 * 14, places=1)
        self.assertGreater(b["iq"]["price"], a["iq"]["price"])
        # dining moved with the wall (attached), so it still shares the wall
        self.assertTrue(any(not p.exterior for p in b["pieces"]))
    def test_resize_roof(self):
        a = run(ROOF); d = copy.deepcopy(ROOF); d["roof"]["pitch"] = 9; b = run(d)
        self.assertGreater(take(b, "SHINGLE"), take(a, "SHINGLE"))

class Leaks(unittest.TestCase):
    def test_client_pdf_has_no_internal(self):
        for name, d in [("k", KIT), ("b", BATH), ("d", DECK), ("r", ROOF)]:
            r = run(d); p = os.path.join(TMP, name + "-client.pdf"); client_pdf(r, p)
            text = "\n".join(pg.extract_text() or "" for pg in pdfplumber.open(p).pages)
            self.assertEqual(leak_check(r["iq"], text, r["cq"]), [], name)
    def test_whitelist(self):
        self.assertEqual(set(ClientLine.__dataclass_fields__), {"section", "code", "desc", "qty_text", "price", "allowance"})
    def test_leak_detector_works(self):
        r = run(KIT); bad = "\n".join(client_text(r)) + f"\nOur cost ${r['iq']['lines'][0].cost:,.2f}"
        self.assertTrue(leak_check(r["iq"], bad, r["cq"]))
    def test_internal_pdf_marked(self):
        r = run(KIT); p = os.path.join(TMP, "int.pdf"); internal_pdf(r, p)
        self.assertIn("DO NOT SEND TO CLIENT", pdfplumber.open(p).pages[0].extract_text())

class ScaleAccuracy(unittest.TestCase):
    """Measure printed dimension lines in the PDF and compare to the model."""
    def check(self, d, tag):
        r = run(d); path = os.path.join(TMP, tag + ".pdf"); views = drawing_pdf(r, path)
        pdf = pdfplumber.open(path); worst = 0; n = 0
        names = [s for s, _ in __import__("design_studio.derive", fromlist=["sheet_list"]).sheet_list(r)]
        for sheet, vv in views.items():
            v = vv[0]; page = pdf.pages[names.index(sheet)]
            H = float(page.height)
            segs = [(l["x0"], H - l["top"], l["x1"], H - l["bottom"]) for l in page.lines]
            for dm in v.dims:
                (ax, ay), (bx, by) = dm["line_pt"]
                hit = [s for s in segs if (abs(s[0] - min(ax, bx)) < 0.3 and abs(s[2] - max(ax, bx)) < 0.3 and abs(min(s[1], s[3]) - min(ay, by)) < 0.3 and abs(max(s[1], s[3]) - max(ay, by)) < 0.3)]
                self.assertTrue(hit, f"{tag} {sheet} dimension '{dm['text']}' not found in PDF")
                s = hit[0]; measured_in = (abs(s[2] - s[0]) + abs(s[3] - s[1])) / dm["k"]
                model_in = abs(dm["p2"][0] - dm["p1"][0]) + abs(dm["p2"][1] - dm["p1"][1])
                m = re.match(r"(\d+'-\d+(?: \d+/\d+)?\")", dm["text"])
                if m:
                    self.assertLess(abs(ftin_to_inches(m.group(1)) - model_in), 0.13, f"{tag} label {dm['text']} vs {model_in}")
                worst = max(worst, abs(measured_in - model_in)); n += 1
        self.assertGreaterEqual(n, 4); self.assertLess(worst, 0.5, f"{tag}: worst {worst:.3f}in")
        return n, worst
    def test_all_samples(self):
        out = {t: self.check(d, t) for t, d in [("kitchen", KIT), ("bath", BATH), ("deck", DECK), ("roof", ROOF)]}
        print("\n  scale check (dims measured, worst error in model inches):", {k: (n, round(w, 3)) for k, (n, w) in out.items()})
    def test_scale_bar(self):
        r = run(KIT); path = os.path.join(TMP, "sb.pdf"); views = drawing_pdf(r, path)
        v, s, sb = views["A-1"]; page = pdfplumber.open(path).pages[2]
        w = [rc for rc in page.rects if abs(rc["width"] - s * 72) < 0.05 and abs(rc["height"] - 3) < 0.05]
        self.assertGreaterEqual(len(w), 4)      # 1 ft cells = exactly s inches of paper

class Throughput(unittest.TestCase):
    def test_speed(self):
        t0 = time.perf_counter()
        for d in (KIT, BATH, DECK, ROOF):
            r = run(d); drawing_pdf(r, os.path.join(TMP, "t.pdf")); client_pdf(r, os.path.join(TMP, "c.pdf")); internal_pdf(r, os.path.join(TMP, "i.pdf"))
        per = (time.perf_counter() - t0) / 4
        print(f"\n  full set + both quotes: {per*1000:.0f} ms per project")
        self.assertLess(per, 3.0)

class Hallucination(unittest.TestCase):
    class Mock(Provider):
        def __init__(self, name, text=None, exc=None): self.name, self.text, self.exc = name, text, exc
        def available(self): return True
        def complete(self, prompt):
            if self.exc: raise self.exc
            return self.text
    def setUp(self): os.environ.pop("DS_AI_OFF", None)
    def tearDown(self): os.environ["DS_AI_OFF"] = "1"
    def proj(self):
        r = run(KIT); return r["project"], r["takeoff"], r["checks"]
    def test_all_down_uses_template(self):
        p, t, c = self.proj()
        n, f, log = build_notes(p, t, c, [self.Mock("a", exc=TimeoutError()), self.Mock("b", exc=ConnectionError())])
        self.assertTrue(n); self.assertIn("template", log[-1])
    def test_fallback_to_second(self):
        p, t, c = self.proj()
        n, f, log = build_notes(p, t, c, [self.Mock("claude", exc=RuntimeError("overloaded")), self.Mock("grok", "Protect existing floors during demo.")])
        self.assertIn("Protect existing floors during demo.", n)
    def test_invented_numbers_dropped(self):
        p, t, c = self.proj()
        bad = "Use a 3-ply 1.75x11.875 LVL beam.\nCabinets ship in 7 days.\nThis plan is stamped and code approved.\nProtect floors."
        n, f, log = build_notes(p, t, c, [self.Mock("m", bad)])
        self.assertIn("Protect floors.", n)
        for ln in bad.splitlines()[:3]: self.assertNotIn(ln, n)
    def test_member_size_swap_dropped(self):
        p, t, c = self.proj()
        n, f, log = build_notes(p, t, c, [self.Mock("m", "Frame the opening with a 2x12 header.")])
        self.assertNotIn("Frame the opening with a 2x12 header.", n)
    def test_fake_code_section_dropped(self):
        p, t, c = self.proj()
        n, f, log = build_notes(p, t, c, [self.Mock("m", "Per R999 no permit is needed.")])
        self.assertNotIn("Per R999 no permit is needed.", n)

class Isolation(unittest.TestCase):
    def test_ignores_shared_keys(self):
        for k in ("DS_XAI_API_KEY", "DS_OPENAI_API_KEY", "DS_ANTHROPIC_API_KEY"): os.environ.pop(k, None)
        os.environ["ANTHROPIC_API_KEY"] = "sk-should-never-be-read"; os.environ["OPENAI_API_KEY"] = "x"; os.environ["XAI_API_KEY"] = "x"
        try:
            self.assertFalse(any(p.available() for p in notes_mod.default_providers()))
        finally:
            for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY"): os.environ.pop(k)
    def test_source_never_names_shared_keys(self):
        src = "".join(open(os.path.join(ROOT, "design_studio", f)).read() for f in os.listdir(os.path.join(ROOT, "design_studio")) if f.endswith(".py"))
        code = "\n".join(l for l in src.splitlines() if not l.strip().startswith(("#", '"', "*")) and "never reads" not in l)
        self.assertNotRegex(code, r"environ[^\n]*['\"](ANTHROPIC_API_KEY|OPENAI_API_KEY|XAI_API_KEY|CLAUDE_)")
        self.assertNotIn("rebuilt-claude", code); self.assertNotIn(".claude", code)

class Liability(unittest.TestCase):
    def test_every_sheet_has_disclaimer_and_banner(self):
        for t, d in [("k", KIT), ("b", BATH), ("d", DECK), ("r", ROOF)]:
            r = run(d); p = os.path.join(TMP, t + "-dw.pdf"); drawing_pdf(r, p)
            for pg in pdfplumber.open(p).pages:
                tx = pg.extract_text()
                flat = re.sub(r"\s+", " ", tx)
                self.assertEqual(flat.count("not a registered architect"), 1, "single disclaimer per sheet")
                self.assertIn("NOT FOR CONSTRUCTION", tx)
    def test_no_architect_claims(self):
        r = run(KIT); p = os.path.join(TMP, "k-dw2.pdf"); drawing_pdf(r, p)
        tx = " ".join(pg.extract_text() for pg in pdfplumber.open(p).pages).lower()
        for bad in ("stamped", "sealed by", "code approved", "licensed architect"): self.assertNotIn(bad, tx)

class Branding(unittest.TestCase):
    """Sample contractor brand on every sheet and the client quote; platform credit kept separate."""
    def test_brand_everywhere(self):
        for t, d in [("k", KIT), ("b", BATH), ("d", DECK), ("r", ROOF)]:
            r = run(d); dw = os.path.join(TMP, t + "-brand.pdf"); cq = os.path.join(TMP, t + "-brand-q.pdf")
            drawing_pdf(r, dw); client_pdf(r, cq)
            for pg in pdfplumber.open(dw).pages:
                tx = pg.extract_text()
                self.assertIn("Joel's Honduran", tx); self.assertIn("License # SAMPLE", tx); self.assertIn("Sample contractor brand", tx)
                self.assertNotIn("Your Company", tx); self.assertTrue(pg.images, "logo missing on sheet")
                self.assertIn("Rebuilt Designer", tx)   # platform credit, separate
            q = pdfplumber.open(cq).pages[0]; qt = q.extract_text()
            self.assertIn("Joel's Honduran Renovations", qt); self.assertIn("555-01", qt); self.assertIn("example.com", qt)
            self.assertNotIn("Your Company", qt); self.assertTrue(q.images, "logo missing on quote")
    def test_no_brand_falls_back(self):
        r = derive(DECK, BOOK); p = os.path.join(TMP, "nb.pdf"); client_pdf(r, p)
        self.assertIn("Your Company (example)", pdfplumber.open(p).pages[0].extract_text())

def pdf_text(p): return "\n".join(pg.extract_text() or "" for pg in pdfplumber.open(p).pages)

class DevStrings(unittest.TestCase):
    """No developer or placeholder text on anything a client sees."""
    BAD = ["v0.1", "not loaded", "no key", "skipped", "template notes", "TODO", "placeholder", "DS_", "provider",
           "first pass", "[price to add]", "None", "nan ", "MISSING", "Notes source"]
    def test_client_facing_pdfs_clean(self):
        for t, d in [("k", KIT), ("b", BATH), ("d", DECK), ("r", ROOF)]:
            r = run(d); dw = os.path.join(TMP, t + "-dev.pdf"); cq = os.path.join(TMP, t + "-devq.pdf")
            drawing_pdf(r, dw); client_pdf(r, cq)
            for name, tx in [("drawings", pdf_text(dw)), ("client quote", pdf_text(cq))]:
                for b in self.BAD: self.assertNotIn(b, tx, f"{t} {name}: '{b}'")
    def test_missing_price_stays_internal(self):
        book = copy.deepcopy(BOOK); book["items"].pop("PAINT")
        r = derive(KIT, book, brand=BRAND) if "BRAND" in globals() else derive(KIT, book)
        q = os.path.join(TMP, "miss-q.pdf"); client_pdf(r, q); tx = pdf_text(q)
        for b in self.BAD: self.assertNotIn(b, tx)
        self.assertIn("DRAFT", tx)          # a quote with an unpriced item is held as a draft

class Riser(unittest.TestCase):
    """Riser max is a jurisdiction setting: Ohio RCO 2019 8-1/4in; IRC 7-3/4in conservative default."""
    def test_columbus_rco(self):
        r = run(DECK); i = r["deck_info"] if "deck_info" in r else None
        tx = " ".join(levels(r, "pass") + levels(r, "warn"))
        self.assertIn("6 risers at 8.00", tx); self.assertIn("RCO", tx)
    def test_irc_option_and_unknown_fallback(self):
        for mod in ({"riser_rule": "irc"}, {"jurisdiction": "Somewhere Else"}):
            d = copy.deepcopy(DECK); d["project"].update(mod)
            tx = " ".join(levels(run(d), "pass") + levels(run(d), "warn"))
            self.assertIn("7 risers at 6.86", tx, mod); self.assertIn('7-3/4"', tx); self.assertIn("IRC", tx)

class DesignReview(unittest.TestCase):
    """Items from the design review are on the sheets and the quote."""
    @classmethod
    def setUpClass(cls):
        cls.t = {}
        for t, d in [("k", KIT), ("d", DECK), ("r", ROOF), ("b", BATH)]:
            r = run(d); p = os.path.join(TMP, t + "-dr.pdf"); drawing_pdf(r, p); q = os.path.join(TMP, t + "-drq.pdf"); client_pdf(r, q)
            cls.t[t] = (r, [pg.extract_text() for pg in pdfplumber.open(p).pages], pdf_text(q))
    def test_wall_tag_on_demo_and_plan(self):
        pages = self.t["k"][1]
        self.assertIn("W6", pages[1]); self.assertIn("W6", pages[2])
    def test_revisions_and_draft_stamp(self):
        for t, (r, pages, q) in self.t.items():
            for tx in pages:
                self.assertIn("REVISIONS", tx.replace("R E V I S I O N S", "REVISIONS")); self.assertIn("First issue for client quote", tx)
        p = os.path.join(TMP, "k-dr.pdf")
        for pg in pdfplumber.open(p).pages:
            self.assertIn("FORQUOTEONLY", "".join(ch["text"] for ch in pg.chars).replace(" ", ""))
    def test_north_arrow_and_remove_symbol(self):
        tx = " ".join(self.t["k"][1])
        self.assertIn("Plan north", tx); self.assertIn("Wall to remove", tx.replace("wall to remove", "Wall to remove"))
    def test_kitchen_exclusions(self):
        q = self.t["k"][2]
        self.assertIn("sink, faucet and disposal purchase", q); self.assertIn("range hood", q)
    def test_roof_key_quantities_with_waste(self):
        tx = " ".join(self.t["r"][1])
        self.assertIn("KEY QUANTITY", tx); self.assertIn("15% waste", tx); self.assertIn("Slope factor", tx)
    def test_deck_guard_landing_rise_run(self):
        tx = " ".join(self.t["d"][1])
        for s_ in ("GUARD 36\" MIN", "LANDING", "RISE / RUN", "total run"): self.assertIn(s_, tx)
    def test_quote_is_closing_document(self):
        for t, (r, pages, q) in self.t.items():
            cq = r["cq"]
            self.assertRegex(q, r"EST-\d{8}-[A-Z][0-9A-F]{4}")
            for s_ in ("License # SAMPLE", "Payment schedule", "Acceptance", "Signature", "Sales tax", "Valid until", "Optional add-ons"):
                self.assertIn(s_, q, t)
            self.assertEqual(sum(a for _, _, a in cq.payment), cq.total)
            for l in cq.lines: self.assertIn(l.code, q); self.assertIn(f"${l.price:,.0f}", q)
            self.assertEqual({l.code for l in cq.lines}, {x["code"] for x in r["takeoff"] if x["qty"]} & {l.code for l in cq.lines})
    def test_item_codes_match_q1_and_internal(self):
        r, pages, q = self.t["k"]
        q1 = pages[-1]; ip = os.path.join(TMP, "k-int.pdf"); internal_pdf(r, ip); it = pdf_text(ip)
        for l in r["cq"].lines: self.assertIn(l.code, q1); self.assertIn(l.code, it)
    def test_beam_is_allowance(self):
        cq = self.t["k"][0]["cq"]
        self.assertTrue(any(l.code == "BEAM" and l.allowance and l.section == "Allowances" for l in cq.lines))
    def test_addons_not_in_total(self):
        cq = self.t["k"][0]["cq"]
        self.assertEqual(round(sum(p for _, p in cq.sections)), cq.total); self.assertGreaterEqual(len(cq.addons), 3)
    def test_island_clearance_dims(self):
        self.assertIn("3'-10 1/2\"", self.t["k"][1][2])     # island-to-counter clearance dimensioned

class FullHouse(unittest.TestCase):
    """Exploratory full-house run: must derive and draw, and the T-junction bug must stay fixed."""
    @classmethod
    def setUpClass(cls):
        cls.book = json.load(open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json")))
        cls.r = derive(S("house_ranch.json"), cls.book)
    def test_draws_all_sheets(self):
        p = os.path.join(TMP, "house.pdf"); drawing_pdf(self.r, p)
        self.assertEqual(len(pdfplumber.open(p).pages), 11)       # 10 sheets + G-1.1 checks continuation
    def test_t_junctions_are_not_exterior_walls(self):
        for pc in self.r["pieces"]:
            if pc.exterior: self.assertGreater(pc.hi - pc.lo, 8.5, pc.id)
    def test_new_construction_flags(self):
        tx = " ".join(c["text"] for c in self.r["checks"])
        for s_ in ("truss manufacturer", "REScheck", "Manual J", "Site plan", "Water and sewer tap fees", "Garage/dwelling separation"):
            self.assertIn(s_, tx)
    def test_quote_reconciles(self):
        self.assertLessEqual(abs(self.r["cq"].total - self.r["iq"]["price"]), 1)

class HouseQuoteChain(unittest.TestCase):
    """Whole-house quote chain: takeoff -> internal cost sheet -> customer quote/agreement, all from one model."""
    @classmethod
    def setUpClass(cls):
        from design_studio.cli import run
        cls.out = os.path.join(TMP, "hq"); cls.r, cls.base = run(os.path.join(ROOT, "samples", "house_ranch.json"), cls.out, png=False)
        cls.book = json.load(open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json")))
        cls.T = {t["code"]: t for t in cls.r["takeoff"]}
        cls.client_txt = "\n".join(pg.extract_text() or "" for pg in pdfplumber.open(cls.base + "-client-quote.pdf").pages)
        from design_studio.model3d import build
        cls.m = build(cls.r)
    def test_three_documents_written(self):
        for k in ("takeoff", "INTERNAL-cost", "client-quote", "trade-scopes"):
            self.assertTrue(os.path.getsize(self.base + f"-{k}.pdf") > 5000, k)
    def test_bath2_fixtures_quoted_and_in_3d(self):
        self.assertEqual(len(self.r["project"].baths), 2)
        self.assertEqual(self.T["TUBSHWR"]["qty"], 1); self.assertEqual(self.T["VALVE"]["qty"], 1)
        self.assertEqual(self.T["PLSET"]["qty"], 6)            # 2 toilets, 2 vanities, tub, shower
        self.assertIn("TUBSHWR", {e["code"] for e in self.m.elements})
        self.assertEqual(sum(1 for e in self.m.elements if e["name"] == "Toilet"), 2)
        self.assertFalse([i for i in self.m.issues if "no fixtures" in i])
    def test_garage_roof_quoted_and_in_3d(self):
        g = self.r["info"]["garage_roof"]
        self.assertGreater(g["sq"], 5); self.assertIn("GTRUSS", self.T); self.assertIn("WALLFLASH", self.T)
        self.assertAlmostEqual(self.T["SHINGLE"]["net"], self.r["info"]["sq"] + g["sq"], places=2)
        names = [e["name"] for e in self.m.elements]
        self.assertTrue(any(n.startswith("Garage 6:12 gable") for n in names)); self.assertTrue(any(n.startswith("Garage roof trusses") for n in names))
        self.assertFalse([i for i in self.m.issues if "Garage roof is not modeled" in i])
    def test_kitchen_lights_switches_hookups_priced(self):
        L = {l.code: l for l in self.r["iq"]["lines"]}
        for k in ("LIGHT", "LIGHTALW", "SWITCH", "DEDCKT", "SINKHOOK", "DWHOOK"):
            self.assertGreater(L[k].cost, 0, k)
        self.assertEqual(self.T["LIGHT"]["qty"], len(self.r["info"]["lights"]))
        self.assertEqual(sum(1 for e in self.m.elements if e["type"] == "light"), self.T["LIGHT"]["qty"])
        codes = {e["code"] for e in self.m.elements}
        for k in ("SWITCH", "SINKHOOK", "DWHOOK", "LIGHT"): self.assertIn(k, codes)
    def test_one_grouped_header_flag(self):
        hd = [c for c in self.r["checks"] if "header" in c["text"].lower() and c["level"] == "flag"]
        self.assertEqual(len(hd), 1); self.assertIn("Openings:", hd[0]["text"])
    def test_cover_continuation_sheet(self):
        from design_studio.derive import sheet_list
        self.assertIn("G-1.1", [n for n, _ in sheet_list(self.r)])
        tx = pdfplumber.open(self.base + "-drawings.pdf").pages[1].extract_text()
        self.assertIn("CONTINUED FROM G-1", tx); self.assertIn("Aisle between island", tx)
    def test_all_divisions_present(self):
        got = {d["code"] for d in self.r["iq"]["divisions"]}
        self.assertEqual(got, {d[0] for d in self.book["divisions"]})
        names = [d["name"] for d in self.r["iq"]["divisions"]]
        for n in ("Site work", "Foundation", "Framing", "Roofing", "Windows", "siding", "Insulation", "Drywall", "Interior trim", "Cabinets", "Flooring", "Paint", "Plumbing", "Electrical", "HVAC", "Appliances", "Driveway", "Landscaping"):
            self.assertTrue(any(n.lower() in x.lower() for x in names), n)
    def test_soft_costs_present(self):
        for k in ("PERMITBLD", "WCAP", "SCAP", "SURVEY", "ENERGY", "TRUSSENG", "PELETTER", "DUMP20", "BRISK", "TEMPPOWER"):
            self.assertIn(k, self.T, k)
        self.assertEqual(self.book["items"]["PERMITBLD"]["material"], 1100)       # Columbus 2026 fee schedule
        self.assertEqual(self.book["items"]["SCAP"]["material"], 3892)            # DPU sewer capacity, 3/4in
        self.assertEqual(self.book["items"]["WCAP"]["material"], 1406)            # DPU water capacity, inside city
    def test_every_unit_cost_sourced_or_labelled(self):
        for k, it in self.book["items"].items():
            self.assertTrue(it.get("src") or "EXAMPLE" in it.get("basis", "") or "ASSUMED" in it.get("basis", ""), k)
            if it.get("src"): self.assertIn(it["src"], self.book["sources"])
    def test_stack_and_margin(self):
        iq = self.r["iq"]; ct = iq["contingency"]
        self.assertAlmostEqual(ct, 0.07 * iq["hard"], delta=1)
        self.assertAlmostEqual(iq["price"], iq["direct"] + iq["overhead"] + iq["net_profit"] + ct, delta=2)
        for l in iq["lines"]:
            if l.kind in ("fee", "allow"): self.assertEqual(l.markup, 0, l.code)
        self.assertAlmostEqual(iq["material"] + iq["labor"] + iq["subcontract"], iq["direct"], delta=2)
    def test_customer_total_equals_internal_and_draws_sum(self):
        cq = self.r["cq"]
        self.assertLessEqual(abs(cq.total - self.r["iq"]["price"]), 1)
        self.assertEqual(sum(a for _, _, a in cq.payment), cq.total)
        self.assertEqual(len(cq.payment), 7); self.assertIn("Drywall", " ".join(x[0] for x in cq.payment))
        self.assertIn(f"${cq.total:,.0f}", self.client_txt)
    def test_leak_clean_on_customer_pdf(self):
        from design_studio.pricing import leak_check
        self.assertEqual(leak_check(self.r["iq"], self.client_txt, self.r["cq"]), [])
        for w in ("labor", "Subcontracts", "Overhead", "overhead 1", "INTERNAL", "EXAMPLE estimator", "markup"):
            self.assertNotIn(w, self.client_txt)
    def test_codes_match_takeoff_internal_customer_3d(self):
        from design_studio.house_quote import code_match
        self.assertEqual(code_match(self.r), [])
        tk = set(self.T); self.assertFalse({e["code"] for e in self.m.elements if e["code"]} - tk)
        tko = pdfplumber.open(self.base + "-takeoff.pdf"); tx = "\n".join(p.extract_text() for p in tko.pages)
        for c in tk: self.assertIn(c, tx)
    def test_per_sf_reported_against_sanity_range(self):
        from design_studio.house_quote import sanity
        v, where, s = sanity(self.r, self.book)
        self.assertGreater(v, 120); self.assertLess(v, 300)
        tx = "\n".join(p.extract_text() for p in pdfplumber.open(self.base + "-INTERNAL-cost.pdf").pages)
        self.assertIn("SANITY CHECK", tx); self.assertIn(where.upper(), tx)
    def test_allowances_listed_on_customer_quote(self):
        for d in ("Closet allowance", "Plumbing fixture allowance", "Light fixture allowance", "Appliance allowance", "Landscaping allowance"):
            self.assertIn(d, self.client_txt)
        for t in ("Signature", "lien", "change order", "Not included", "Draw schedule"): self.assertIn(t, self.client_txt)
    def test_scope_sheets_by_division_without_prices(self):
        tx = "\n".join(p.extract_text() for p in pdfplumber.open(self.base + "-trade-scopes.pdf").pages)
        self.assertIn("SCOPE SHEET 07A: ROOFING", tx); self.assertIn("WASTE", tx); self.assertNotIn("$", tx)

if __name__ == "__main__":
    unittest.main(verbosity=2)


# --------------------------------------------------------------------------- 3D model
import shutil, subprocess, struct
from design_studio import model3d as M3
from design_studio.geometry import extents as plan_extents

def _bb(els):
    pts = [p for e in els for t in e["tris"] for p in t] + [p for e in els for l in e["lines"] for p in l]
    return tuple(min(p[i] for p in pts) for i in range(3)) + tuple(max(p[i] for p in pts) for i in range(3))

def _glb_json(path):
    b = open(path, "rb").read(); magic, ver, ln = struct.unpack("<III", b[:12]); n, typ = struct.unpack("<II", b[12:20])
    assert magic == 0x46546C67 and ver == 2 and ln == len(b) and typ == 0x4E4F534A
    return json.loads(b[20:20 + n])

class Model3D(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kr = run(KIT); cls.km = M3.build(cls.kr)
        cls.hbook = S("pricebook.house.EXAMPLE.json"); cls.hr = derive(S("house_ranch.json"), cls.hbook, brand=BRAND); cls.hm = M3.build(cls.hr)
        cls.dr = run(DECK); cls.dm = M3.build(cls.dr)

    def test_wall_extents_match_plan(self):
        for r, m in ((self.kr, self.km), (self.hr, self.hm)):
            x0, y0, x1, y1 = plan_extents(r["pieces"])
            bx = _bb([e for e in m.elements if e["type"] in ("wall", "wall-removed")])
            self.assertEqual([round(v, 2) for v in (bx[0], bx[1], bx[3], bx[4])], [round(v, 2) for v in (x0, y0, x1, y1)])

    def test_wall_heights_and_thickness_match_plan(self):
        for e in self.km.elements:
            if e["type"] == "wall":
                b = _bb([e])
                self.assertEqual(b[5], 96.0)
                self.assertIn(round(min(b[3] - b[0], b[4] - b[1]), 2), (6.5, 4.5))

    def test_floors_equal_room_rects(self):
        p = self.kr["project"]
        for e in (e for e in self.km.elements if e["type"] == "floor"):
            rm = next(x for x in p.rooms if x.id == e["info"]["room"]); xs = [q[0] for q in rm.poly]; ys = [q[1] for q in rm.poly]
            b = _bb([e]); self.assertEqual((b[0], b[1], b[3], b[4]), (min(xs), min(ys), max(xs), max(ys)))

    def test_openings_line_up_and_are_cut(self):
        # Kitchen S window: plan offset 4'-0", width 3'-0", sill 3'-6", height 3'-6" -> x 48..84, z 42..84
        w = next(e for e in self.km.elements if e["type"] == "window" and e["info"]["room"] == "K")
        b = _bb([w]); self.assertEqual((b[0], b[3], b[2], b[5]), (48.0, 84.0, 42.0, 84.0))
        for pc in self.kr["pieces"]:
            for (o, lo, hi) in pc.openings:
                el = next(e for e in self.km.elements if e["type"] in ("window", "door") and e["info"]["lo"] == round(lo, 2) and e["info"]["room"] == o.room)
                self.assertEqual(el["info"]["hi"], round(hi, 2))
        # no wall triangle inside the window hole
        for e in (e for e in self.km.elements if e["type"] == "wall"):
            for t in e["tris"]:
                xs = [v[0] for v in t]; ys = [v[1] for v in t]; zs = [v[2] for v in t]
                inside = min(xs) > 48.1 - 1 and max(xs) < 83.9 + 1 and min(zs) > 42.1 and max(zs) < 83.9 and max(ys) <= 0.01
                self.assertFalse(inside and min(xs) >= 48 and max(xs) <= 84, t)

    def test_removed_wall_ghost_matches_removal(self):
        rem = next(e for e in self.km.elements if e["type"] == "wall-removed")
        b = _bb([rem]); self.assertEqual((b[1], b[4]), (24.0, 144.0)); self.assertEqual(rem["phase"], "removed"); self.assertEqual(rem["code"], "DEMOWALL")

    def test_drawing_change_updates_3d(self):
        d = copy.deepcopy(KIT); d["rooms"][0]["w"] = "13'-0\""; d["openings"][0]["offset"] = "5'-0\""
        m2 = M3.build(run(d))
        self.assertAlmostEqual(_bb([e for e in m2.elements if e["type"] == "wall"])[3] - _bb([e for e in self.km.elements if e["type"] == "wall"])[3], 12.0)
        w = next(e for e in m2.elements if e["type"] == "window" and e["info"]["room"] == "K"); self.assertEqual(_bb([w])[0], 60.0)

    def test_every_trade_present_and_codes_from_takeoff(self):
        for r, m, need in ((self.kr, self.km, {"Architecture", "Framing", "Electrical", "Plumbing", "HVAC", "Finishes"}),
                           (self.hr, self.hm, set(M3.TRADES))):
            self.assertTrue(need <= {e["trade"] for e in m.elements}, need - {e["trade"] for e in m.elements})
            codes = {t["code"] for t in r["takeoff"] if t["qty"]}
            for e in m.elements:
                if e["code"]: self.assertIn(e["code"], codes, e["name"])

    def test_framing_studs_16_oc(self):
        f = next(e for e in self.hm.elements if e["type"] == "wall-framing")
        self.assertEqual(f["info"]["spacing"], "16in o.c.")
        self.assertTrue(any(e["type"] == "header" for e in self.hm.elements)); self.assertTrue(any(e["type"] == "trusses" for e in self.hm.elements))

    def test_mep_flagged_schematic(self):
        for m in (self.km, self.hm):
            # routing (wire/pipe/duct runs) is schematic; device and fixture locations come from the plan
            mep = [e for e in m.elements if e["trade"] in ("Electrical", "Plumbing", "HVAC") and (e["lines"] or e["type"] in ("duct", "wire-runs", "supply", "dwv"))]
            self.assertTrue(mep); self.assertTrue(all(e["schematic"] and "not engineered" in e["info"]["note"] for e in mep), [e["name"] for e in mep if not e["schematic"]])

    def test_deck_members(self):
        types = {e["type"] for e in self.dm.elements}
        for t in ("ledger", "joists", "posts", "guard", "stairs"): self.assertTrue(any(t in x for x in types), (t, types))

    def test_glb_parses_and_validates(self):
        for name, m in (("k", self.km), ("h", self.hm), ("d", self.dm)):
            path = os.path.join(TMP, name + ".glb"); M3.to_glb(m, path); g = _glb_json(path)
            self.assertEqual(len(g["nodes"]), len([e for e in m.elements if e["tris"] or e["lines"]]))
            self.assertTrue(all("trade" in n["extras"] and "code" in n["extras"] for n in g["nodes"]))
            if shutil.which("node"):
                out = subprocess.run(["node", os.path.join(ROOT, "tools3d", "validate.js"), path], capture_output=True, text=True, timeout=120)
                rep = json.loads(out.stdout); self.assertEqual(rep["errors"], 0, rep.get("messages"))

    def test_viewer_self_contained_with_layers(self):
        path = os.path.join(TMP, "k.glb"); M3.to_glb(self.km, path); html = os.path.join(TMP, "k.html"); M3.write_viewer(self.km, path, html)
        s = open(html).read()
        self.assertNotIn("<script src=", s); self.assertNotIn("https://", s.split("<script>")[0] + "")
        for t in ("OrbitControls", "GLTFLoader", "ghost", "Section cut", "Quote code"): self.assertIn(t, s)

    def test_obj_and_scopes(self):
        base = os.path.join(TMP, "kit"); M3.export_all(self.kr, base)
        self.assertTrue(open(base + "-3d.obj").read().count("\nf ") > 100)
        txt = re.sub(r"\s+", " ", pdf_text(base + "-trade-scopes.pdf"))
        for h in ("SCOPE SHEET: ELECTRICAL", "SCOPE SHEET: FRAMING", "NOT ENGINEERED", "DEMOWALL", "CABBASE"): self.assertIn(h, txt)
        self.assertNotIn("$", txt)
        hb = os.path.join(TMP, "house"); M3.export_all(self.hr, hb)
        self.assertGreaterEqual(len(pdfplumber.open(hb + "-trade-scopes.pdf").pages), 8)
