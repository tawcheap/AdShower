"""List hygiene: honour '! Expires', send If-None-Match, accept 304, only check when stale."""

BODY = "[Adblock Plus 2.0]\n! Expires: 4 days (update frequency)\n" + "\n".join(f"##.zzh-{i}" for i in range(620)) + "\n"

MOCK = """() => {
  self.__calls = [];
  if (!self.__realFetch) self.__realFetch = self.fetch;
  self.fetch = async (url, opts = {}) => {
    const h = opts.headers || {};
    self.__calls.push({ url, inm: h['If-None-Match'] || null });
    if (h['If-None-Match'] === 'W/"v1"') return new Response(null, { status: 304 });
    return new Response(self.__body, { status: 200, headers: { ETag: 'W/"v1"' } });
  };
}"""


async def run(h):
    h.check("Expires: days", await h.sw.evaluate("() => parseExpires('! Expires: 4 days (update frequency)')") == 4 * 24 * 60)
    h.check("Expires: hours", await h.sw.evaluate("() => parseExpires('x\\n! Expires: 12 hours')") == 720)
    h.check("Expires: missing -> null", await h.sw.evaluate("() => parseExpires('##.a')") is None)
    h.check("Expires: absurd values are clamped (1 day .. 14 days)",
            await h.sw.evaluate("() => [parseExpires('! Expires: 1 hours'), parseExpires('! Expires: 400 days')]") == [720, 14 * 24 * 60])

    await h.reset()
    await h.sw.evaluate("(b) => { self.__body = b; }", BODY)
    await h.sw.evaluate(MOCK)
    r = await h.sw.evaluate("() => updateEasylist()")
    meta = await h.sw.evaluate("() => chrome.storage.local.get('el:meta').then(m => m['el:meta'])")
    h.check("first download installs the list and remembers ETag + Expires",
            r["ok"] and meta["etag"] == 'W/"v1"' and meta["expiresMin"] == 5760, meta)
    first_updated = meta["updated"]

    import asyncio
    await asyncio.sleep(0.05)
    r = await h.sw.evaluate("() => updateEasylist()")
    calls = await h.sw.evaluate("() => self.__calls")
    meta2 = await h.sw.evaluate("() => chrome.storage.local.get('el:meta').then(m => m['el:meta'])")
    h.check("second request sends If-None-Match", calls[-1]["inm"] == 'W/"v1"', calls[-1])
    h.check("304 keeps the stored list and refreshes the timestamp",
            r["ok"] and meta2["rules"] == meta["rules"] and meta2["updated"] > first_updated, [r, meta2])

    n = len(calls)
    await h.sw.evaluate("() => updateIfStale()")
    await asyncio.sleep(0.3)
    h.check("fresh list: updateIfStale does not hit the network", len(await h.sw.evaluate("() => self.__calls")) == n)
    await h.sw.evaluate("() => chrome.storage.local.get('el:meta').then(m => { m['el:meta'].updated -= 5 * 24 * 3600 * 1000; return chrome.storage.local.set(m); })")
    await h.sw.evaluate("() => updateIfStale()")
    await asyncio.sleep(0.5)
    h.check("list older than its Expires: updateIfStale downloads again", len(await h.sw.evaluate("() => self.__calls")) == n + 1)

    await h.sw.evaluate("() => { self.fetch = self.__realFetch; }")
