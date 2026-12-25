"""Optional WebGL smoke test for the offline viewer using Playwright Chromium."""

import os
from pathlib import Path
import tempfile, subprocess, sys
from playwright.sync_api import sync_playwright
from test_gallery import SCRIPT, BOARD

with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
    d = Path(td)
    pcb = d / "demo.kicad_pcb"
    pcb.write_text(BOARD)
    subprocess.run([sys.executable, str(SCRIPT), str(pcb), "-o", td], check=True)
    b = pw.chromium.launch(
        executable_path=os.environ.get("CHROMIUM"),
        args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"],
    )
    p = b.new_page(
        viewport={"width": 320, "height": 568},
        is_mobile=True,
        has_touch=True,
        offline=True,
        reduced_motion="reduce",
    )
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.set_content((d / "gallery-offline.html").read_text())
    p.wait_for_selector("#stage canvas", timeout=10000)
    assert p.locator(".tabs").is_hidden()
    assert p.locator("#boardTools").is_visible()
    p.locator("#pads").tap()
    p.select_option("#finder", "TP8")
    report = p.locator("#readout").inner_text()
    assert (
        "TP8 · SENSE" in report and "B.Cu" in report and "X 19.00 Y 10.00" in report
    ), report
    p.locator("#topSide").tap()
    assert p.locator("#topSide").get_attribute("aria-pressed") == "true"
    p.locator("#expand").tap()
    p.set_viewport_size({"width": 568, "height": 320})
    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    b.close()
    print("Offline viewer passed in Chromium")
