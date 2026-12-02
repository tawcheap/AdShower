"""Trust tiers (big widgets, wrapper pages), image fidelity, class churn, stale sites."""
import asyncio

from harness import URL
from test_perf import cpu_and_tasks


async def rect(pg, sel):
    return await pg.evaluate("(s) => { const r = document.querySelector(s).getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; }", sel)


async def run(h):
    # ---- large native widget: bigger than 60% of the window is fine for a trusted match ----
    for vw, vh in ((700, 800), (1100, 800), (1900, 1000)):
        await h.reset(sites=["localhost"])
        pg = await h.page(URL + "/bigwidget.html", wait=1800, viewport={"width": vw, "height": vh})
        h.check(f"big widget shown at {vw}x{vh}", await h.vis(pg, "#bw") is True)
        h.check(f"  and the headline stays hidden at {vw}x{vh}", await h.vis(pg, "#t") is False)
        await pg.close()

    # ---- trusted markup must not reveal a wrapper that holds the page ----
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/wrapperpage.html", wait=1800)
    h.check("class 'taboola-enabled' around the page content: content stays hidden", await h.vis(pg, "#h1a") is False)
    h.check("id 'outbrain-page' around the page content: content stays hidden", await h.vis(pg, "#h2b") is False)
    await pg.close()

    # ---- image fidelity: ads keep the size they have with the extension off ----
    await h.reset()
    pg = await h.page(URL + "/images.html", wait=800)
    base = {k: await rect(pg, "#" + k) for k in ("crop", "thumb")}
    await pg.close()
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/images.html", wait=1800)
    for k in ("crop", "thumb"):
        h.check(f"image '{k}' keeps its size ({base[k]}) with AdShower on", await rect(pg, "#" + k) == base[k], await rect(pg, "#" + k))
    await pg.close()
    pg = await h.page(URL + "/images.html", wait=1800, viewport={"width": 360, "height": 640})
    w, hh = await rect(pg, "#wideimg")
    h.check("a 1200x100 image at 360px is shrunk with its proportions (about 360x30)", w <= 360 and 24 <= hh <= 36, [w, hh])
    sw = await pg.evaluate("() => document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    h.check("  and nothing scrolls sideways", sw)
    await pg.close()

    # ---- class churn must not cost much CPU ----
    await h.reset()
    base_cpu, _, _ = await cpu_and_tasks(h, URL + "/churn.html", wait=6000)
    for label, q, limit in (("toggling between two classes", "", 150), ("a NEW class every time (worst case)", "?novel=1", 550)):
        await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": False})
        cpu, lt, ad = await cpu_and_tasks(h, URL + "/churn.html" + q, wait=6000)
        extra = cpu - base_cpu
        print(f"      [churn: {label}] page alone {base_cpu:.0f} ms, with AdShower {cpu:.0f} ms (+{extra:.0f} ms)")
        h.check(f"churn ({label}): adds < {limit} ms CPU over 6 s", extra < limit, f"+{extra:.0f} ms")
        h.check(f"churn ({label}): the real ad is still shown", ad)

    # ---- revoked permission: forget the site ----
    await h.reset(sites=["localhost", "127.0.0.1"])
    await h.sw.evaluate("() => onPermissionsRemoved({ origins: ['http://localhost/*', 'https://localhost/*'] })")
    await asyncio.sleep(0.5)
    sites = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("revoked permission removes that site from the ON list, others stay", "localhost" not in sites and sites.get("127.0.0.1"), sites)
