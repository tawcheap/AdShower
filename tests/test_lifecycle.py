"""Per-site scripts, footprint, startup, toggling races, alarms."""
import asyncio

from harness import URL, URL_IP


async def run(h):
    # ----- OFF sites have no footprint -----
    await h.reset()
    pg = await h.page(URL + "/off.html", wait=1500)
    cls = await pg.evaluate("document.documentElement.className")
    style = await pg.evaluate("!!document.getElementById('adshower-style')")
    reg = await h.sw.evaluate("() => chrome.scripting.getRegisteredContentScripts().then(r => r.length)")
    h.check("OFF site: no classes, no <style>, ad untouched, no scripts registered",
            cls == "" and not style and await h.vis(pg, "#ad") and reg == 0, f"class={cls!r} style={style} reg={reg}")
    await pg.close()

    # ----- no flash of the normal page -----
    first_frame = ("(()=>{const f=()=>{if(!document.body)return requestAnimationFrame(f);"
                   "window.__v=getComputedStyle(document.body).visibility;};requestAnimationFrame(f);})()")
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/wrapper.html", init=first_frame, wait=1500)
    v = await pg.evaluate("window.__v")
    h.check("ON site: body is hidden at the very first frame", v == "hidden", v)
    await pg.close()

    # ----- switching one site must not disturb the others -----
    count_class_changes = ("(()=>{window.__cm=0;new MutationObserver(r=>{window.__cm+=r.length})"
                           ".observe(document.documentElement,{attributes:true,attributeFilter:['class']})})()")
    await h.reset(sites=["localhost", "127.0.0.1"])
    a = await h.page(URL + "/wrapper.html")
    b = await h.page(URL_IP + "/wrapper.html", init=count_class_changes, wait=3200)
    base = await b.evaluate("window.__cm")
    await h.set_storage({"sites": {"127.0.0.1": True}}, 1200)            # localhost OFF, the other stays ON
    m1 = await b.evaluate("window.__cm")
    h.check("switching ONE site off does not rebuild the other ON tab", m1 == base, (base, m1))
    h.check("the site that was switched off is clean again (only the inert adshower-ready marker may remain)",
            await a.evaluate("document.documentElement.className") in ("", "adshower-ready")
            and await a.evaluate("document.querySelectorAll('[data-adshower]').length") == 0
            and await h.vis(a, "#hA"))
    await h.set_storage({"sites": {"127.0.0.1": True, "localhost": True},
                         "custom": {"localhost": {"ads": ["#adC"], "notAds": []}}}, 1500)
    m2 = await b.evaluate("window.__cm")
    h.check("saving a pick on one site does not rebuild other sites", m2 == m1, (m1, m2))

    # ----- rapid toggling can never leave a page stuck ON -----
    await h.sw.evaluate("""async () => {
        for (let i = 0; i < 14; i++) await chrome.storage.local.set({sites: {localhost: i % 2 == 0}});
        await chrome.storage.local.set({sites: {}});
    }""")
    await asyncio.sleep(2.2)
    st = await a.evaluate("""() => ({c: document.documentElement.className,
        t: document.querySelectorAll('[data-adshower]').length, s: !!document.getElementById('adshower-style'),
        v: document.getElementById('adC').checkVisibility({visibilityProperty: true}),
        h: document.getElementById('hA').checkVisibility({visibilityProperty: true})})""")
    h.check("rapid toggles ending OFF leave the page fully normal (no stuck-ON)",
            st["c"] in ("", "adshower-ready") and st["t"] == 0 and not st["s"] and st["v"] and st["h"], st)
    await h.sw.evaluate("""async () => {
        for (let i = 0; i < 13; i++) await chrome.storage.local.set({sites: {localhost: i % 2 == 1}});
        await chrome.storage.local.set({sites: {localhost: true}});
    }""")
    await asyncio.sleep(2.5)
    st = await a.evaluate("""() => ({on: document.documentElement.classList.contains('adshower-on'),
        ad: document.getElementById('adA').checkVisibility({visibilityProperty: true}),
        h: document.getElementById('hA').checkVisibility({visibilityProperty: true})})""")
    h.check("rapid toggles ending ON end up properly ON", st["on"] and st["ad"] and not st["h"], st)
    await a.close()
    await b.close()

    # ----- the list-update alarm -----
    await h.sw.evaluate("() => chrome.alarms.clearAll()")
    await h.sw.evaluate("() => ensureAlarm()")
    a1 = await h.sw.evaluate("() => chrome.alarms.get('easylist').then(a => a.scheduledTime)")
    await asyncio.sleep(1.5)
    await h.sw.evaluate("() => ensureAlarm()")                          # what every browser start does
    a2 = await h.sw.evaluate("() => chrome.alarms.get('easylist').then(a => a.scheduledTime)")
    h.check("simulated browser restarts do not push the update alarm back", a1 == a2, (a1, a2))
    r = await h.sw.evaluate("() => updateEasylist()")
    retry = await h.sw.evaluate("() => chrome.alarms.get('easylist-retry').then(a => !!a)")
    h.check("a failed download schedules a 30-minute retry (a successful one needs none)",
            (not r["ok"] and retry) or (r["ok"] and not retry), f"ok={r['ok']} retryAlarm={retry}")
