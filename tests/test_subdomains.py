"""'This site and its subdomains': sites[host] is true (exact host) or 'sub' (host + subdomains)."""
import asyncio

from harness import URL_IP, PORT_A

REG_JS = "async () => (await chrome.scripting.getRegisteredContentScripts()).find(s => s.id === 'adshower-main')?.matches ?? []"


async def shown(h, host):
    pg = await h.page(f"http://{host}:{PORT_A}/weak.html", wait=1500)
    v = await h.vis(pg, "#t")      # the headline is hidden only while AdShower is working on the page
    await pg.close()
    return v is False


async def popup_for(h, host):
    pg = await h.page(f"http://{host}:{PORT_A}/weak.html", wait=500)
    tid = await h.tab_id("weak.html")
    pop = await h.ctx.new_page()
    await pop.goto(f"chrome-extension://{h.ext_id}/popup.html?tab={tid}")
    await pop.wait_for_timeout(700)
    return pg, pop


async def run(h):
    await run_main(h)
    await run_overlap(h)
    await run_parse(h)


async def run_main(h):
    # ---- matching ----
    await h.reset()
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: 'sub' } })")
    await asyncio.sleep(0.5)
    h.check("'sub': the host itself is on", await shown(h, "localhost") is True)
    h.check("'sub': a subdomain is on", await shown(h, "sub.localhost") is True)
    h.check("'sub': another subdomain is on", await shown(h, "other.localhost") is True)
    h.check("'sub': an unrelated host is NOT on", await shown(h, "127.0.0.1") is False)
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: true } })")
    await asyncio.sleep(0.5)
    h.check("exact: the host is on", await shown(h, "localhost") is True)
    h.check("exact: a subdomain is NOT on", await shown(h, "sub.localhost") is False)

    # ---- registration ----
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: 'sub' } })")
    await asyncio.sleep(1.2)
    reg = await h.sw.evaluate(REG_JS)
    h.check("registration for 'sub' includes the wildcard", "*://localhost/*" in reg and "*://*.localhost/*" in reg, reg)
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: true } })")
    await asyncio.sleep(1.2)
    reg = await h.sw.evaluate(REG_JS)
    h.check("registration for exact has no wildcard", reg == ["*://localhost/*"], reg)

    # ---- permissions given back ----
    await h.sw.evaluate("""() => { self.__removed = [];
        if (!self.__origRemove) self.__origRemove = chrome.permissions.remove.bind(chrome.permissions);
        chrome.permissions.remove = async (p) => { self.__removed.push(...(p.origins || [])); return true; }; }""")
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: 'sub' } })")
    await asyncio.sleep(0.8)
    await h.sw.evaluate("() => { self.__removed = []; return chrome.storage.local.set({ sites: { localhost: true } }); }")
    await asyncio.sleep(0.8)
    rem = await h.sw.evaluate("() => self.__removed")
    h.check("'sub' -> exact gives back only the wildcard access",
            "http://*.localhost/*" in rem and "https://*.localhost/*" in rem and "http://localhost/*" not in rem, rem)
    await h.sw.evaluate("() => { self.__removed = []; return chrome.storage.local.set({ sites: { localhost: 'sub' } }); }")
    await asyncio.sleep(0.8)
    await h.sw.evaluate("() => { self.__removed = []; return chrome.storage.local.set({ sites: {} }); }")
    await asyncio.sleep(0.8)
    rem = await h.sw.evaluate("() => self.__removed")
    h.check("switching off a 'sub' site gives back everything (apex and wildcard)",
            all(o in rem for o in ("http://localhost/*", "https://localhost/*", "http://*.localhost/*", "https://*.localhost/*")), rem)
    await h.sw.evaluate("() => { chrome.permissions.remove = self.__origRemove; }")

    # ---- access taken away elsewhere ----
    await h.reset()
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: 'sub' } })")
    await h.sw.evaluate("() => onPermissionsRemoved({ origins: ['http://*.localhost/*', 'https://*.localhost/*'] })")
    await asyncio.sleep(0.5)
    sites = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("losing only the wildcard access downgrades 'sub' to exact", sites == {"localhost": True}, sites)
    await h.sw.evaluate("() => onPermissionsRemoved({ origins: ['http://localhost/*', 'https://localhost/*'] })")
    await asyncio.sleep(0.5)
    sites = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("losing the host's own access forgets the site", sites == {}, sites)

    # ---- popup ----
    await h.reset()
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: 'sub' } })")
    pg, pop = await popup_for(h, "sub.localhost")
    h.check("popup on a covered subdomain: switch is on", await pop.evaluate("() => document.getElementById('toggle').checked"))
    note = await pop.inner_text("#coverNote")
    h.check("popup on a covered subdomain: says which entry covers it", "localhost" in note, note)
    h.check("popup on a covered subdomain: the subdomain box is not offered", not await pop.is_visible("#subRow"))
    await pop.close()
    await pg.close()

    await h.reset(sites=["localhost"])
    pg, pop = await popup_for(h, "localhost")
    h.check("popup on an exact site: subdomain box is offered and unchecked",
            await pop.is_visible("#subRow") and not await pop.evaluate("() => document.getElementById('sub').checked"))
    await pop.evaluate("""() => { window.__asked = []; window.__cb = null;
        chrome.permissions.contains = (o, cb) => cb(false);
        chrome.permissions.request = (o, cb) => { window.__asked.push(o.origins); window.__cb = cb; }; }""")
    await pop.evaluate("() => document.getElementById('sub').click()")
    await pop.wait_for_timeout(500)
    asked = await pop.evaluate("() => window.__asked")
    saved = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("ticking 'subdomains' asks for the wildcard access", asked and "http://*.localhost/*" in asked[0] and "https://*.localhost/*" in asked[0], asked)
    h.check("  and the choice is saved before the prompt is answered", saved.get("localhost") == "sub", saved)
    await pop.evaluate("() => window.__cb(false)")
    await pop.wait_for_timeout(500)
    saved = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("  denied: goes back to the exact host (still on)", saved.get("localhost") is True, saved)
    h.check("  denied: box is unticked", not await pop.evaluate("() => document.getElementById('sub').checked"))
    await pop.close()
    await pg.close()

    # switching on from scratch with the box ticked
    await h.reset()
    pg, pop = await popup_for(h, "localhost")
    await pop.evaluate("""() => { window.__asked = [];
        chrome.permissions.contains = (o, cb) => cb(false);
        chrome.permissions.request = (o, cb) => { window.__asked.push(o.origins); }; }""")
    await pop.evaluate("() => { document.getElementById('sub').checked = true; document.getElementById('toggle').click(); }")
    await pop.wait_for_timeout(500)
    asked = await pop.evaluate("() => window.__asked")
    saved = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("switching on with 'subdomains' ticked requests all four patterns and saves 'sub'",
            asked and len(asked[0]) == 4 and saved.get("localhost") == "sub", [asked, saved])
    await pop.close()
    await pg.close()

    # ---- options page shows it ----
    await h.reset()
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { localhost: 'sub' } })")
    op = await h.ctx.new_page()
    await op.goto(f"chrome-extension://{h.ext_id}/options.html")
    await op.wait_for_timeout(500)
    row = await op.inner_text("#sites li")
    h.check("options: a 'sub' site is labelled as including subdomains", "localhost" in row and "*." in row, row)
    await op.close()


async def run_overlap(h):
    """Removing a '*.host' grant must not be asked to take a separate ON site (www.host) with it."""
    await h.reset()
    await h.sw.evaluate("""() => { self.__removed = [];
        if (!self.__origRemove) self.__origRemove = chrome.permissions.remove.bind(chrome.permissions);
        chrome.permissions.remove = async (p) => { self.__removed.push(...(p.origins || [])); return true; }; }""")
    await h.sw.evaluate("() => chrome.storage.local.set({ sites: { 'example.test': 'sub', 'www.example.test': true } })")
    await asyncio.sleep(0.8)
    await h.sw.evaluate("() => { self.__removed = []; return chrome.storage.local.set({ sites: { 'www.example.test': true } }); }")
    await asyncio.sleep(0.8)
    rem = await h.sw.evaluate("() => self.__removed")
    h.check("switching off example.test keeps the wildcard while www.example.test is on",
            not any("*." in o for o in rem) and "http://example.test/*" in rem, rem)
    await h.sw.evaluate("() => { chrome.permissions.remove = self.__origRemove; }")


async def run_parse(h):
    await h.reset()
    op = await h.ctx.new_page()
    await op.goto(f"chrome-extension://{h.ext_id}/options.html")
    r = await op.evaluate("() => ({ a: parse('*##.x'), b: parse('日本.jp##.x'), c: parse('##.x') })")
    h.check("options: '*##.x' means everywhere, like '##.x'", not r['a']['errors'] and '*' in r['a']['custom'] and '*' in r['c']['custom'], r)
    h.check("options: a Unicode host is stored as its xn-- form", not r['b']['errors'] and any(k.startswith('xn--') for k in r['b']['custom']), r['b'])
    await op.close()
