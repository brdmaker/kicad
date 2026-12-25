"""Integration test using a small asymmetric board, no project inputs."""

import json, re, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/gallery.py"
BOARD = """(kicad_pcb (version 20241229) (generator "pcbnew")
 (general (thickness 1.2)) (paper "A4")
 (layers (0 "F.Cu" signal) (2 "B.Cu" signal)
 (5 "F.SilkS" user "F.Silkscreen") (7 "B.SilkS" user "B.Silkscreen")
 (1 "F.Mask" user) (3 "B.Mask" user) (25 "Edge.Cuts" user))
 (net 0 "") (net 1 "SENSE")
 (footprint "TestPoint" (layer "B.Cu") (at 33 32 90)
 (property "Reference" "TP8" (at 0 0) (layer "B.SilkS"))
 (property "Value" "CONTACT" (at 0 1) (layer "B.SilkS"))
 (pad "1" smd circle (at 2 1 90) (size 1 1) (layers "B.Cu" "B.Mask") (net 1 "SENSE")))
 (gr_rect (start 15 20) (end 71 52) (stroke (width 0.1) (type default)) (fill no) (layer "Edge.Cuts")))
"""


class Gallery(unittest.TestCase):
    def test_board(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            pcb = d / "demo.kicad_pcb"
            pcb.write_text(BOARD)
            command = [sys.executable, str(SCRIPT), str(pcb), "-o", str(d / "site")]
            subprocess.run(command, check=True)
            online = (d / "site/index.html").read_text()
            offline = (d / "site/gallery-offline.html").read_text()
            self.assertIn('href="gallery-offline.html"', online)
            self.assertNotIn('href="gallery-offline.html"', offline)
            self.assertNotIn("<script src=", offline)
            data = json.loads(
                re.search(r'id="design-data">(.*?)</script>', offline).group(1)
            )
            self.assertEqual(data["size"], [56, 32, 1.2])
            self.assertEqual(data["parts"], [])
            self.assertEqual(data["probes"], {"TP8": ["SENSE", 19, 22, False]})
            self.assertTrue(data["mesh"][1])
            self.assertTrue(all(data[k].startswith("data:image/webp;") for k in "FB"))
            config = d / "gallery.json"
            config.write_text(
                json.dumps(
                    {"title": "A & B", "files": [{"file": pcb.name, "title": "PCB"}]}
                )
            )
            subprocess.run(command + ["--config", str(config)], check=True)
            self.assertEqual((d / "site" / pcb.name).read_text(), BOARD)
            self.assertIn("A &amp; B", (d / "site/index.html").read_text())


if __name__ == "__main__":
    unittest.main()
