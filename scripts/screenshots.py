#!/usr/bin/env python3
"""Regenerate the README screenshots from the demo page: python scripts/screenshots.py"""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from harness import Harness, URL  # noqa: E402

OUT = ROOT / "docs"


async def main():
    OUT.mkdir(exist_ok=True)
    size = {"width": 1100, "height": 720}
    async with Harness() as h:
        await h.reset()
        pg = await h.page(URL + "/demo.html", viewport=size, wait=800)
        await pg.screenshot(path=str(OUT / "1-normal.png"))
        await pg.close()

        await h.reset(sites=["localhost"])
        pg = await h.page(URL + "/demo.html", viewport=size, wait=3000)
        await pg.screenshot(path=str(OUT / "2-adshower-on.png"))
        tab = await h.tab_id("demo.html")
        await pg.close()

        await h.reset(sites=["localhost"], settings={"gallery": True, "easylist": True})
        pg = await h.page(URL + "/demo.html", viewport=size, wait=3000)
        await pg.screenshot(path=str(OUT / "3-gallery-mode.png"))
        tab = await h.tab_id("demo.html")
        pop = await h.ctx.new_page()
        await pop.set_viewport_size({"width": 300, "height": 380})
        await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tab}")
        await pop.wait_for_timeout(800)
        await pop.screenshot(path=str(OUT / "4-popup.png"))
    print("wrote", ", ".join(sorted(p.name for p in OUT.glob("*.png"))))


asyncio.run(main())
