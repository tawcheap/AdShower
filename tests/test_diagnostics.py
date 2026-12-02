"""'Why is this shown?': every ad can name the rule or heuristic that made it visible."""
import json

from harness import URL, URL_IP


async def explain(h, tid, sel):
    return await h.sw.evaluate("([id, s]) => chrome.tabs.sendMessage(id, { type: 'explain', selector: s })", [tid, sel])


async def run_main(h):
    # ---- one page per reason kind ----
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/native.html", wait=1800)
    tid = await h.tab_id("native.html")
    r = await explain(h, tid, "#tab")
    h.check("why: ad-network markup", r["kind"] == "network" and "taboola" in r["rule"], r)
    r = await explain(h, tid, "#title")
    h.check("why: hidden element is reported as not shown", r["kind"] == "none", r)
    await pg.close()

    await h.reset(sites=["localhost"])
    await h.sw.evaluate("() => chrome.storage.local.set({ custom: { localhost: { ads: ['#p1'], notAds: [] } } })")
    pg = await h.page(URL + "/ancestor.html", wait=1800)
    tid = await h.tab_id("ancestor.html")
    await h.sw.evaluate("() => chrome.storage.local.set({ custom: { localhost: { ads: ['#txt'], notAds: [] } } })")
    await pg.wait_for_timeout(1200)
    r = await explain(h, tid, "#txt")
    h.check("why: your own pick", r["kind"] == "pick" and r["rule"] == "#txt", r)
    await pg.close()

    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/weak.html", wait=1800)
    tid = await h.tab_id("weak.html")
    r = await explain(h, tid, "#w")
    h.check("why: guess from a class name", r["kind"] == "guess" and "sponsored" in r["rule"], r)
    await pg.close()

    await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": True})
    await h.sw.evaluate("(t) => installEasylist(t, 'diag', 1)", "[Adblock Plus 2.0]\n##.ent-ad\nlocalhost##.ent-ex\n")
    pg = await h.page(URL + "/entity.html", wait=1800)
    tid = await h.tab_id("entity.html")
    r = await explain(h, tid, "#ent")
    h.check("why: EasyList generic rule", r["kind"] == "easylist" and r["rule"] == ".ent-ad", r)
    r = await explain(h, tid, "#ex")
    h.check("why: EasyList rule written for this site", r["kind"] == "site" and r["rule"] == ".ent-ex", r)
    await pg.close()

    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/heur.html", wait=1800)
    tid = await h.tab_id("heur.html")
    r = await explain(h, tid, "#fr")
    h.check("why: standard ad size iframe", r["kind"] == "size" and "300" in r["note"], r)
    r = await explain(h, tid, "#card")
    h.check("why: 'Sponsored' label", r["kind"] == "label", r)

    # ---- the on-page panel (picker in 'why' mode) ----
    await pg.bring_to_front()
    res = await h.sw.evaluate("async (id) => { await chrome.tabs.sendMessage(id, { type: 'pick', mode: 'why' }); return true; }", tid)
    await pg.wait_for_timeout(300)
    box = await pg.evaluate("() => { const r = document.getElementById('card').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")
    await pg.mouse.move(*box)
    await pg.mouse.click(*box)
    await pg.wait_for_timeout(500)
    panel = await pg.evaluate("() => document.querySelector('.adshower-why')?.innerText ?? null")
    h.check("why: clicking an ad shows a panel naming the reason", panel and "Sponsored" in panel, panel)
    custom = await h.sw.evaluate("async () => (await chrome.storage.local.get('custom')).custom")
    h.check("why: asking does not save a pick", not custom or not custom.get("localhost") if isinstance(custom, dict) else True, custom)
    await pg.keyboard.press("Escape")
    await pg.evaluate("() => document.querySelector('.adshower-why .adshower-close')?.click()")
    gone = await pg.evaluate("() => !document.querySelector('.adshower-why')")
    h.check("why: panel closes", gone)

    # ---- copyable diagnostics ----
    d = await h.sw.evaluate("(id) => chrome.tabs.sendMessage(id, { type: 'diagnostics' })", tid)
    text = json.dumps(d)
    h.check("diagnostics: has version, host, settings and per-ad reasons",
            d and d["version"] and d["ads"] >= 2 and all("reason" in a for a in d["list"]), text[:300])
    h.check("diagnostics: contains no page text, links or host name",
            "Article text" not in text and "Buy a thing" not in text and "/x" not in text and "localhost" not in text and "host" not in d, text[:300])
    await pg.close()


async def run_popup(h):
    """The popup's 'Copy diagnostics' button (clipboard stubbed: headless has no clipboard)."""
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/heur.html", wait=1800)
    tid = await h.tab_id("heur.html")
    pop = await h.ctx.new_page()
    await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tid}")
    await pop.wait_for_timeout(700)
    await pop.evaluate("() => { window.__copied = null; navigator.clipboard.writeText = (t) => { window.__copied = t; return Promise.resolve(); }; }")
    h.check("popup: Why and Copy buttons are enabled on a site that is ON",
            not await pop.evaluate("() => document.getElementById('pickWhy').disabled || document.getElementById('copyDiag').disabled"))
    await pop.evaluate("() => document.getElementById('copyDiag').click()")
    await pop.wait_for_timeout(700)
    text = await pop.evaluate("() => window.__copied")
    d = json.loads(text) if text else {}
    h.check("popup: copied report has ads, settings, browser, EasyList info and no page text",
            d.get("ads", 0) >= 1 and "settings" in d and "browser" in d and "Article text" not in (text or ""), (text or "")[:200])
    await pop.close()
    await pg.close()
    await h.reset()      # site OFF: the buttons are disabled
    pg = await h.page(URL + "/heur.html", wait=500)
    tid = await h.tab_id("heur.html")
    pop = await h.ctx.new_page()
    await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tid}")
    await pop.wait_for_timeout(700)
    h.check("popup: Why and Copy are disabled when the site is OFF",
            await pop.evaluate("() => document.getElementById('pickWhy').disabled && document.getElementById('copyDiag').disabled"))
    await pop.close()
    await pg.close()


async def run(h):
    await run_main(h)
    await run_popup(h)
