"""Trusted matches (a rule that names the element, an ad network's own markup) are not second-guessed
by the 'does this look like page content' heuristics. Guesses by class name still are."""
from harness import URL, URL_IP


async def run_main(h):
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/native.html", wait=2500)
    h.check("native widget (8 cards x 3 links, ad-network class) is shown", await h.vis(pg, "#tab") is True)
    h.check("badge counts it", (await h.badge("native.html")) not in ("", "0", None), await h.badge("native.html"))
    h.check("article text stays hidden", await h.vis(pg, "#title") is False)
    h.check("a link-heavy 'related' block is still not shown", await h.vis(pg, "#nav") is False)
    h.check("a class-name GUESS ('ad') on a long text block is still rejected", await h.vis(pg, "#weak_long") is False)
    await pg.close()

    await h.reset(sites=["127.0.0.1"])
    await h.sw.evaluate("(t) => installEasylist(t, 'test', 1)", "[Adblock Plus 2.0]\n127.0.0.1##.textads\n")
    pg = await h.page(URL_IP + "/textads.html", wait=2500)
    h.check("a long text ad named by a site rule is shown", await h.vis(pg, "#textads") is True)
    h.check("the article headline stays hidden", await h.vis(pg, "#art") is False)
    await pg.close()


async def run_tiny(h):
    """A link-only widget that holds most of a SMALL page's text is still a widget (the 'holds the page' text-ratio
    test only means something on article-length pages)."""
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/tinywidget.html", wait=1800)
    h.check("widget holding >60% of a tiny page's text is shown", await h.vis(pg, "#w") is True)
    h.check("  and the title stays hidden", await h.vis(pg, "#t") is False)
    await pg.close()


async def run(h):
    await run_main(h)
    await run_tiny(h)
