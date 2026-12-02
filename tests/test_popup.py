"""The popup: per-site switch with the permission step, picker buttons, restricted pages, text."""
from harness import URL


async def run(h):
    await h.reset()
    pg = await h.page(URL + "/wrapper.html", wait=1500)
    tab = await h.tab_id("wrapper")
    pop = await h.ctx.new_page()
    await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tab}")
    await pop.wait_for_timeout(600)

    text = await pop.inner_text("body")
    h.check("popup text is localized (no raw message keys)", "Shower this site" in text and "toggleSite" not in text, text[:80])
    h.check("popup shows the site name", "localhost" in await pop.inner_text("#host"))
    h.check("picker buttons are disabled while the site is OFF",
            await pop.is_disabled("#pickAd") and await pop.is_disabled("#pickNot") and await pop.is_visible("#needOn"))

    # NOTE: in the test build the host permission is already granted, so the click goes straight
    # through. The real browser prompt is the one part automation cannot press (see README).
    await pop.check("#toggle")
    await pop.wait_for_timeout(1500)
    sites = await h.sw.evaluate("() => chrome.storage.local.get('sites').then(s => s.sites)")
    h.check("clicking the switch turns the site ON", sites.get("localhost") is True, sites)
    h.check("picker buttons become enabled", not await pop.is_disabled("#pickAd"))
    reg = await h.sw.evaluate("() => chrome.scripting.getRegisteredContentScripts().then(r => r.map(x => x.id).sort())")
    h.check("scripts are registered for the site", reg == ["adshower-hook", "adshower-main", "adshower-pre"], reg)
    await pg.wait_for_timeout(500)
    h.check("the already-open tab switched ON immediately (no reload needed)",
            await pg.evaluate("document.documentElement.classList.contains('adshower-on')") and not await h.vis(pg, "#hA"))
    h.check("badge shows the ad count", (await h.badge("wrapper")) not in ("", None), await h.badge("wrapper"))

    await pop.uncheck("#toggle")
    await pop.wait_for_timeout(1500)
    sites = await h.sw.evaluate("() => chrome.storage.local.get('sites').then(s => s.sites)")
    reg = await h.sw.evaluate("() => chrome.scripting.getRegisteredContentScripts().then(r => r.length)")
    h.check("clicking again turns it OFF and unregisters the scripts", not sites.get("localhost") and reg == 0, (sites, reg))
    h.check("the open tab is back to normal", await h.vis(pg, "#hA"))

    # gallery switch must keep other settings (merge, not overwrite)
    await h.set_storage({"settings": {"gallery": False, "easylist": True, "future": 7}})
    await pop.check("#gallery")
    await pop.wait_for_timeout(500)
    s = await h.sw.evaluate("() => chrome.storage.local.get('settings').then(s => s.settings)")
    h.check("changing a setting keeps unknown/future settings", s.get("future") == 7 and s.get("gallery") is True, s)

    # a restricted page
    cv = await h.sw.evaluate("() => chrome.tabs.create({url: 'chrome://version'}).then(t => new Promise(r => setTimeout(() => r(t.id), 500)))")
    pop2 = await h.ctx.new_page()
    await pop2.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={cv}")
    await pop2.wait_for_timeout(500)
    note2 = await pop2.inner_text("#note")
    h.check("on chrome:// pages the popup hides its controls and explains (url is hidden there)",
            "can't" in note2 and "chrome://" in note2 and not await pop2.is_visible("#panel"), note2)
    await pop2.close()
    await pop.close()
    await pg.close()
