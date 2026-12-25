import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "probe_map.py"
BOARD = """(kicad_pcb (gr_rect (start 10 20) (end 110 100) (layer "Edge.Cuts"))
(footprint "pad" (layer "B.Cu") (at 30 55 90) (property "Reference" "TP8")
(pad "1" smd circle (at 3 2) (size 1 1) (layers "B.Cu" "B.Mask") (net 2 "A&B")))
(footprint "pad" (layer "B.Cu") (at 62 70) (fp_text reference "TP9")
(pad "1" smd circle (at 0 0) (size 1 1) (layers "B.Cu" "B.Mask") (net "GND"))))"""


class Map(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def generate(self, board, *options, ok=True):
        f = self.root / "test.kicad_pcb"
        f.write_text(board)
        run = subprocess.run(
            [sys.executable, str(SCRIPT), str(f), "-o", str(self.root), *options],
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode == 0, ok, run.stderr)
        return run.stderr

    def test_datum(self):
        self.generate(BOARD)
        with (self.root / "probes.csv").open() as f:
            a, b = csv.DictReader(f)
        self.assertEqual(
            (a["Ref"], a["Face"], a["Net"], a["X mm"], a["Y mm"]),
            ("TP8", "B", "A&B", "22.0", "32.0"),
        )
        self.assertEqual(b["Net"], "GND")
        svg = ET.parse(self.root / "probes.svg")
        self.assertTrue(
            any(
                c.get("cx") == "1374.00" and c.get("cy") == "380.00"
                for c in svg.iter("{http://www.w3.org/2000/svg}circle")
            )
        )

    def test_front(self):
        mix = BOARD.replace("B.Cu", "F.Cu", 2).replace("B.Mask", "F.Mask", 1)
        self.assertIn("TP8", self.generate(mix, ok=False))
        self.generate(mix, "--allow-front")

    def test_reject(self):
        for bad in [
            BOARD.replace("B.Mask", "B.Paste"),
            BOARD.replace("TP9", "TP8"),
            BOARD.replace("TP", "J"),
            BOARD[:-1],
            BOARD.replace('(net "GND")', ""),
        ]:
            self.generate(bad, ok=False)
        self.assertIn("pitch", self.generate(BOARD, "--pitch", "35", ok=False))

    def test_profile(self):
        cfg = self.root / "profile.json"
        cfg.write_text(json.dumps({"nets": {"TP8": "A&B", "TP9": "GND"}}))
        self.generate(BOARD, "--config", str(cfg))
        self.assertIn(
            "net changed",
            self.generate(
                BOARD.replace("GND", "GND_ISO"), "--config", str(cfg), ok=False
            ),
        )
