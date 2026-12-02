"""Gallery mode layout."""
from harness import URL


async def run(h):
    await h.reset(sites=["localhost"], settings={"gallery": True, "easylist": True})
    pg = await h.page(URL + "/layout.html", viewport={"width": 800, "height": 700})
    r = await pg.evaluate("""() => ["a970","a300","a3","a4"].map(id => {
        const b = document.getElementById(id).getBoundingClientRect();
        return {id, l: b.left, t: b.top, r: b.right, b: b.bottom, w: b.width};
    })""")
    overlaps = [(a["id"], b["id"]) for i, a in enumerate(r) for b in r[i + 1:]
                if a["l"] < b["r"] - .5 and b["l"] < a["r"] - .5 and a["t"] < b["b"] - .5 and b["t"] < a["b"] - .5]
    h.check("no ad overlaps another (970px ad in an 800px window)", not overlaps,
            overlaps or [(a["id"], round(a["l"]), round(a["w"])) for a in r])
    h.check("nothing sticks out past the window", all(a["r"] <= 801 for a in r), [round(a["r"]) for a in r])
    h.check("first ad starts at the top-left (no empty first row or cell)",
            r[0]["l"] < 40 and r[0]["t"] < 40, (round(r[0]["l"]), round(r[0]["t"])))
    h.check("no page scrollbar when everything fits",
            await pg.evaluate("document.documentElement.scrollHeight <= window.innerHeight + 1"))
    h.check("all four ads visible", all([await h.vis(pg, "#" + i) for i in ("a970", "a300", "a3", "a4")]))
    await pg.screenshot(path=str(h.tmp / "gallery.png"))
    await pg.close()
