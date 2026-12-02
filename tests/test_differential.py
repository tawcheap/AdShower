"""Differential test for the EasyList index.

Random pages and random generic rules. For every element, "shown as an ad" must equal "some rule matches
it according to the browser's own selector engine" -- so the id/class index, the attribute/tag
pruning and the chunking can never lose (or invent) a match. Several seeds.
"""
import random

from harness import URL, FIXTURES

TAGS = ["div", "a", "span", "p", "section"]
CLASSES = [f"c{i}" for i in range(6)]
ATTRS = {"data-a": ["x1", "x2", "yy"], "data-b": ["foo-bar", "bar", "q"], "href": ["/p/1", "/ad/zz", "https://e.com/ad"], "title": ["T one", "t two"]}
OPS = ["", "=", "^=", "$=", "*=", "~="]


def gen_page(rnd, n=240):
    els = []
    for i in range(n):
        tag = rnd.choice(TAGS)
        attrs = []
        if rnd.random() < 0.35:
            attrs.append(f'id="i{rnd.randrange(40)}x{i % 3}"')       # ids may repeat across elements; fine
        cl = rnd.sample(CLASSES, rnd.choice([0, 0, 1, 2]))
        if cl:
            attrs.append(f'class="{" ".join(cl)}"')
        for a, vals in ATTRS.items():
            if rnd.random() < 0.3:
                attrs.append(f'{a}="{rnd.choice(vals)}"')
        els.append(f'<{tag} data-n="{i}" {" ".join(attrs)} style="display:block;padding:3px">e{i}</{tag}>')
    return els


def gen_rules(rnd, els_html, n=60):
    rules = set()
    all_ids = sorted({tok.split('"')[1] for h in els_html for tok in h.split() if tok.startswith('id="')})
    while len(rules) < n:
        parts = []
        if rnd.random() < 0.4:
            parts.append(rnd.choice(TAGS))
        if all_ids and rnd.random() < 0.2:
            parts.append("#" + rnd.choice(all_ids))
        for _ in range(rnd.choice([0, 0, 1, 2])):
            parts.append("." + rnd.choice(CLASSES))
        for _ in range(rnd.choice([0, 0, 1, 1, 2])):
            a = rnd.choice(list(ATTRS))
            op = rnd.choice(OPS)
            if op == "":
                parts.append(f"[{a}]")
            else:
                v = rnd.choice(ATTRS[a])
                if op in ("^=", "$=", "*="):
                    v = v[: max(1, rnd.randrange(1, len(v) + 1))] if op == "^=" else v[rnd.randrange(0, len(v)):]
                parts.append(f'[{a}{op}"{v}"]')
        if rnd.random() < 0.1:
            parts.append(":not(.c0)")
        if sum(p[0] in "#.[" for p in parts) < 2:
            continue                                   # one-feature rules (.c1, [href]) match most of the page: vacuous
        sel = "".join(parts)
        if sel[0] in "#.[:" or sel[0].isalpha():
            if rnd.random() < 0.15:
                sel = "body " + sel
            rules.add(sel)
    return sorted(rules)


async def run(h):
    path = FIXTURES / "_diff.html"
    try:
        for seed in (1, 2, 3):
            rnd = random.Random(seed)
            els = gen_page(rnd)
            rules = gen_rules(rnd, els)
            path.write_text("<!doctype html><body>" + "\n".join(els) + "</body>")
            await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": True})
            text = "[Adblock Plus 2.0]\n" + "\n".join("##" + r for r in rules)
            r = await h.sw.evaluate("(t) => installEasylist(t, 'diff', 1)", text)
            assert r["ok"], r
            await h.set_storage({}, 800)
            pg = await h.page(URL + "/_diff.html", wait=3500)
            expected = await pg.evaluate("""(rules) => {
                const out = new Set();
                for (const r of rules) { try { document.querySelectorAll(r).forEach(e => { if (e.dataset.n !== undefined) out.add(e.dataset.n); }); } catch (e) {} }
                return [...out];
            }""", rules)
            shown = await pg.evaluate("""() => [...document.querySelectorAll('body > *')]
                .filter(e => e.dataset.n !== undefined && e.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true})).map(e => e.dataset.n)""")
            exp, got = set(expected), set(shown)
            missing = sorted(exp - got, key=int)[:10]
            extra = sorted(got - exp, key=int)[:10]
            h.check(f"differential seed {seed}: the test is not vacuous (5-70% of elements match, {len(exp)}/{len(els)})",
                    0.05 * len(els) <= len(exp) <= 0.70 * len(els), len(exp))
            h.check(f"differential seed {seed}: {len(rules)} rules, {len(exp)} matching elements -- none missed, none invented",
                    not missing and not extra, f"missed={missing} invented={extra}")
            await pg.close()
    finally:
        path.unlink(missing_ok=True)
