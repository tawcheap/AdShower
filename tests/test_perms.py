"""Registration race, permission clean-up, and the popup closing during the permission prompt."""
import asyncio

from harness import URL, URL_IP

REG_JS = "async () => (await chrome.scripting.getRegisteredContentScripts()).find(s => s.id === 'adshower-main')?.matches ?? []"


async def run(h):
    # ---- bug 1: two overlapping syncs must not lose a site ----
    await h.reset()
    await h.sw.evaluate("""() => {
        if (!self.__origContains) self.__origContains = chrome.permissions.contains.bind(chrome.permissions);
        // every permission check takes 400 ms, and the first one is slower, so a stale run finishes last
        let n = 0;
        chrome.permissions.contains = async (o) => { const d = n++ === 0 ? 900 : 300; await new Promise(r => setTimeout(r, d)); return self.__origContains(o); };
    }""")
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: true } })")
    await asyncio.sleep(0.15)
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: true, '127.0.0.1': true } })")
    await asyncio.sleep(3.5)
    reg = await h.sw.evaluate(REG_JS)
    h.check("race: both sites registered after overlapping updates",
            "*://localhost/*" in reg and "*://127.0.0.1/*" in reg, reg)
    await h.sw.evaluate("() => { chrome.permissions.contains = self.__origContains; }")

    # ---- bug 6: switching a site OFF gives its permission back ----
    await h.reset(sites=["localhost"])
    await h.sw.evaluate("""() => {
        self.__removed = [];
        if (!self.__origRemove) self.__origRemove = chrome.permissions.remove.bind(chrome.permissions);
        chrome.permissions.remove = async (p) => { self.__removed.push(...(p.origins || [])); return true; };
    }""")
    await h.set_storage({"sites": {}}, 1200)
    removed = await h.sw.evaluate("() => self.__removed")
    h.check("off: permission for that site is removed",
            "http://localhost/*" in removed and "https://localhost/*" in removed, removed)
    await h.sw.evaluate("() => { chrome.permissions.remove = self.__origRemove; }")

    # ---- bug 7: the popup may close during the prompt, so the intent must already be saved ----
    await h.reset()
    tab = await h.tab_id("about:blank") if False else None
    pg = await h.page(URL + "/short.html", wait=500)
    tabid = await h.tab_id("short.html")
    pop = await h.ctx.new_page()
    await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tabid}")
    await pop.wait_for_timeout(600)
    await pop.evaluate("""() => {
        chrome.permissions.contains = (o, cb) => cb(false);
        window.__reqCb = null;
        chrome.permissions.request = (o, cb) => { window.__reqCb = cb; };    // the popup 'dies' here
    }""")
    await pop.evaluate("() => document.getElementById('toggle').click()")
    await pop.wait_for_timeout(500)
    saved = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("prompt: site intent is saved BEFORE the prompt is answered", saved.get("localhost") is True, saved)
    # denied -> revert
    await pop.evaluate("() => window.__reqCb(false)")
    await pop.wait_for_timeout(500)
    saved = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("prompt: denial reverts the saved intent", not saved.get("localhost"), saved)
    h.check("prompt: denial unticks the switch", not await pop.evaluate("() => document.getElementById('toggle').checked"))
    await pop.close()

    # a grant arriving later (popup already gone) must start the page that is already open
    await h.reset(sites=["localhost"])
    pg2 = await h.page(URL + "/easylist.html", wait=300)
    await h.sw.evaluate("() => chrome.scripting.unregisterContentScripts().catch(() => {})")
    await h.sw.evaluate("() => onPermissionsAdded()")
    await pg2.wait_for_timeout(1500)
    started = await pg2.evaluate("() => !!window.__adshowerLoaded || document.documentElement.classList.contains('adshower-ready')")
    h.check("prompt: late grant starts AdShower in the already-open tab", started)
    reg = await h.sw.evaluate(REG_JS)
    h.check("prompt: late grant registers the site", "*://localhost/*" in reg, reg)
