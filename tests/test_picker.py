"""The click-to-pick tool, especially on cross-origin ad iframes."""
from harness import URL


async def run(h):
    # Control: without the extension, a click on the iframe really reaches the advertiser.
    await h.reset()
    h.requests.clear()
    pg = await h.page(URL + "/xframe.html", wait=1200)
    cx, cy = await pg.evaluate("(() => { const r = document.getElementById('xf').getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2]; })()")
    await pg.mouse.click(cx, cy)
    await pg.wait_for_timeout(500)
    h.check("harness control: a plain click on the iframe reaches the advertiser", "/clicked" in h.requests)
    await pg.close()

    # With the extension: the picker highlights it, saves it, and the advertiser never sees the click.
    await h.reset(sites=["localhost"])
    h.requests.clear()
    pg = await h.page(URL + "/xframe.html", wait=1500)
    tab = await h.tab_id("xframe")
    pop = await h.popup()
    res = await pop.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type: 'startPicker', tabId: id, mode: 'ad'}, r))", tab)
    h.check("popup -> background -> picker starts", res and res.get("ok"), res)
    await pg.bring_to_front()
    await pg.wait_for_timeout(300)
    cx, cy = await pg.evaluate("(() => { const r = document.getElementById('xf').getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2]; })()")
    await pg.mouse.move(cx - 5, cy - 5)
    await pg.mouse.move(cx, cy)
    await pg.wait_for_timeout(300)
    box = await pg.evaluate("""() => { const b = [...document.querySelectorAll('.adshower-ui')].find(e => e.style.outline);
        if (!b) return null; const r = b.getBoundingClientRect(); return {w: Math.round(r.width), h: Math.round(r.height)}; }""")
    h.check("picker highlights a cross-origin iframe on hover", box and abs(box["w"] - 300) < 4 and abs(box["h"] - 200) < 4, box)
    await pg.mouse.click(cx, cy)
    await pg.wait_for_timeout(1200)
    saved = await h.sw.evaluate("() => chrome.storage.local.get('custom')")
    ads = ((saved.get("custom") or {}).get("localhost") or {}).get("ads", [])
    h.check("picker saved a selector for the iframe", any("iframe" in a for a in ads), ads)
    h.check("the click did NOT reach the advertiser (no ad click)", "/clicked" not in h.requests)
    h.check("after picking, the iframe is shown as an ad", await h.vis(pg, "#xf") and not await h.vis(pg, "#h"))
    await pop.close()

    # A pick is trusted: it is shown even if it is something the heuristics would reject.
    await pg.close()
    await h.set_storage({"custom": {"localhost": {"ads": ["#hA"], "notAds": []}}}, 800)
    pg = await h.page(URL + "/wrapper.html")
    h.check("your own pick is shown even if it looks like page content (picks are trusted)", await h.vis(pg, "#hA"))
    await pg.close()

    # Restricted pages fail with a clear message instead of silently.
    tab = await h.sw.evaluate("() => chrome.tabs.create({url: 'chrome://version'}).then(t => new Promise(r => setTimeout(() => r(t.id), 500)))")
    pop = await h.popup()
    res = await pop.evaluate("(id) => new Promise(r => chrome.runtime.sendMessage({type: 'startPicker', tabId: id, mode: 'ad'}, r))", tab)
    h.check("picker on a chrome:// page reports failure", res and res.get("ok") is False, res)
    await pop.close()
