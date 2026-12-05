"""Genome 0.2 -> Designer project. Stories may overlap; one story still may not."""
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
        raw = json.load(open(os.path.join(ROOT, "samples", "house_ranch.json")))
        project = load_project(raw)
        self.assertTrue(all(room.story == "" for room in project.rooms))
        self.assertTrue(all(room.floor_z == 0 for room in project.rooms))
        self.assertEqual(project.shared_gap, 8.0)

    def test_hocking_matches_the_committed_project(self):
        genome = json.load(open(GENOME))
        fresh, _report = genome_to_project(genome, name=HOCKING_NAME, client="Carter")
        committed = json.load(open(SAMPLE))
        self.assertEqual(committed["project"]["name"], HOCKING_NAME)
        self.assertEqual(committed["project"]["client"], "Carter")
        self.assertIn("111 E Hocking", committed["project"]["address"])
        self.assertEqual([room["id"] for room in fresh["rooms"]], [room["id"] for room in committed["rooms"]])
        self.assertEqual([op["label"] for op in fresh["openings"]], [op["label"] for op in committed["openings"]])
        book = json.load(open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json")))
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


class SamplePrices(unittest.TestCase):
    def test_existing_samples_price_the_same(self):
        from design_studio.derive import derive
        house_book = json.load(open(os.path.join(ROOT, "samples", "pricebook.house.EXAMPLE.json")))
        book = json.load(open(os.path.join(ROOT, "samples", "pricebook.example.json")))
        brand = json.load(open(os.path.join(ROOT, "samples", "contractor.sample.json")))
        ranch = derive(json.load(open(os.path.join(ROOT, "samples", "house_ranch.json"))), house_book, brand=brand)
        self.assertEqual(round(ranch["cq"].total), 360009)
        self.assertEqual(ranch["cq"].status, "ready")
        expected = {
            "kitchen_wall_removal.json": 31063,
            "bath.json": 9587,
            "deck.json": 12956,
            "roof.json": 9873,
        }
        for name, total in expected.items():
            result = derive(json.load(open(os.path.join(ROOT, "samples", name))), book, brand=brand)
            self.assertEqual(round(result["cq"].total), total, name)
            self.assertEqual(result["cq"].status, "ready", name)


class HockingApi(unittest.TestCase):
    """The import route is covered in api/tests. This only checks the file is valid JSON."""

    def test_sample_is_a_designer_project(self):
        model = json.load(open(SAMPLE))
        self.assertEqual(model["trade"], "house")
        self.assertEqual([level["id"] for level in model["levels"]], ["BSM", "1F", "2F"])
