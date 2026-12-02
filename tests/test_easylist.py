"""EasyList: parsing, indexing, per-domain rules, exceptions, and end-to-end matching."""
from harness import URL

LIST = """[Adblock Plus 2.0]
! Title: test list
##.el-class-ad
###el-id-ad
##div.el-two.el-cls
##a[href*="zz-track"]
##.ctor-test:not(.keep)
localhost##.site-only
127.0.0.1##.other-site-only
##.exc-ad
localhost#@#.exc-ad
~localhost##.neg-ad
example.org,~sub.example.org##.complex
##.proc:-abp-has(.x)
localhost#?#.procedural
##+js(abort-on-property-read, foo)
##.a, .b-multi
##.constructor
"""


async def run(h):
    # ----- parser / index (pure function, runs in the service worker) -----
    p = await h.sw.evaluate("(t) => parseEasylist(t)", LIST)
    g, d = p["generic"], p["domains"]
    h.check("generic class and id rules are indexed by token",
            g["classes"].get("el-class-ad") == [".el-class-ad"] and g["ids"].get("el-id-ad") == ["#el-id-ad"])
    h.check("compound selector is indexed by a class of its rightmost compound",
            g["classes"].get("el-two") == ["div.el-two.el-cls"])
    h.check(":not(.x) does not index under x", "keep" not in g["classes"] and g["classes"].get("ctor-test") == [".ctor-test:not(.keep)"])
    h.check("attribute-only rules go to the unindexed bucket", g["other"] == ['a[href*="zz-track"]'], g["other"])
    h.check("comma lists are split into separate rules", g["classes"].get("a") == [".a"] and g["classes"].get("b-multi") == [".b-multi"])
    h.check("domain## rules are keyed by hostname", d["localhost"]["h"] == [".site-only"] and d["127.0.0.1"]["h"] == [".other-site-only"])
    h.check("domain#@# exceptions are recorded for that domain", d["localhost"]["x"] == [".exc-ad"])
    h.check("~domain-only rules apply everywhere except there", g["neg"] == [{"s": ".neg-ad", "n": ["localhost"]}], g["neg"])
    h.check("domain list with an excluded subdomain is kept with its exclusion",
            d["example.org"]["h"] == [{"s": ".complex", "n": ["sub.example.org"]}])
    flat = str(p)
    h.check("unsupported rule types are skipped (:-abp-has, #?#, scriptlets)",
            "proc" not in flat and "procedural" not in flat and "abort-on" not in flat)
    h.check("hide-rule count is right", p["rules"] == 12, p["rules"])
    h.check("a class named 'constructor' / 'proto' cannot collide with Object.prototype",
            g["classes"].get("constructor") == [".constructor"])

    # ----- end to end -----
    await h.reset(sites=["localhost"])
    r = await h.sw.evaluate("(t) => installEasylist(t, 'test')", LIST)
    h.check("installEasylist stores the index", r["ok"], r)
    meta = await h.sw.evaluate("() => chrome.storage.local.get('el:meta').then(m => m['el:meta'])")
    h.check("metadata written (version, rule count)", meta and meta["version"] == 2 and meta["rules"] == 12, meta)

    pg = await h.page(URL + "/easylist.html", wait=3000)
    shown = {k: await h.vis(pg, "#" + k) for k in [
        "el_class", "el-id-ad", "el_two", "el_attr", "ctor_hit", "site_only", "multi"]}
    h.check("matches: class, id, compound, attribute, :not() hit, this-site rule, comma-list member",
            all(shown.values()), shown)
    hidden = {k: await h.vis(pg, "#" + k) for k in [
        "ctor_keep", "other_only", "exc_ad", "neg_ad", "procedural", "plain", "h"]}
    h.check("no match: :not() excluded, other-site rule, exception, ~localhost rule, unsupported rule, page text",
            not any(hidden.values()), hidden)
    h.check("classes named constructor / toString / __proto__ don't break matching (the rule for 'constructor' works, others stay hidden)",
            await h.vis(pg, "#ctorclass") and not await h.vis(pg, "#protoclass"))
    await pg.close()

    # switching EasyList off in settings applies live and falls back to the built-in list only
    pg = await h.page(URL + "/easylist.html", wait=2500)
    await h.set_storage({"settings": {"gallery": False, "easylist": False}}, 1500)
    h.check("EasyList switched off: its ads disappear again", not await h.vis(pg, "#el_class") and not await h.vis(pg, "#site_only"))
    await h.set_storage({"settings": {"gallery": False, "easylist": True}}, 1500)
    h.check("EasyList switched back on: they return without a reload", await h.vis(pg, "#el_class") and await h.vis(pg, "#site_only"))
    await pg.close()

    # re-installing a different list removes the old domain rules
    await h.sw.evaluate("(t) => installEasylist(t, 'test2')", "##.only-this\n")
    keys = await h.sw.evaluate("() => chrome.storage.local.get(null).then(o => Object.keys(o).filter(k => k.startsWith('el:d:')))")
    h.check("installing a new list clears the previous list's per-domain keys", keys == [], keys)
