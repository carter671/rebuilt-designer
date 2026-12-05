"""Genome 0.2 -> Designer project. Stories may overlap; one story still may not."""
import copy
import json
import math
import os
import unittest

from design_studio.derive import derive
from design_studio.genome_import import HOCKING_NAME, genome_to_project
from design_studio.geometry import build_walls
from design_studio.model import ModelError, load_project

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GENOME = os.path.join(ROOT, "samples", "genome", "111-e-hocking.asbuilt-2026-12-04.genome.json")
SAMPLE = os.path.join(ROOT, "samples", "111-e-hocking-asbuilt.json")


def _q(value):
    return {"value": value}


def tiny_genome():
    """Two stories on the same footprint, plus a door on the south wall."""
    return {
        "schema_version": "0.2.0",
        "project": {"name": "Tiny stacked", "units": "m"},
        "property": {"address": "1 Test St, Columbus, OH 43215"},
        "buildings": [{
            "id": "B",
            "storeys": [
                {"id": "1F", "name": "First floor", "elevation": _q(0)},
                {"id": "2F", "name": "Second floor", "elevation": _q(2.7)},
            ],
        }],
        "elements": {
            "SP-A": {
                "type": "space", "id": "SP-A", "name": "Living", "storey": "1F",
                "boundary": [[0, 0], [4, 0], [4, 3], [0, 3]],
                "height": _q(2.6), "usage": "Living",
            },
            "SP-B": {
                "type": "space", "id": "SP-B", "name": "Bedroom", "storey": "2F",
                "boundary": [[0, 0], [4, 0], [4, 3], [0, 3]],
                "height": _q(2.4), "usage": "Bedroom",
            },
            "W-S": {
                "type": "wall", "id": "W-S", "name": "South", "storey": "1F",
                "start": [0, -0.1], "end": [4, -0.1], "thickness": _q(0.2),
                "exterior": True, "height": _q(2.6),
            },
            "D1": {
                "type": "opening", "id": "D1", "name": "Front door", "host": "W-S",
                "kind": "door", "offset": _q(1.0), "width": _q(0.9),
                "height": _q(2.0), "sill": _q(0),
            },
        },
    }


class GenomeImport(unittest.TestCase):
    def test_stacked_stories_load_and_keep_their_floors(self):
        model, report = genome_to_project(tiny_genome(), name="Tiny stacked", client="Tester")
        project = load_project(model)
        pieces = build_walls(project)
        self.assertEqual({room.story for room in project.rooms}, {"1F", "2F"})
        by = {room.id: room for room in project.rooms}
        self.assertAlmostEqual(by["SP-A"].floor_z, 0, places=3)
        self.assertAlmostEqual(by["SP-B"].floor_z, 2.7 * 1000 / 25.4, places=2)
        self.assertEqual(by["SP-B"].use, "bedroom")
        for piece in pieces:
            stories = {by[ref[0]].story for ref in piece.refs}
            self.assertEqual(len(stories), 1)
        doors = [op for op in project.openings if op.label == "D1"]
        self.assertEqual(len(doors), 1)
        self.assertEqual(doors[0].room, "SP-A")
        self.assertEqual(doors[0].kind, "door")
        self.assertGreater(report["openings_placed"], 0)

    def test_same_story_overlap_is_still_refused(self):
        model, _report = genome_to_project(tiny_genome())
        # Drop the second story and duplicate the first room on top of itself.
        first = next(room for room in model["rooms"] if room["story"] == "1F")
        other = json.loads(json.dumps(first))
        other["id"] = "SP-OVER"
        other["name"] = "Overlap"
        model["rooms"] = [first, other]
        model["openings"] = []
        with self.assertRaises(ModelError):
            load_project(model)

    def test_ranch_is_still_one_story(self):
        raw = json.load(open(os.path.join(ROOT, "samples", "house_ranch.json"), encoding="utf-8"))
        project = load_project(raw)
        self.assertTrue(all(room.story == "" for room in project.rooms))
        self.assertTrue(all(room.floor_z == 0 for room in project.rooms))
        self.assertEqual(project.shared_gap, 8.0)

    def test_hocking_matches_the_committed_project(self):
        genome = json.load(open(GENOME, encoding="utf-8"))
        fresh, _report = genome_to_project(genome, name=HOCKING_NAME, client="Carter")
        committed = json.load(open(SAMPLE, encoding="utf-8"))
        self.assertEqual(committed["project"]["name"], HOCKING_NAME)
        self.assertEqual(committed["project"]["client"], "Carter")
        self.assertIn("111 E Hocking", committed["project"]["address"])
        self.assertEqual([room["id"] for room in fresh["rooms"]], [room["id"] for room in committed["rooms"]])
        self.assertEqual([op["label"] for op in fresh["openings"]], [op["label"] for op in committed["openings"]])
        book = json.load(open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json"), encoding="utf-8"))
        result = derive(committed, book)
        project = result["project"]
        stories = {room.story for room in project.rooms}
        self.assertEqual(stories, {"BSM", "1F", "2F"})
        names = {room.name for room in project.rooms}
        self.assertIn("Green parlor", names)
        self.assertIn("Master bedroom", names)
        self.assertIn("Bedroom (curtains)", names)
        self.assertIn("Bedroom (shades, 3 windows)", names)
        by = {room.id: room for room in project.rooms}
        self.assertAlmostEqual(by["SP-PARLOR"].floor_z, 0, places=2)
        self.assertAlmostEqual(by["SP-MASTER"].floor_z, 105.875, places=2)
        self.assertAlmostEqual(by["SP-BED1"].floor_z, 128.5625, delta=0.01)
        self.assertAlmostEqual(by["SP-BSM-2ND"].floor_z, -94.5, places=2)
        counts = {}
        for opening in project.openings:
            counts[by[opening.room].story] = counts.get(by[opening.room].story, 0) + 1
        self.assertGreater(counts.get("1F", 0), 10)
        self.assertGreater(counts.get("2F", 0), 5)
        self.assertEqual(len(project.openings), 63)
        master_edges = []
        for room in project.rooms:
            n = len(room.poly)
            for i in range(n):
                a, b = room.poly[i], room.poly[(i + 1) % n]
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                self.assertGreaterEqual(length, 1.99, room.id)
                if room.id == "SP-MASTER" and length < 6:
                    master_edges.append(length)
        self.assertTrue(any(abs(edge - 3.59) < 0.05 for edge in master_edges), master_edges)
        for piece in result["pieces"]:
            piece_stories = {by[ref[0]].story for ref in piece.refs}
            self.assertEqual(len(piece_stories), 1)
        self.assertTrue(any(abs(piece.t - 5) < 0.3 for piece in result["pieces"] if not piece.exterior))
        self.assertTrue(any(piece.t > 9 for piece in result["pieces"] if not piece.exterior))
        self.assertEqual(committed["import_notes"]["openings_skipped"], [])
        self.assertTrue(any(op["label"] == "O-MF-TR" for op in committed["openings"]))
        self.assertEqual(sum(1 for item in committed["components"] if item["kind"] == "stair"), 43)
        self.assertEqual({roof["id"] for roof in committed["roofs"]},
                         {"R-A1P", "R-A1S", "R-A1S2", "R-BPORT", "R-FPORT", "R-GAR", "R-MAIN", "R-MID", "R-PORCH"})
        self.assertEqual({slab["id"] for slab in committed["slabs"]}, {"S-BSM-A1", "S-BSM-ST", "S-FPORT", "S-PATIO"})
        self.assertEqual(committed["house"]["garage"], "SP-GAR")
        self.assertTrue(result["cq"].status.startswith("draft"))
        client_text = " ".join(line.desc.lower() for line in result["cq"].lines)
        for word in ("margin", "markup", "pm fee"):
            self.assertNotIn(word, client_text)


class HockingDisplay(unittest.TestCase):
    """Orientation, piece placement, layers and labels for the as-built plan, and UTF-8 exports."""

    @classmethod
    def setUpClass(cls):
        with open(SAMPLE, encoding="utf-8") as handle:
            cls.committed = json.load(handle)
        with open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json"), encoding="utf-8") as handle:
            cls.book = json.load(handle)

    def _geometry(self, model):
        import sys
        sys.path.insert(0, ROOT)
        from api.app.engine_bridge import geometry_view
        result = derive(copy.deepcopy(model), self.book)
        return result, geometry_view(result)

    def test_plan_is_street_up_with_porch_at_top(self):
        from design_studio.asbuilt import plan_y_down
        self.assertTrue(self.committed["plan"]["y_down"])
        self.assertTrue(plan_y_down(self.committed))
        _result, geo = self._geometry(self.committed)
        self.assertTrue(geo["y_down"])
        rooms = {room["id"]: room for room in geo["rooms"]}
        # y_down: smaller model y is nearer the top of the screen. The porch (Hocking St) is above
        # the great room, the parlor above the dining room, and the garage is the left end.
        self.assertLess(rooms["SP-PORCH"]["miny"], rooms["SP-GREAT"]["miny"])
        self.assertLess(rooms["SP-PARLOR"]["miny"], rooms["SP-DINING"]["miny"])
        self.assertLess(rooms["SP-BED1"]["miny"], rooms["SP-BED2"]["miny"])
        self.assertLess(rooms["SP-BRICK"]["miny"], rooms["SP-OFFICE"]["miny"])
        self.assertAlmostEqual(min(room["minx"] for room in geo["rooms"]), rooms["SP-GAR"]["minx"], places=3)
        # Basement rooms are under the main block (x about 21.3-25.9 m).
        for rid in ("SP-BSM-2ND", "SP-BSM-CRAWL"):
            self.assertGreater(rooms[rid]["minx"] / 39.37, 21.0)
            self.assertLess(rooms[rid]["maxx"] / 39.37, 26.2)

    def test_other_samples_keep_y_up(self):
        from design_studio.asbuilt import plan_y_down
        for name in ("house_ranch.json", "kitchen_wall_removal.json", "bath.json", "deck.json", "roof.json"):
            with open(os.path.join(ROOT, "samples", name), encoding="utf-8") as handle:
                self.assertFalse(plan_y_down(json.load(handle)), name)

    def test_pieces_are_stored_by_corner(self):
        with open(GENOME, encoding="utf-8") as handle:
            genome = json.load(handle)
        beam = genome["elements"]["G-BEAM1"]
        cx, cy = (v * 1000 / 25.4 for v in beam["placement"]["at"])
        item = next(c for c in self.committed["components"] if c["id"] == "G-BEAM1")
        self.assertAlmostEqual(item["x"] + item["w"] / 2, cx, delta=0.01)
        self.assertAlmostEqual(item["y"] + item["d"] / 2, cy, delta=0.01)
        # The beam sits inside the great room instead of sticking out past its wall.
        great = next(r for r in self.committed["rooms"] if r["id"] == "SP-GREAT")
        ys = [float(p[1].replace("in", "")) for p in great["poly"]] if "poly" in great else None
        if ys:
            self.assertGreaterEqual(item["y"], min(ys) - 1)
            self.assertLessEqual(item["y"] + item["d"], max(ys) + 1)

    def test_version_one_projects_are_upgraded_on_read(self):
        old = copy.deepcopy(self.committed)
        old.pop("import_version")
        old.pop("plan")
        for item in old["components"]:
            item.pop("layer", None)
            item.pop("plan_story", None)
            item["x"] = round(item["x"] + item["w"] / 2, 3)
            item["y"] = round(item["y"] + item["d"] / 2, 3)
        land = next(room for room in old["rooms"] if room["id"] == "SP-LAND")
        land["use"] = "bedroom"  # what version 1 wrote for "(…, bedroom doors)"
        _r_new, geo_new = self._geometry(self.committed)
        r_old, geo_old = self._geometry(old)
        self.assertTrue(geo_old["y_down"])
        new_by = {c["id"]: c for c in geo_new["components"]}
        for item in geo_old["components"]:
            self.assertAlmostEqual(item["x"], new_by[item["id"]]["x"], delta=0.01)
            self.assertAlmostEqual(item["y"], new_by[item["id"]]["y"], delta=0.01)
            self.assertEqual(item["layer"], new_by[item["id"]]["layer"])
        self.assertEqual(next(r for r in r_old["project"].rooms if r.id == "SP-LAND").use, "")

    def test_layers_keep_clutter_off_the_plan(self):
        _result, geo = self._geometry(self.committed)
        on = {layer["id"] for layer in geo["layers"] if layer["on"]}
        self.assertEqual(on, {"stairs", "fixtures"})
        by = {c["id"]: c for c in geo["components"]}
        self.assertEqual(by["G-BEAM1"]["layer"], "overhead")
        self.assertEqual(by["CH-MID"]["layer"], "overhead")
        self.assertEqual(by["F-COL1"]["layer"], "exterior")
        self.assertEqual(by["PR-POST1"]["layer"], "posts")
        self.assertEqual(by["B-ST01"]["layer"], "stairs")
        self.assertEqual(by["B-ST01"]["story"], "BSM")
        self.assertEqual(by["M-UP1"]["story"], "2F")  # upper flight lands on the second floor
        self.assertTrue(all(s["layer"] == "slabs" for s in geo["slabs"]))
        self.assertTrue(all(r["layer"] == "roofs" for r in geo["roofs"]))
        runs = {run["id"]: run for run in geo["stair_runs"]}
        self.assertEqual(runs["B-ST"]["treads"], 13)
        self.assertEqual(runs["G-ST"]["treads"], 13)

    def test_short_labels_and_second_floor_levels(self):
        _result, geo = self._geometry(self.committed)
        labels = {room["id"]: room["label"] for room in geo["rooms"]}
        self.assertEqual(labels["SP-MASTER"], "MASTER")
        self.assertEqual(labels["SP-DRESS"], "DRESS")
        self.assertEqual(labels["SP-LAND"], "LAND")
        second = next(s for s in geo["stories"] if s["id"] == "2F")
        self.assertEqual([lv["id"] for lv in second["sublevels"]], ["2FA", "2F"])
        self.assertAlmostEqual(second["sublevels"][0]["floor_z"], 105.9, delta=0.1)
        self.assertAlmostEqual(second["sublevels"][1]["floor_z"], 128.6, delta=0.1)

    def test_landing_is_not_a_bedroom(self):
        from design_studio.asbuilt import room_use
        self.assertEqual(room_use("Upstairs landing (top of the stair, bedroom doors)"), "")
        self.assertEqual(room_use("Closet — curtain bedroom"), "")
        self.assertEqual(room_use("Bedroom (curtains)"), "bedroom")
        self.assertEqual(room_use("Master bedroom"), "bedroom")
        land = next(room for room in self.committed["rooms"] if room["id"] == "SP-LAND")
        self.assertEqual(land["use"], "")

    def test_exports_are_utf8_whatever_the_locale(self):
        """Names like 'master ↔ office' must not crash the 3D export on a cp1252 Windows locale."""
        import builtins
        import tempfile
        from design_studio.model3d import export_all
        real_open = builtins.open

        def cp1252_open(file, mode="r", *args, **kwargs):
            if "b" not in mode and "encoding" not in kwargs and len(args) < 2:
                kwargs["encoding"] = "cp1252"
            return real_open(file, mode, *args, **kwargs)

        result = derive(copy.deepcopy(self.committed), self.book)
        self.assertTrue(any("↔" in room.name for room in result["project"].rooms))
        out = tempfile.mkdtemp(prefix="hocking-3d-")
        builtins.open = cp1252_open
        try:
            export_all(result, os.path.join(out, "hocking"))
        finally:
            builtins.open = real_open
        with real_open(os.path.join(out, "hocking-3d-elements.csv"), encoding="utf-8") as handle:
            self.assertIn("↔", handle.read())
        with real_open(os.path.join(out, "hocking-3d.glb"), "rb") as handle:
            self.assertEqual(handle.read(4), b"glTF")

    def test_glb_mirrors_to_match_the_plan(self):
        from design_studio.model3d import _to_gl
        self.assertEqual(_to_gl((0, 10, 0))[2], -10 * 0.0254)
        self.assertEqual(_to_gl((0, 10, 0), True)[2], 10 * 0.0254)


class SamplePrices(unittest.TestCase):
    def test_existing_samples_price_the_same(self):
        from design_studio.derive import derive
        house_book = json.load(open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json"), encoding="utf-8"))
        book = json.load(open(os.path.join(ROOT, "samples", "pricebook.example.json"), encoding="utf-8"))
        brand = json.load(open(os.path.join(ROOT, "samples", "contractor.sample.json"), encoding="utf-8"))
        ranch = derive(json.load(open(os.path.join(ROOT, "samples", "house_ranch.json"), encoding="utf-8")), house_book, brand=brand)
        self.assertEqual(round(ranch["cq"].total), 360009)
        self.assertEqual(ranch["cq"].status, "ready")
        expected = {
            "kitchen_wall_removal.json": 31063,
            "bath.json": 9587,
            "deck.json": 12956,
            "roof.json": 9873,
        }
        for name, total in expected.items():
            result = derive(json.load(open(os.path.join(ROOT, "samples", name), encoding="utf-8")), book, brand=brand)
            self.assertEqual(round(result["cq"].total), total, name)
            self.assertEqual(result["cq"].status, "ready", name)


class HockingApi(unittest.TestCase):
    """The import route is covered in api/tests. This only checks the file is valid JSON."""

    def test_sample_is_a_designer_project(self):
        model = json.load(open(SAMPLE, encoding="utf-8"))
        self.assertEqual(model["trade"], "house")
        self.assertEqual([level["id"] for level in model["levels"]], ["BSM", "1F", "2F"])
