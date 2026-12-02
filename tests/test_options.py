"""Options page: sites that are ON (switch off = give access back), my-filters editor with validation,
import / export."""
import json
import tempfile
from pathlib import Path

from harness import URL, PORT_A


async def open_options(h):
    pg = await h.ctx.new_page()
    await pg.goto(f"chrome-extension://{h.ext_id}/options.html")
    await pg.wait_for_timeout(500)
    return pg


async def run_main(h):
    m = json.loads((Path(h.ext_dir) / "manifest.json").read_text())
    h.check("options: declared in the manifest as a tab page", m.get("options_ui", {}).get("page") == "options.html" and m["options_ui"].get("open_in_tab") is True)

    await h.reset(sites=["localhost", "127.0.0.1"])
    await h.sw.evaluate("() => chrome.storage.local.set({ custom: { localhost: { ads: ['#txt', '.b > .c:nth-of-type(2)'], notAds: ['#keep'] } } })")
    pg = await open_options(h)
    hosts = await pg.evaluate("() => [...document.querySelectorAll('#sites li .host')].map(e => e.textContent)")
    h.check("options: lists the sites that are ON", sorted(hosts) == ["127.0.0.1", "localhost"], hosts)
    text = await pg.input_value("#filters")
    h.check("options: filters are shown as host##selector / host#@#selector lines",
            "localhost##.b > .c:nth-of-type(2)" in text and "localhost##" in text and "localhost#@##keep" in text, text)

    # switch a site off from here
    await pg.evaluate("() => document.querySelector('#sites li[data-host=\"127.0.0.1\"] button').click()")
    await pg.wait_for_timeout(600)
    sites = await h.sw.evaluate("async () => (await chrome.storage.local.get('sites')).sites")
    h.check("options: 'switch off' removes the site", "127.0.0.1" not in sites and sites.get("localhost"), sites)
    h.check("options: list updates", await pg.evaluate("() => document.querySelectorAll('#sites li').length") == 1)

    # a bad line stops the whole save and names the line
    await pg.fill("#filters", "localhost##.fine\nthis is not a rule\nlocalhost##div:bogus-pseudo\nlocalhost#@#.keep2\n")
    await pg.click("#save")
    await pg.wait_for_timeout(400)
    status = await pg.inner_text("#status")
    custom = await h.sw.evaluate("async () => (await chrome.storage.local.get('custom')).custom")
    h.check("options: invalid lines are reported with line numbers and nothing is saved",
            "2" in status and "3" in status and custom["localhost"]["notAds"] == ["#keep"], [status, custom])

    # a good save
    await pg.fill("#filters", "! my filters\nlocalhost##.fine\nlocalhost##.fine\nexample.org##.x > .y\nlocalhost#@#.keep2\n")
    await pg.click("#save")
    await pg.wait_for_timeout(400)
    custom = await h.sw.evaluate("async () => (await chrome.storage.local.get('custom')).custom")
    h.check("options: saves per site, drops duplicates and comments",
            custom == {"localhost": {"ads": [".fine"], "notAds": [".keep2"]}, "example.org": {"ads": [".x > .y"], "notAds": []}}, custom)

    # export
    async with pg.expect_download() as dl:
        await pg.click("#export")
    d = await dl.value
    exported = Path(await d.path()).read_text()
    h.check("options: export downloads the same lines", "localhost##.fine" in exported and "example.org##.x > .y" in exported, exported)
    h.check("options: export has the file name adshower-filters.txt", d.suggested_filename == "adshower-filters.txt", d.suggested_filename)

    # import adds to the editor; not saved until Save
    tmp = Path(tempfile.mkdtemp()) / "in.txt"
    tmp.write_text("localhost##.imported\n")
    await pg.set_input_files("#import", str(tmp))
    await pg.wait_for_timeout(400)
    h.check("options: import fills the editor", "localhost##.imported" in await pg.input_value("#filters"))
    custom = await h.sw.evaluate("async () => (await chrome.storage.local.get('custom')).custom")
    h.check("options: ... but is not saved until you press Save", ".imported" not in json.dumps(custom))
    await pg.close()

    # the saved filters really work on a page
    await h.reset(sites=["localhost"])
    await h.sw.evaluate("() => chrome.storage.local.set({ custom: { localhost: { ads: ['#txt'], notAds: [] } } })")
    page = await h.page(URL + "/ancestor.html", wait=1500)
    h.check("options: a saved filter shows that element on the page", await h.vis(page, "#txt") is True)
    await page.close()


async def run_hosts(h):
    """User filters follow EasyList's host rules: subdomains, comma lists, ~exclusions, 'everywhere except'."""
    async def save(lines):
        pg = await open_options(h)
        await pg.fill("#filters", lines)
        await pg.click("#save")
        await pg.wait_for_timeout(400)
        status = await pg.inner_text("#status")
        text = await pg.input_value("#filters")
        await pg.close()
        return status, text

    async def shown(host):
        pg = await h.page(f"http://{host}:{PORT_A}/ancestor.html", wait=1500)
        v = await h.vis(pg, "#txt")
        await pg.close()
        return v

    await h.reset(sites=["sub.localhost", "other.localhost"])
    await save("localhost##p#txt\n")
    h.check("user filter for a domain applies to its subdomains (sub.localhost)", await shown("sub.localhost") is True)
    await save("sub.localhost##p#txt\n")
    h.check("a filter for a subdomain does not apply to a sibling (other.localhost)", await shown("other.localhost") is False)
    await save("localhost,~sub.localhost##p#txt\n")
    h.check("'localhost,~sub.localhost##': excluded subdomain is skipped", await shown("sub.localhost") is False)
    h.check("'localhost,~sub.localhost##': other subdomain is covered", await shown("other.localhost") is True)
    await save("~sub.localhost##p#txt\n")
    h.check("'~sub.localhost##' = everywhere except: applies elsewhere", await shown("other.localhost") is True)
    h.check("'~sub.localhost##' = everywhere except: not on the excluded host", await shown("sub.localhost") is False)
    await save("sub.localhost,other.localhost##p#txt\n")
    h.check("comma list covers both hosts", await shown("sub.localhost") is True and await shown("other.localhost") is True)
    status, text = await save("a.example,b.example,~c.a.example##.x\n")
    h.check("comma lists are saved and shown back, one line per host, exclusions kept",
            "a.example,~c.a.example##.x" in text and "b.example,~c.a.example##.x" in text, [status, text])
    status, text = await save("a.example,##.x\n,b.example##.y\nexample..com##.z\n")
    h.check("empty host entries and '..' are rejected", "1" in status and "2" in status and "3" in status, status)


async def run(h):
    await run_main(h)
    await run_hosts(h)
