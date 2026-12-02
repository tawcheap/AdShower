"""Regression corpus: pages (reconstructed or real) with a list of what must / must not be shown.
See tests/fixtures/corpus/README.md. Normal and gallery mode, and no sideways scroll at 360px."""
import json

from harness import URL, FIXTURES

CORPUS = FIXTURES / "corpus"


async def run(h):
    names = sorted(p.name for p in CORPUS.iterdir() if (p / "expected.json").exists())
    h.check(f"corpus: {len(names)} pages found", len(names) >= 6, names)
    for name in names:
        exp = json.loads((CORPUS / name / "expected.json").read_text())
        rules = CORPUS / name / "rules.txt"
        for gallery in (False, True):
            await h.reset(sites=["localhost"], settings={"gallery": gallery, "easylist": True})
            if rules.exists():
                r = await h.sw.evaluate("(t) => installEasylist(t, 'corpus', 1)", rules.read_text())
                assert r["ok"], r
                await h.set_storage({}, 500)
            pg = await h.page(f"{URL}/corpus/{name}/page.html", wait=exp.get("wait_ms", 2500))
            mode = "gallery" if gallery else "normal"
            bad = []
            for sel in exp["ads"]:
                if await h.vis(pg, sel) is not True:
                    bad.append(f"should be SHOWN: {sel}")
            for sel in exp["hidden"]:
                if await h.vis(pg, sel) is True:
                    bad.append(f"should be HIDDEN: {sel}")
            badge = await h.badge(f"{name}/page.html") if hasattr(h, "badge") else None
            try:
                n = int(badge or 0)
            except ValueError:
                n = 0
            if n < exp.get("min_ads", 0):
                bad.append(f"badge {badge!r} < min_ads {exp['min_ads']}")
            h.check(f"corpus {name} ({mode})", not bad, bad)
            if not gallery:
                await pg.set_viewport_size({"width": 360, "height": 640})
                await pg.wait_for_timeout(600)
                m = await pg.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
                h.check(f"corpus {name}: no sideways scroll at 360px", m[0] <= m[1], m)
            await pg.close()
