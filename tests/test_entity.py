"""Entity-domain rules (google.*##...) apply to every top-level domain of that name."""
from harness import PORT_A

LIST = """[Adblock Plus 2.0]
google.*##.ent-ad
google.*##.ent-ex
google.*#@#.ent-ex
"""


async def run(h):
    p = await h.sw.evaluate("(t) => parseEasylist(t)", LIST)
    d = p["domains"]
    h.check("entity rule is stored under 'google.*'", d.get("google.*", {}).get("h", []) and ".ent-ad" in d["google.*"]["h"], list(d))
    h.check("entity exception is stored too", ".ent-ex" in d.get("google.*", {}).get("x", []))
    h.check("entity rules are counted", p["rules"] == 2, p["rules"])
    p2 = await h.sw.evaluate("(t) => parseEasylist(t)", "~google.*##.x\nfoo.*,~bar.*##.y\n")
    h.check("a negated entity (~google.*) is skipped, not mis-stored", "~google.*" not in str(p2) and p2["generic"]["neg"] == [], str(p2)[:200])

    await h.reset(sites=["google.localhost", "google.evil.localhost"])
    await h.sw.evaluate("(t) => installEasylist(t, 'test', 1)", LIST)
    pg = await h.page(f"http://google.localhost:{PORT_A}/entity.html", wait=2500)
    h.check("entity rule applies on google.<tld>", await h.vis(pg, "#ent") is True)
    h.check("entity exception (#@#) applies too", await h.vis(pg, "#ex") is False)
    h.check("page text stays hidden", await h.vis(pg, "#art") is False)
    await pg.close()
    pg = await h.page(f"http://google.evil.localhost:{PORT_A}/entity.html", wait=2000)
    h.check("'google.evil.<tld>' is NOT treated as google.*", await h.vis(pg, "#ent") is False)
    await pg.close()
