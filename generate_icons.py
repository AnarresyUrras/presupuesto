"""Generate installable PNG icons from the approved SVG using Chromium."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for size in (192, 512):
            page = browser.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
            page.set_content('<style>body{margin:0}svg{display:block;width:100vw;height:100vh}</style>' +
                             (ROOT / "icon.svg").read_text(encoding="utf-8"))
            page.screenshot(path=str(ROOT / f"icon-{size}.png"), omit_background=True)
            page.close()
        browser.close()
