"""At phone width nothing may cause sideways scrolling, in normal and gallery mode."""
from harness import URL

JS = "() => ({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})"


async def run(h):
    for gallery in (False, True):
        await h.reset(sites=["localhost"], settings={"gallery": gallery, "easylist": True})
        pg = await h.page(URL + "/wide.html", wait=2500, viewport={"width": 360, "height": 640})
        m = await pg.evaluate(JS)
        mode = "gallery" if gallery else "normal"
        h.check(f"360px {mode}: no sideways scrolling", m["sw"] <= m["cw"], m)
        h.check(f"360px {mode}: the wide ad is still shown", await h.vis(pg, "#wf") is True)
        fw = await pg.evaluate("() => document.getElementById('wf').getBoundingClientRect().width")
        h.check(f"360px {mode}: the iframe was shrunk to fit", fw <= 360, fw)
        await pg.close()
