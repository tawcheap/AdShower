"""Smoke tests that run the extension EXACTLY as shipped (unmodified manifest, no host access
granted). The other modules use a test build that grants host access up front, which hides
first-use problems (this is how the 'popup cannot see the tab' blocker slipped through).

Run by run_all.py in its own browser (Harness(real=True)).
"""
import json
from pathlib import Path

from harness import URL, ROOT

REAL = True   # tells run_all.py to give this module a real-manifest harness


async def run(h):
    m = json.loads((ROOT / "extension" / "manifest.json").read_text())
    loaded = json.loads((Path(h.ext_dir) / "manifest.json").read_text())
    h.check("smoke: the loaded manifest is byte-for-byte the shipped one (only the popup test hook is added)", loaded == m)
    h.check("smoke: manifest has activeTab", "activeTab" in m.get("permissions", []), m.get("permissions"))
    h.check("smoke: no broad host permissions at install",
            not any(p in ("<all_urls>", "http://*/*", "https://*/*", "*://*/*") for p in m.get("host_permissions", [])),
            m.get("host_permissions"))
    h.check("smoke: service worker alive", await h.sw.evaluate("() => !!chrome.runtime.id"))

    # With no grant, a page we have never been given access to must not be touched.
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/easylist.html", wait=1500)
    touched = await pg.evaluate("() => !!document.querySelector('[data-adshower]') || document.documentElement.classList.contains('adshower-ready')")
    h.check("smoke: ungranted site is untouched even if listed ON", not touched)

    # What the popup can learn about a tab it has no access to: with only activeTab and no click,
    # tab.url is undefined -- the popup must not claim 'can't run on this page'.
    tab = await h.sw.evaluate("async () => Math.max(...(await chrome.tabs.query({})).map(t => t.id))")   # newest tab (URLs are hidden)
    pop = await h.ctx.new_page()
    await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tab}")
    await pop.wait_for_timeout(800)
    url_seen = await pop.evaluate("(id) => new Promise(r => chrome.tabs.get(id, t => r(t.url ?? null)))", tab)
    panel_hidden = await pop.evaluate("() => getComputedStyle(document.getElementById('panel')).display === 'none'")
    note = await pop.evaluate("() => document.getElementById('note').textContent")
    print("   (info) tab.url visible to popup without a toolbar click:", url_seen, "| panel hidden:", panel_hidden, "|", note)
    h.check("smoke: unreadable tab -> popup tells the user to click the icon again (does not claim the page can't run)",
            "click the adshower icon again" in note.lower() and "can't run on this page" not in note.lower(), note)
    await pop.close()
    await pg.close()
