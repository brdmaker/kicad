import json, tempfile, sys, unittest, math
from pathlib import Path
from xml.etree import ElementTree
import ezdxf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from panel import build


class PanelTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.cfg = json.loads((ROOT / "examples/face.json").read_text())
        self.window = self.cfg["windows"][0]

    def test_cut_and_mark(self):
        volume = build(self.cfg, self.out)
        drawing = ezdxf.readfile(self.out / "Panel-cut.dxf")
        self.assertEqual(drawing.units, 4)
        m = drawing.modelspace()
        self.assertEqual(len(m.query("CIRCLE")), 5)
        outer, inner = m.query("LWPOLYLINE")
        self.assertTrue(inner.closed and outer.closed)
        arcs = [e for e in inner.virtual_entities() if e.dxftype() == "ARC"]
        self.assertEqual(len(arcs), 4)
        for a in arcs:
            self.assertAlmostEqual(a.dxf.radius, 1)
        self.assertAlmostEqual(
            volume, 2 * (3600 - (520 - 4 + math.pi) - math.pi * (4 * 1.75**2 + 1))
        )
        mask = ElementTree.parse(self.out / "Panel-mark.svg").getroot()
        self.assertEqual(mask.get("width"), "100mm")
        self.assertEqual(mask.get("height"), "36mm")
        self.assertEqual(
            [e.get("fill") for e in mask.iter() if e.get("fill")], ["#000000"]
        )
        self.assertEqual(len(mask.findall(".//{*}text")), 0)
        self.assertTrue(mask.find(".//{*}path").get("d"))
        self.assertIn("Drill separately", (self.out / "Panel-checks.txt").read_text())

    def test_cutter(self):
        self.window["radius"] = 0.99
        with self.assertRaisesRegex(ValueError, "radius"):
            build(self.cfg, self.out)

    def test_rounded_corner(self):
        self.window["envelope"] = [46.1, 11.1, 38, 12]
        with self.assertRaisesRegex(ValueError, "clips"):
            build(self.cfg, self.out)

    def test_head(self):
        self.cfg["labels"].append(["I", 8.5, 6, 1])
        with self.assertRaisesRegex(ValueError, "M1"):
            build(self.cfg, self.out)

    def test_product(self):
        self.cfg["product"] = ""
        with self.assertRaisesRegex(ValueError, "Missing text"):
            build(self.cfg, self.out)

    def test_thin_web(self):
        self.cfg["holes"].append(dict(id="test", center=[44.6, 19], diameter=2))
        build(self.cfg, self.out)
        self.assertIn(
            "REVIEW thin web 0.400", (self.out / "Panel-checks.txt").read_text()
        )
