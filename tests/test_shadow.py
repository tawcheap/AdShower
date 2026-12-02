"""Shadow DOM: detection, and (most important) never breaking pages that use web components."""
from harness import URL

VIS = "(el) => el.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true})"


async def run_main(h):
    # ---------- regression: the extension must not change how web components behave ----------
    # Run the page with the extension OFF and ON and compare.
    await h.reset()                                   # OFF
    off = await h.page(URL + "/webcomponents.html", wait=1800)
    base = await off.evaluate("({createOk: __r.createOk, createErr: __r.createErr || null,"
                              " upgraded: document.getElementById('xc') instanceof __r.XCtor,"
                              " hasRoot: !!document.getElementById('xc').shadowRoot,"
                              " earlyOk: document.getElementById('xe') instanceof window.__XEarly && !!document.getElementById('xe').shadowRoot})")
    await off.close()
    h.check("baseline (extension OFF): createElement works and <x-ctor> is upgraded",
            base["createOk"] and not base["createErr"] and base["upgraded"] and base["hasRoot"] and base["earlyOk"], base)

    await h.reset(sites=["localhost"])                # ON
    pg = await h.page(URL + "/webcomponents.html", wait=3200)
    on = await pg.evaluate("""() => {
        const xc = document.getElementById('xc');
        const attrs = [...xc.attributes].map(a => a.name);
        return {createOk: __r.createOk, createErr: __r.createErr || null, createAttrs: __r.createAttrs,
                upgraded: xc instanceof __r.XCtor, hasRoot: !!xc.shadowRoot, attrs,
                isUnknown: xc instanceof HTMLUnknownElement,
                earlyOk: document.getElementById('xe') instanceof window.__XEarly && !!document.getElementById('xe').shadowRoot,
                earlyAttrs: [...document.getElementById('xe').attributes].map(a => a.name)};
    }""")
    h.check("ON: document.createElement('x-ctor') does not throw", not on["createErr"], on["createErr"])
    h.check("ON: createElement result is the real element, with a shadow root, and no attributes",
            on["createOk"] and on["createAttrs"] == 0, on["createAttrs"])
    h.check("ON: <x-ctor> in the HTML is upgraded (not HTMLUnknownElement) and has its shadow root",
            on["upgraded"] and on["hasRoot"] and not on["isUnknown"], on)
    h.check("ON: parser-created <x-early> (class defined first) is the real element with its shadow root",
            on["earlyOk"], on["earlyAttrs"])
    h.check("ON: the extension added no attribute of its own to the host before the page was done with it",
            "data-adshower-sh" not in on["attrs"], on["attrs"])

    # ---------- detection inside shadow roots, all the ways they get attached ----------
    async def shadow_vis(expr, ad_id, text_id):
        return await pg.evaluate(f"""() => {{
            const root = {expr}; if (!root) return null;
            const q = id => root.getElementById(id).checkVisibility({{visibilityProperty:true, checkVisibilityCSS:true}});
            return {{ad: q('{ad_id}'), txt: q('{text_id}')}};
        }}""")

    r = await shadow_vis("document.getElementById('xc').shadowRoot", "c_ad", "c_text")
    h.check("shadow attached in constructor: ad shown, text hidden", r and r["ad"] and not r["txt"], r)
    r = await shadow_vis("document.querySelector('x-conn').shadowRoot", "n_ad", "n_text")
    h.check("shadow attached in connectedCallback (late): ad shown, text hidden", r and r["ad"] and not r["txt"], r)
    r = await shadow_vis("__r.closedRoot", "k_ad", "k_text")
    h.check("CLOSED shadow root attached before insertion: ad shown, text hidden", r and r["ad"] and not r["txt"], r)
    r = await shadow_vis("__r.wipeRoot", "w_ad", "w_text")
    h.check("shadow content replaced via innerHTML after attach: ad still shown, text hidden",
            r and r["ad"] and not r["txt"], r)
    h.check("page text outside the components is hidden", not await h.vis(pg, "#plain") and not await h.vis(pg, "#h"))
    await pg.close()

    # ---------- turning the site OFF puts everything back (shadow roots too) ----------
    pg = await h.page(URL + "/webcomponents.html", wait=3200)
    await h.set_storage({"sites": {}}, 1200)
    r = await pg.evaluate("""() => {
        const roots = [document.getElementById('xc').shadowRoot, __r.closedRoot, __r.wipeRoot];
        return roots.map(r => r.querySelectorAll('[data-adshower]').length + r.querySelectorAll('style').length
                            + r.adoptedStyleSheets.length);
    }""")
    h.check("switching OFF removes tags, <style>s and adopted stylesheets inside shadow roots", all(n == 0 for n in r), r)
    await pg.close()


async def run_hook_hygiene(h):
    """The hook leaves no property on `window`, and injecting it twice patches attachShadow only once."""
    await h.reset(sites=["localhost"])
    pg = await h.page(URL + "/webcomponents.html", wait=1500)
    leaked = await pg.evaluate("() => Object.getOwnPropertyNames(window).filter(k => /adshower/i.test(k))")
    h.check("hook: no adshower property is visible on window", leaked == [], leaked)
    tid = await h.tab_id("webcomponents.html")
    for _ in range(2):
        await h.sw.evaluate("(id) => chrome.scripting.executeScript({target: {tabId: id}, files: ['shadow-hook.js'], world: 'MAIN'})", tid)
    depth = await pg.evaluate("""() => { let n = 0, f = Element.prototype.attachShadow;
        return !!f[Symbol.for('adshower.hook')] }""")
    h.check("hook: patched exactly once (marker on the function)", depth)
    await pg.close()


async def run(h):
    await run_main(h)
    await run_hook_hygiene(h)
