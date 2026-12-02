"""Ad detection: false positives, wrappers, labels, sizes, narrow windows, empty states."""
from harness import URL


async def run(h):
    await h.reset(sites=["localhost"])

    # ----- wrappers must never reveal page content -----
    pg = await h.page(URL + "/wrapper.html")
    h.check("wrapper with h1/nav is NOT shown as an ad (headline hidden)", not await h.vis(pg, "#hA"))
    h.check("wrapper: nav/text inside it hidden", not await h.vis(pg, "#navA") and not await h.vis(pg, "#txtA"))
    h.check("wrapper: the real ad inside it is shown", await h.vis(pg, "#adA"))
    h.check("div-only layout wrapper (class advertisement, huge) NOT shown",
            not await h.vis(pg, "#txtB") and not await h.vis(pg, "#txtB2"))
    h.check("real ad inside generic #app wrapper shown", await h.vis(pg, "#adC"))
    await pg.close()

    pg = await h.page(URL + "/short.html")
    h.check("SHORT wrapper with class 'sponsored' that holds the page's content is NOT shown",
            not await h.vis(pg, "#s1") and not await h.vis(pg, "#art"))
    h.check("short page: the real small ad is still shown", await h.vis(pg, "#realad"))
    await pg.close()

    # ----- "Sponsored" labels reveal the whole card -----
    pg = await h.page(URL + "/label.html")
    h.check("label: card creative + copy shown (not just the label)",
            await h.vis(pg, "#card img") and await h.vis(pg, "#copy"))
    h.check("label: card without <article> (creative + link) shown",
            await h.vis(pg, "#item2 img") and await h.vis(pg, "#lnk2"))
    h.check("label: footer 'Advertising' link NOT revealed",
            not await h.vis(pg, "#advli") and not await h.vis(pg, "#aboutli"))
    h.check("label: plain text hidden", not await h.vis(pg, "#plain"))
    await pg.close()

    pg = await h.page(URL + "/plaindiv.html")
    h.check("label: plain-text creative (no image, no link) is found", await h.vis(pg, "#ptxt"))
    h.check("label: ...and the article text next to it is not", not await h.vis(pg, "#plain") and not await h.vis(pg, "#h"))
    await pg.close()

    # ----- sizes -----
    pg = await h.page(URL + "/cssiframe.html")
    h.check("iframe sized only by CSS (300x250) detected", await h.vis(pg, "#cf") and not await h.vis(pg, "#plain"))
    await pg.close()

    pg = await h.page(URL + "/narrow.html", viewport={"width": 800, "height": 700})
    r = await pg.evaluate("({sw: document.documentElement.scrollWidth, iw: window.innerWidth,"
                          " n1: document.getElementById('n1').getBoundingClientRect().right,"
                          " n2: document.getElementById('n2').getBoundingClientRect().right})")
    h.check("970px ads in an 800px window: no sideways scrolling", r["sw"] <= r["iw"] + 1, r)
    h.check("970px ads in an 800px window: ads are still shown",
            await h.vis(pg, "#n1") and await h.vis(pg, "#n2"))
    await pg.close()

    # ----- empty states -----
    pg = await h.page(URL + "/invisible.html", wait=3800)
    h.check("only invisible placeholders: badge is 0", await h.badge("invisible") == "0")
    h.check('only invisible placeholders: "No ads found" shown',
            "adshower-empty" in await pg.evaluate("document.documentElement.className")
            and await h.vis(pg, "#adshower-msg"))
    await pg.close()
