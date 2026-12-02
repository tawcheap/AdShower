"""A class change on an ANCESTOR can turn a descendant into an ad (".flag .child" rules)."""
from harness import URL


async def run(h):
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/ancestor.html", wait=800)
    h.check("ancestor: before the class change the media is hidden", await h.vis(pg, "#media") is False)
    await pg.wait_for_timeout(3000)
    h.check("ancestor: after the ancestor gets the class, the descendant is shown", await h.vis(pg, "#media") is True)
    h.check("ancestor: page text stays hidden", await h.vis(pg, "#txt") is False)
    await pg.close()
