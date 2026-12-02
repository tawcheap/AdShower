"""Hand-written selector shapes (SVG, case, flags, escapes, :is/:not, attribute operators).

Each rule goes through the real pipeline (parse -> index -> prune -> scan). For every element, "shown"
must equal "matched by the browser's own selector engine".
"""
from harness import URL, FIXTURES

ELEMENTS = [
    '<svg viewBox="0 0 10 10" style="display:block;width:20px;height:20px"></svg>',
    '<svg style="display:block;width:20px;height:20px"></svg>',
    '<div data-a3="x">a</div>', '<div data-a3="X">b</div>', '<div data-a3="xy">c</div>',
    '<div data-case="Foo">d</div>', '<div data-case="foo">e</div>',
    '<div class="Cls">f</div>', '<div class="cls">g</div>', '<div id="ID">h</div>', '<div id="id">i</div>',
    '<a href="/x/FILE.PDF">j</a>', '<a href="/x/file.pdf">k</a>', '<a href="/x" target="_blank">l</a>',
    '<div data-a="b c">m</div>', '<div data-a="bc">n</div>', '<div lang="en-GB">o</div>', '<div lang="en">p</div>',
    '<div class="a:b">q</div>', '<div data-x=\'a"b\'>r</div>',
    '<div class="c1" data-a="1">s</div>', '<div class="c2" data-a="1">t</div>', '<div class="c3" data-a="1">u</div>',
    '<div data-a="">v</div>', '<input type="TEXT" data-a="1">', '<input type="text" data-a="2">',
    '<p data-a="1" data-b="2">w</p>', '<span data-é="1">x</span>',
    '<div class="x  y">y</div>', '<div class="x-y">z</div>',
    '<div class="AdBox2">A</div>', '<div class="adbox2">B</div>', '<div class="cls with space">C</div>', '<div class="aa bb">D</div>', '<div class="aa">E</div>',
]
RULES = [
    'svg[viewBox="0 0 10 10"]', 'svg[viewBox]', 'svg[viewbox="0 0 10 10"]', '[VIEWBOX]',
    'div[data-a3="x"i]', 'div[data-a3="X"i]', 'div[data-a3=x i]', 'div[data-a3="x" i]', 'div[data-a3="x"]',
    '[data-case="Foo"]', '[data-case="foo" i]', '[DATA-CASE="Foo"]', '.Cls', '.cls', '#ID', '#id',
    'a[href$=".PDF" i]', 'a[href$=".pdf"]', '[data-a~="b"]', '[lang|="en"]', '.a\\:b', '[data-x="a\\"b"]',
    "[data-x='a\"b']", 'div:is(.c1,.c2)[data-a]', 'div:not(.c1)[data-a]', '[data-a=""]', '[data-a^=""]',
    '[data-a*=""]', 'a[target=_blank]', 'input[type=text]', 'input[type="TEXT"]', 'input[type=TEXT i]',
    '*[data-a][data-b]', 'body > [data-a][data-b]', 'div.x.y', 'div.x-y', '[class~="x"]', '[class*="x y"]',
    '.adbox2', '.AdBox2', '.cls\\ with\\ space', '[class~="aa bb"]', '[class~="aa"]', '.aa.bb', '[class="aa bb"]',
    '[data-\\e9]', 'p[data-a]:first-of-type', 'html body [data-a3]',
]


async def run_each(h):
    path = FIXTURES / "_shapes.html"
    try:
        els = [e.replace(">", f' data-n="{i}">', 1) if not e.startswith("<input") else e.replace("<input", f'<input data-n="{i}"', 1) for i, e in enumerate(ELEMENTS)]
        path.write_text("<!doctype html><body>" + "\n".join(els) + "</body>")
        await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": True})
        # one rule at a time: a failure names the rule
        bad = []
        nonempty = 0
        for rule in RULES:
            r = await h.sw.evaluate("(t) => installEasylist(t, 'shape', 1)", "[Adblock Plus 2.0]\n##" + rule + "\n")
            if not r.get("ok"):
                continue                                   # the parser refused the rule (fine: it never runs)
            await h.set_storage({}, 250)
            pg = await h.page(URL + "/_shapes.html", wait=900)
            exp = set(await pg.evaluate("""(r) => { try { return [...document.querySelectorAll(r)].filter(e => e.dataset.n !== undefined).map(e => e.dataset.n); } catch (e) { return null; } }""", rule) or [])
            got = set(await pg.evaluate("""() => [...document.querySelectorAll('body > *')].filter(e => e.dataset.n !== undefined && e.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true})).map(e => e.dataset.n)"""))
            nonempty += bool(exp)
            if exp != got:
                bad.append((rule, sorted(exp - got, key=int), sorted(got - exp, key=int)))
            await pg.close()
        h.check("selector shapes: not vacuous (most rules match something)", nonempty >= 30, nonempty)
        h.check(f"selector shapes: {len(RULES)} rules agree with the browser's own matching", not bad, bad)
    finally:
        path.unlink(missing_ok=True)


async def run_together(h):
    """The same rules installed TOGETHER, as a real list is: shown must equal the union of the browser's matches."""
    path = FIXTURES / "_shapes2.html"
    try:
        els = [e.replace(">", f' data-n="{i}">', 1) if not e.startswith("<input") else e.replace("<input", f'<input data-n="{i}"', 1) for i, e in enumerate(ELEMENTS)]
        path.write_text("<!doctype html><body>" + "\n".join(els) + "</body>")
        await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": True})
        ok_rules = []
        pg = await h.page(URL + "/_shapes2.html", wait=300)
        for r in RULES:
            if await pg.evaluate("(r) => { try { document.querySelector(r); return true; } catch (e) { return false; } }", r):
                ok_rules.append(r)
        await pg.close()
        res = await h.sw.evaluate("(t) => installEasylist(t, 'shape', 1)", "[Adblock Plus 2.0]\n" + "\n".join("##" + r for r in ok_rules) + "\n")
        h.check("selector shapes (together): list installed", res.get("ok"), res)
        await h.set_storage({}, 500)
        pg = await h.page(URL + "/_shapes2.html", wait=1500)
        exp = set(await pg.evaluate("(rules) => { const s = new Set(); for (const r of rules) document.querySelectorAll(r).forEach(e => { if (e.dataset.n !== undefined) s.add(e.dataset.n); }); return [...s]; }", ok_rules))
        got = set(await pg.evaluate("""() => [...document.querySelectorAll('body > *')].filter(e => e.dataset.n !== undefined && e.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true})).map(e => e.dataset.n)"""))
        names = lambda ids: [ELEMENTS[int(i)][:60] for i in sorted(ids, key=int)]
        h.check(f"selector shapes (together): {len(ok_rules)} rules, none missed, none invented",
                exp == got, {"missed": names(exp - got), "invented": names(got - exp)})
        await pg.close()
    finally:
        path.unlink(missing_ok=True)


async def run(h):
    await run_each(h)
    await run_together(h)
