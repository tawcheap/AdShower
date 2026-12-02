"""Fuzz test: random NESTED pages (HTML, SVG, custom elements, mixed case, escaped names) and random rules
(every attribute operator and flag, :not/:is/:where, combinators, domain rules, ~domain rules, exceptions).

For every element: "covered by an ad" (it or an ancestor is tagged) must equal "it or an ancestor matches an
active rule" according to the browser's own selector engine. Seeds are fixed, so failures reproduce:
    python tests/run_all.py fuzz     (set FUZZ_SEEDS=1-40 for more)
"""
import os
import random

from harness import URL, FIXTURES

HTML_TAGS = ["div", "span", "section", "ul", "li", "my-el", "b", "i", "em"]   # a/p are rare on purpose (see below)
# Generic rules go through "does this look like page content?" (more than 3 <p> or 15 <a> inside a match is
# rejected on purpose). The fuzz pages avoid that, so any miss is a real difference, not a design choice.
RARE_TAGS = ["a"]
SVG_KIDS = ["circle", "rect", "g"]
CLASSES = ["c0", "c1", "c2", "c3", "Cc", "a:b", "x.y", "zz", "Zz", "adbox2", "AdBox2"]                    # as in the DOM
CLASS_SEL = {"c0": ".c0", "c1": ".c1", "c2": ".c2", "c3": ".c3", "Cc": ".Cc", "a:b": ".a\\:b", "x.y": ".x\\.y",
             "zz": ".zz", "Zz": ".Zz", "adbox2": ".adbox2", "AdBox2": ".AdBox2"}
IDS = ["i0", "i1", "i2", "Id3", "a.b"]
ID_SEL = {"i0": "#i0", "i1": "#i1", "i2": "#i2", "Id3": "#Id3", "a.b": "#a\\.b"}
ATTRS = {                      # name -> values that occur in the DOM
    "data-a": ["x1", "x2", "yy", "Foo"], "data-b": ["foo-bar", "bar", "q q"], "title": ["T one", "t two"],
    "lang": ["en", "en-GB", "de"], "href": ["/p/1", "/ad/zz", "https://e.com/AD"],
}
SVG_ATTRS = {"viewBox": ["0 0 10 10", "0 0 5 5"], "preserveAspectRatio": ["none", "xMidYMid"]}
OPS = ["", "=", "^=", "$=", "*=", "~=", "|="]


def build_page(rnd, n=170):
    """Returns (html, count). Children are small inline-blocks so no wrapper is 'too big'."""
    count = [0]

    def attrs_for(svg=False):
        out = []
        if rnd.random() < 0.25:
            out.append(f'id="{rnd.choice(IDS)}"')
        cl = rnd.sample(CLASSES, rnd.choice([0, 0, 1, 1, 2]))
        if cl:
            out.append(f'class="{" ".join(cl)}"')
        pool = dict(ATTRS)
        if svg:
            pool.update(SVG_ATTRS)
        for a, vals in pool.items():
            if rnd.random() < 0.2:
                out.append(f'{a}="{rnd.choice(vals)}"')
        return " ".join(out)

    def node(depth):
        if count[0] >= n:
            return ""
        count[0] += 1
        i = count[0]
        kids = ""
        if depth < 4:
            for _ in range(rnd.choice([0, 0, 1, 2, 3])):
                kids += node(depth + 1)
        if rnd.random() < 0.12 and depth < 3:                                # an inline SVG with children
            inner = ""
            for _ in range(rnd.choice([1, 2])):
                if count[0] >= n:
                    break
                count[0] += 1
                inner += f'<{(k := rnd.choice(SVG_KIDS))} data-n="{count[0]}" {attrs_for(True)}></{k}>'
            return f'<svg data-n="{i}" {attrs_for(True)} style="display:inline-block;width:12px;height:8px">{inner}</svg>'
        tag = rnd.choice(RARE_TAGS) if rnd.random() < 0.03 else rnd.choice(HTML_TAGS)
        if tag == "li":
            return f'<ul><li data-n="{i}" {attrs_for()} style="display:inline-block;min-width:10px;min-height:6px">{kids}</li></ul>'
        return f'<{tag} data-n="{i}" {attrs_for()} style="display:inline-block;min-width:10px;min-height:6px">{kids}</{tag}>'

    html = ""
    while count[0] < n:
        html += node(0)
    return html, count[0]


CLASS_ATTR_FORMS = ['[class~="c0 c1"]', '[class~="zz"]', '[class="c0 c1"]', '[class*="c0 c1"]', '[class^="c0"]', '[class$="Zz"]',
                    '[class~="Zz"]', '.c0\\ c1', '[class="zz" i]', '[class~="AdBox2" i]']


def component(rnd):
    r = rnd.random()
    if r < 0.06:
        return rnd.choice(CLASS_ATTR_FORMS)
    if r < 0.30:
        return rnd.choice(list(CLASS_SEL.values()))
    if r < 0.40:
        return rnd.choice(list(ID_SEL.values()))
    a = rnd.choice(list(ATTRS) + ["viewBox", "preserveAspectRatio", "DATA-A", "Title"])
    vals = ATTRS.get(a) or SVG_ATTRS.get(a) or ATTRS.get(a.lower(), ["x1"])
    op = rnd.choice(OPS)
    if op == "":
        return f"[{a}]"
    v = rnd.choice(vals)
    if op in ("^=", "|="):
        v = v[: rnd.randrange(1, len(v) + 1)]
    elif op in ("$=", "*="):
        v = v[rnd.randrange(0, len(v)):]
    elif op == "~=":
        v = v.split()[0]
    flag = rnd.choice(["", "", " i", " s", "i"])
    form = rnd.choice(["dq", "sq", "id"])
    if form == "id" and v.replace("-", "").isalnum() and not flag.strip() == "i" or (form == "id" and flag == " i"):
        return f"[{a}{op}{v}{flag if flag.startswith(' ') else ''}]" if v.replace("-", "").isalnum() else f'[{a}{op}"{v}"{flag}]'
    q = "'" if form == "sq" else '"'
    return f"[{a}{op}{q}{v}{q}{flag}]"


def make_rule(rnd):
    parts = [component(rnd) for _ in range(rnd.choice([1, 2, 2, 3]))]
    if rnd.random() < 0.35:
        parts.insert(0, rnd.choice(HTML_TAGS + ["a", "p", "svg", "circle", "DIV", "SVG"]))
    sel = "".join(parts)
    r = rnd.random()
    if r < 0.12:
        sel += rnd.choice([":not(.c0)", ":not([data-a])", ":is(.c1,.c2)", ":where(div,span)", ":first-child", ":nth-child(2n)", ":empty"])
    elif r < 0.30:
        sel = rnd.choice(["body ", "div ", ".c1 ", "div > ", "svg > ", ".c2 + ", ".c0 ~ ", "section "]) + sel
    return sel


async def run(h):
    spec = os.environ.get("FUZZ_SEEDS", "1-10")
    lo, _, hi = spec.partition("-")
    seeds = range(int(lo), int(hi or lo) + 1)
    path = FIXTURES / "_fuzz.html"
    total_rules = total_cov = total_el = 0
    problems = []
    try:
        for seed in seeds:
            rnd = random.Random(seed)
            body, n = build_page(rnd)
            path.write_text("<!doctype html><body>" + body + "</body>")
            rules = sorted({make_rule(rnd) for _ in range(45)})
            lines, active = ["[Adblock Plus 2.0]"], []
            for i, r in enumerate(rules):
                k = i % 12
                if k == 0:
                    lines.append("localhost##" + r); active.append(r)               # a rule for this very site
                elif k == 1:
                    lines.append("~localhost##" + r)                                # 'everywhere except here': inactive
                elif k == 2:
                    lines += ["##" + r, "#@#" + r]                                  # excepted: inactive
                elif k == 3:
                    lines += ["localhost##" + r, "localhost#@#" + r]                # excepted for this site: inactive
                else:
                    lines.append("##" + r); active.append(r)
            await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": True})
            res = await h.sw.evaluate("(t) => installEasylist(t, 'fuzz', 1)", "\n".join(lines))
            assert res["ok"], res
            await h.set_storage({}, 600)
            pg = await h.page(URL + "/_fuzz.html", wait=2200)
            exp = set(await pg.evaluate("""(rules) => {
                const hit = new Set();
                for (const r of rules) { let list; try { list = document.querySelectorAll(r); } catch (e) { continue; }
                    list.forEach(e => hit.add(e)); }
                const covered = new Set();
                document.querySelectorAll('[data-n]').forEach(e => { for (let p = e; p; p = p.parentElement) if (hit.has(p)) { covered.add(e.dataset.n); break; } });
                return [...covered]; }""", active))
            got = set(await pg.evaluate("""() => { const out = [];
                document.querySelectorAll('[data-n]').forEach(e => { if (e.closest('[data-adshower="ad"]')) out.push(e.dataset.n); }); return out; }"""))
            miss, extra = sorted(exp - got, key=int), sorted(got - exp, key=int)
            total_rules += len(active)
            total_cov += len(exp)
            total_el += n
            if miss or extra:
                # name the rules that explain the first missed element
                why = ""
                if miss:
                    why = await pg.evaluate("""([n, rules]) => { const e = document.querySelector('[data-n="'+n+'"]'); const out = [];
                        for (const r of rules) { try { for (let p = e; p; p = p.parentElement) if (p.matches(r)) { out.push(r); break; } } catch (x) {} }
                        return out.slice(0, 4); }""", [miss[0], active])
                problems.append((seed, f"missed {miss[:6]} invented {extra[:6]} via {why}"))
            await pg.close()
        h.check(f"fuzz: {len(list(seeds))} seeds, {total_rules} active rules, {total_cov}/{total_el} elements covered: none missed, none invented",
                not problems, problems[:4])
        h.check("fuzz: not vacuous (5-85% of elements covered overall)", 0.05 * total_el <= total_cov <= 0.85 * total_el, f"{total_cov}/{total_el}")
    finally:
        path.unlink(missing_ok=True)
