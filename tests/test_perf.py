"""Performance on a big page with a big (10,000 rule) EasyList-style list.

The numbers depend on the machine, so the checks only guard against the real failure modes: a
single long freeze, and a CPU cost far above what the page itself needs.
"""
import random

from harness import URL

LONGTASKS = ('(()=>{window.__lt=[];try{new PerformanceObserver(l=>l.getEntries().forEach(e=>window.__lt.push(e.duration)))'
             '.observe({type:"longtask",buffered:true})}catch(e){}})()')


def make_list(n=10000, domains=2000, seed=1):
    rnd = random.Random(seed)
    lines = []
    for i in range(n):
        k = i % 20
        if k < 12:   lines.append(f"##.zzfake-class-{i}")                   # 60% class rules
        elif k < 15: lines.append(f"###zzfake-id-{i}")                       # 15% id rules
        elif k < 17: lines.append(f"##div.zzfake-{i}.zzwrap-{i}")            # 10% compound
        else:        lines.append(f'##a[href*="zzfake-track-{i}"]')          # 15% unindexed attribute rules
    for i in range(domains):
        lines.append(f"zzsite{rnd.randrange(10**6)}.example##.zzspecific-{i}")
    return "\n".join(lines)


async def cpu_and_tasks(h, url, wait=8000):
    """Main-thread CPU time (ms) from navigation start, the long tasks, and whether the ad showed."""
    pg = await h.ctx.new_page()
    await pg.add_init_script(LONGTASKS)
    cdp = await h.ctx.new_cdp_session(pg)
    await cdp.send("Performance.enable")                 # BEFORE navigating, or the page's own load is not counted
    await pg.goto(url)
    await pg.wait_for_timeout(wait)
    metrics = {m["name"]: m["value"] for m in (await cdp.send("Performance.getMetrics"))["metrics"]}
    lt = await pg.evaluate("window.__lt")
    ad = await h.vis(pg, "#realad")
    await pg.close()
    return metrics.get("TaskDuration", 0) * 1000, lt, ad


async def run(h):
    await h.reset()                                                  # extension OFF: the page alone
    base_cpu, base_lt, _ = await cpu_and_tasks(h, URL + "/big.html")
    print(f"      (page alone, extension OFF: {base_cpu:.0f} ms CPU, longest task {max(base_lt or [0]):.0f} ms)")
    h.check("measurement sanity: the 24k-node page alone costs measurable CPU (probe attached in time)", base_cpu > 40, f"{base_cpu:.0f} ms")

    text = make_list()
    for label, easylist in (("built-in rules only", False), ("+10,000 EasyList rules, 2,000 domains", True)):
        await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": easylist})
        if easylist:
            r = await h.sw.evaluate("(t) => installEasylist(t, 'perf')", text)
            assert r["ok"], r
            await h.set_storage({}, 1500)
        cpu, lt, ad = await cpu_and_tasks(h, URL + "/big.html")
        extra = cpu - base_cpu
        mx = max(lt) if lt else 0
        print(f"      [{label}] page+extension CPU {cpu:.0f} ms, extension adds {extra:.0f} ms, longest task {mx:.0f} ms, {len(lt)} long tasks")
        h.check(f"[{label}] longest single task < 150 ms", mx < 150, f"longest={mx:.0f}ms tasks={len(lt)}")
        h.check(f"[{label}] extra CPU over the page alone < 1500 ms", extra < 1500, f"extra={extra:.0f}ms (page+extension {cpu:.0f}ms)")
        h.check(f"[{label}] real ad found", ad)
    await run_unindexable(h)


def make_unindexable(n=10000):
    """Rules that have no class/id to index by: attribute rules (some with values that occur on the
    page's links, most that do not) and rules for 'every site except ...' (also unindexed)."""
    lines = []
    for i in range(n):
        k = i % 4
        if k == 0:   lines.append(f'##a[href*="zzfake-track-{i}"]')
        elif k == 1: lines.append(f'##div[data-zzfake-{i}]')
        elif k == 2: lines.append(f'##[title="zzfake-title-{i}"]')
        else:        lines.append(f"~zzsite{i}.example##.zzneg-{i}")
    return "\n".join(lines)


async def run_unindexable(h):
    """The review's case: cost must not grow with the number of rules that cannot be indexed."""
    await h.reset()
    base_cpu, _, _ = await cpu_and_tasks(h, URL + "/biglinks.html")
    await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": False})
    none_cpu, _, _ = await cpu_and_tasks(h, URL + "/biglinks.html")
    await h.reset(sites=["localhost"], settings={"gallery": False, "easylist": True})
    r = await h.sw.evaluate("(t) => installEasylist(t, 'perf')", make_unindexable())
    assert r["ok"], r
    await h.set_storage({}, 1500)
    cpu, lt, ad = await cpu_and_tasks(h, URL + "/biglinks.html")
    grow = cpu - none_cpu
    print(f"      [unindexable] page alone {base_cpu:.0f} ms, no list {none_cpu:.0f} ms, 10,000 unindexable rules {cpu:.0f} ms (+{grow:.0f} ms), longest task {max(lt or [0]):.0f} ms")
    h.check("[10,000 unindexable rules] adding them costs < 800 ms CPU", grow < 800, f"+{grow:.0f} ms")
    h.check("[10,000 unindexable rules] longest task < 150 ms", max(lt or [0]) < 150, f"{max(lt or [0]):.0f} ms")
    h.check("[10,000 unindexable rules] real ad found", ad)
