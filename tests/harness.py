"""Shared test harness.

Starts two local web servers (two origins, so cross-origin iframes are real), launches a real
Chromium with the extension loaded, and offers small helpers. Every test module exposes
`async def run(h)` and records results with `h.check(name, condition, detail)`.
"""
import asyncio
import functools
import http.server
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(ROOT / "scripts"))
import build  # noqa: E402

PORT_A, PORT_B = 8765, 8766
URL = f"http://localhost:{PORT_A}"          # main test site
URL_B = f"http://localhost:{PORT_B}"        # second origin (cross-origin iframes)
URL_IP = f"http://127.0.0.1:{PORT_A}"       # a different *host* (for per-site tests)

VISIBLE_JS = "(e) => e && e.checkVisibility({visibilityProperty: true, checkVisibilityCSS: true})"


def _serve(port, requests):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(FIXTURES), **k)

        def log_message(self, fmt, *args):      # called for every response, incl. 204s
            requests.append(self.path)

        def do_GET(self):
            if self.path.startswith("/clicked"):
                self.send_response(204)
                self.end_headers()
                return
            return super().do_GET()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class Harness:
    def __init__(self, real=False):
        """real=True loads the extension folder exactly as shipped (no make_test_build), so
        optional host permissions are NOT granted, like on a fresh install."""
        self.results = []
        self.requests = []
        self.real = real

    # ----- results -----
    def check(self, name, cond, detail=""):
        self.results.append((name, bool(cond)))
        mark = "PASS" if cond else "FAIL"
        print(f"{mark} - {name}" + (f" | {detail}" if detail != "" else ""))

    # ----- lifecycle -----
    async def __aenter__(self):
        self.servers = [_serve(PORT_A, self.requests), _serve(PORT_B, self.requests)]
        self.tmp = Path(tempfile.mkdtemp(prefix="adshower-test-"))
        ext = os.environ.get("ADSHOWER_EXT")
        if not ext:
            # real: manifest exactly as shipped (hosts NOT granted); otherwise hosts are granted up front
            ext = str(build.make_test_build(self.tmp / "ext", grant_hosts=not self.real))
        self.ext_dir = ext
        self.pw = await async_playwright().start()
        opts = dict(
            headless=False,
            viewport={"width": 1280, "height": 720},
            args=["--headless=new", "--no-sandbox",
                  f"--disable-extensions-except={ext}", f"--load-extension={ext}"],
        )
        if os.environ.get("CHROME_PATH"):
            opts["executable_path"] = os.environ["CHROME_PATH"]
        self.ctx = await self.pw.chromium.launch_persistent_context(str(self.tmp / "profile"), **opts)
        self.sw = (self.ctx.service_workers[0] if self.ctx.service_workers
                   else await self.ctx.wait_for_event("serviceworker", timeout=20000))
        self.ext_id = self.sw.url.split("/")[2]
        return self

    async def __aexit__(self, *exc):
        await self.ctx.close()
        await self.pw.stop()
        for s in self.servers:
            s.shutdown()
            s.server_close()          # release the port: a second Harness may start right after
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ----- helpers -----
    async def set_storage(self, obj, wait_ms=700):
        await self.sw.evaluate("(o) => chrome.storage.local.set(o)", obj)
        await asyncio.sleep(wait_ms / 1000)

    async def reset(self, sites=(), **extra):
        """Known state: these hosts ON, default settings, no picks, a tiny fake list."""
        state = {
            "settings": {"gallery": False, "easylist": True},
            "custom": {},
            "sites": {h: True for h in sites},
        }
        state.update(extra)
        await self.sw.evaluate("() => chrome.storage.local.clear()")
        await self.set_storage(state)

    async def page(self, url, init=None, wait=2500, viewport=None):
        pg = await self.ctx.new_page()
        if viewport:
            await pg.set_viewport_size(viewport)
        if init:
            await pg.add_init_script(init)
        await pg.goto(url)
        await pg.wait_for_timeout(wait)
        return pg

    async def vis(self, page, selector):
        return await page.evaluate(
            "(s) => { const e = document.querySelector(s);"
            " return e ? e.checkVisibility({visibilityProperty:true, checkVisibilityCSS:true}) : null }",
            selector)

    async def tab_id(self, fragment):
        return await self.sw.evaluate(
            "async (f) => (await chrome.tabs.query({})).find(t => (t.url||'').includes(f)).id", fragment)

    async def badge(self, fragment):
        tab = await self.tab_id(fragment)
        return await self.sw.evaluate("(id) => chrome.action.getBadgeText({tabId: id})", tab)

    async def popup(self):
        pg = await self.ctx.new_page()
        await pg.goto(f"chrome-extension://{self.ext_id}/popup.html")
        return pg

    def summary(self):
        bad = [n for n, ok in self.results if not ok]
        print(f"\n{len(self.results) - len(bad)}/{len(self.results)} passed")
        for n in bad:
            print("  FAILED:", n)
        return not bad
