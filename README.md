# 🚿 AdShower

**The opposite of an ad blocker.** Switch it on for a site and the page shows *only its ads*. Everything else disappears.

It is a joke that works: the same detection techniques ad blockers use, pointed the other way.

| Normal page | AdShower on | Gallery mode |
|---|---|---|
| ![normal](docs/1-normal.png) | ![on](docs/2-adshower-on.png) | ![gallery](docs/3-gallery-mode.png) |

*(Screenshots are of a made-up demo page, `tests/fixtures/demo.html`.)*

## Install (developer mode)

1. Download or clone this repository.
2. Open `chrome://extensions` and switch on **Developer mode**.
3. Click **Load unpacked** and choose the **`extension/`** folder.
4. Pin the 🚿 icon, open a page full of ads, click the icon and tick **Shower this site**.

Chrome asks you to allow AdShower on **that one site** the first time. It never asks for "all websites".

Requires Chrome (or Edge/Brave) **121 or newer**. Firefox and Safari are not supported.

## Using it

- **Shower this site** – per-site switch. Nothing happens on sites you have not switched on.
- **Gallery mode** – gathers the ads into one wrapping grid, without moving them (moving an ad iframe reloads it).
- **Use EasyList filters** – the same community list ad blockers use, here used to *find* ads.
- **🎯 Mark a missed ad** – click an ad AdShower missed. ↑/↓ grows/shrinks the selection. Works on ad iframes too: clicking is intercepted, so it does not count as an ad click.
- **🙅 This isn't an ad** – click something that was wrongly shown.
- **💡 Why is this shown?** – click anything that is visible and AdShower names the rule or heuristic behind it (your pick, an EasyList rule for this site, ad-network markup, a class-name guess, a standard ad size, a "Sponsored" label). It saves nothing.
- **Copy diagnostics** – copies a report for bug reports: version, settings, EasyList age, and for each ad its tag, id, classes, size and reason. **No page text, no links and no host name** (if the problem is site-specific, tell the maintainers the address yourself). Nothing is sent anywhere; you paste it yourself.
- **Sites and my filters…** – the options page: the sites that are switched on (switching one off gives its access back), and an editor for your own filters (`site##selector` = this is an ad, `site#@#selector` = this is not), with import and export. Picks made with the picker show up there and can be edited, which helps when a picked selector depended on a class name that changes.
- The toolbar badge shows how many ads were found on the page.

## Things you should know

- **It only works on sites you switch on**, one site at a time.
- **It conflicts with other ad blockers.** If an ad blocker removes the ads, there is nothing left to show. Turn the blocker off for the site you want to shower.
- **Incognito:** extensions are off in Incognito windows by default. Enable it at `chrome://extensions` → AdShower → *Allow in Incognito*.
- **Ads stay clickable.** Advertisers may pay per click, so don't click for fun. AdShower never clicks anything itself, and never will.
- **It is not a privacy tool.** Ads and trackers load exactly as they normally would. AdShower only changes what you *see*.
- **Detection is never perfect.** Some ads will be missed and a few non-ads will be shown. Use the two picker buttons; your picks are remembered per site.
- Unusual pages may behave oddly: infinite scroll and lazy-loading rely on page layout, which AdShower collapses. Switch the site off if a page misbehaves.

## Permissions

| Permission | Why |
|---|---|
| Access to a site (asked per site, when you switch it on; given back when you switch it off) | to find and show that site's ads |
| `activeTab` | so the popup can read the address of the tab you click it on (it is how the popup knows which site to ask about) |
| `storage`, `unlimitedStorage` | your switches and picks, and the downloaded EasyList (it can be several MB) |
| `scripting` | to run AdShower on the sites you switched on |
| `alarms` | to check twice a day whether the EasyList copy is out of date (it is downloaded again only when the list's own expiry, about 4 days, has passed) |
| `easylist.to/easylist/easylist.txt`, and `raw.githubusercontent.com/easylist/easylist/master/easylist/*` | to download EasyList (the second is a fallback; the exact paths are the only ones used) |

See [PRIVACY.md](PRIVACY.md). Short version: no telemetry, no accounts, nothing leaves your browser except the list download.

## How it works

1. For sites you switched on, the background script registers `content.js` (and a tiny `shadow-hook.js`) with Chrome. Other sites never see the extension.
2. `content.js` hides the page *before it is first painted*, then finds ads using a built-in list, your picks, EasyList (site-specific rules and generic rules, with exceptions) and heuristics (standard ad sizes, "Sponsored" labels).
3. Ads are tagged; everything else is `display:none`. Shadow DOM, late-loading ads and framework re-renders are handled.
4. EasyList is stored **indexed by id/class**: a scan runs only the rules whose id or class occurs on the page. Rules that have no id/class (attribute rules, "every site except …" rules) are reduced to what they *require* (tag, attribute names, a piece of an attribute value) and run only if the page contains those things. A rule that cannot be reduced that way (for example one using `:not(...)` in its last part) always runs; **those are the only rules whose cost grows with the list.** In our tests 10,000 rules that cannot be indexed by class/id add about 50 ms; how many such rules the real list has, and what that costs on real sites, has not been measured.

## Development

```bash
pip install -r requirements-dev.txt && playwright install chromium     # once (Playwright is pinned)

python scripts/build.py check        # static checks (manifest, strings, JS syntax, shadow-hook guard, ESLint if installed)
python tests/run_all.py              # the whole suite, in a real Chromium with the extension loaded
python tests/run_all.py shadow perf  # only some modules
FUZZ_SEEDS=1-40 python tests/run_all.py fuzz   # more random pages/rules (default 1-10)
python scripts/build.py package      # dist/adshower-<version>.zip, ready for the Web Store
python scripts/screenshots.py        # regenerate docs/*.png
```

Set `CHROME_PATH` to use a specific Chrome binary instead of Playwright's Chromium.

### What the tests cover

`tests/` drives a real browser against local fixture pages (two origins, so cross-origin iframes are real): detection and false positives, gallery layout, shadow DOM and **web components that attach shadow roots in their constructor** (the extension must never change how those behave), per-site lifecycle and toggling races, overlapping registrations, permission clean-up, a **differential test of the EasyList index** plus 41 hand-written selector shapes (SVG, case, flags, escapes) (random pages and rules; what is shown must equal what the browser's own selector engine matches), list updates (`! Expires`, ETag/304), entity-domain rules, narrow (360 px) windows, the picker on cross-origin ad iframes, EasyList parsing/indexing/domain rules/exceptions, the popup, and performance on a 24,000-node page with a 10,000-rule list.

The `fuzz` module builds random nested pages (HTML, SVG, custom elements, mixed-case and escaped names) and random rules (every attribute operator and flag, `:not`/`:is`/`:where`, combinators, domain rules, `~domain` rules, exceptions) and requires that what AdShower shows equals what the browser's own selector engine matches. It was checked by mutation: re-introducing an earlier bug turns it red. The `corpus` module runs the pages in `tests/fixtures/corpus/` (see its README: **they are reconstructions of real structures, not saved real sites**).

ESLint (`eslint.config.js`, no plugins, real-bug rules only) runs in `check` when installed and always in CI.

### What the tests cannot cover

- **The permission prompt and the real toolbar click.** Chrome's "allow on this site?" dialog cannot be pressed by automation, and headless Chromium does not grant `activeTab` the way a real toolbar click does (I tried `chrome.action.openPopup()`: the popup opens but sees no tab address). Most tests therefore use a build that lists the host permissions as ordinary ones (`scripts/build.py: make_test_build`). A separate `smoke` module runs the manifest exactly as shipped and checks what it can (no broad permissions at install, `activeTab` present, nothing touched on a site that was not granted, the popup's message when it cannot see the tab). **Whether the popup works on first use after a real install has to be checked by hand** (see below).
- **Whether the browser actually removes a site's permission** when you switch it off: tests check that `permissions.remove` is called with the right origins, not what Chrome then does.
- **Real websites and the real EasyList download.** The tests use fixture pages, reconstructed corpus pages and a synthetic list. Treat results on real sites as unverified until you have tried them.
- **Firefox.** The manifest carries a Firefox id and `background.scripts`, but AdShower has never been loaded in Firefox.
- **`! Checksum` verification of the downloaded list** is not implemented: the checksum rules could not be checked against the real list from the development environment, and a wrong guess would reject every real download.

### Manual check before every release (about 3 minutes)

1. Load `extension/` unpacked in a **fresh** Chrome profile.
2. Open a normal website you have never switched on. Click the 🚿 icon. The popup must show the site name and the switch (not an error).
3. Tick **Shower this site**; Chrome asks to allow that site; allow. The page should turn into its ads (or the "no ads" message).
4. Close and reopen the popup: the switch is still on. Untick it: the page returns. In `chrome://extensions` → AdShower → Details → *Site access*, that site should no longer be listed.
5. Repeat step 3 but **deny** the prompt: the switch must end up off.
6. Open `chrome://version`, click the icon: the popup explains it cannot run there.
7. **Overlap case** (not testable headlessly): switch on `www.<site>` alone, then `<site>` with *Include subdomains*, then switch `<site>` off. In *Site access*, `www.<site>` must still be listed and still work. If it vanished, Chrome removed the nested grant; please report it.
8. In the popup, press **Copy diagnostics** and paste somewhere: the report must appear (clipboard from the popup is unverified in real Chrome).

### Layout

```
extension/   the extension itself (this folder is what you load / publish)
             popup.*, options.* (sites + filters editor), content.js (the work), background.js (lists, permissions)
tests/       harness, fixtures, test modules
scripts/     build.py (check / package), check.py, screenshots.py
docs/        screenshots
```

## Credits and licenses

- AdShower is released under the [MIT License](LICENSE).
- **EasyList** (<https://easylist.to>) is © the EasyList authors, dual-licensed under **CC BY-SA 3.0** and **GPL v3**. AdShower downloads it at run time and does not bundle it. Thank you to the volunteers who maintain it.
