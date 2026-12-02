# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/). Versions below 1.0 are release candidates:
**1.0.0 will be tagged after manual testing on real sites and a Chrome Web Store review.**

## [0.9.4 beta] – 2026-11-24

### Added
- **"Include subdomains" in the popup.** A site can now be switched on as "this host" or "this host and all its
  subdomains" (`example.com` + `*.example.com`). One permission prompt covers both; unticking gives the subdomain access
  back. A subdomain already covered by a parent shows which entry covers it. The options list shows `host + *.host`.
- **My filters follow EasyList host rules**: `a.com,b.com##.ad` comma lists, `~a.com` exclusions, and rules for a
  domain now also apply on its subdomains (`localhost##.myad` works on `sub.localhost`).

### Fixed
- CI: `web-ext lint` no longer fails on its 3 Firefox-only warnings (the extension targets Chrome).
- Release workflow: 0.x tags are published as **pre-releases** (not "Latest") and the notes contain only that tag's
  CHANGELOG section.
- A native widget making up most of a *small* page was hidden (ratio test only ran on tiny fixtures).
- "Copy diagnostics" no longer contains the site's host name.
- PRIVACY.md points at the real repository.

- Switching off a site with subdomains no longer asks Chrome to remove `*.host` while a separate ON site (e.g. `www.host`)
  sits under it, because Chrome may drop nested patterns together. The wildcard grant then stays until that site is off
  too. (Tested with a stubbed `permissions.remove`; the real Chrome behaviour is still unverified.)
- Filters: `*##.x` now means "everywhere" like `##.x`; Unicode hostnames (`日本.jp`) are stored in their `xn--` form.

### Could not reproduce
- Three reported false positives (`.adbox2` vs `class="AdBox2"` in standards mode, escaped-space class, `[class~="aa bb"]`)
  do not occur in per-rule, all-rules-together or 40-seed fuzz tests. Regression tests were added anyway.

## [0.9.3 beta] – 2026-11-23

### Added
- **"Why is this shown?"** in the popup: click any visible element and AdShower names the rule or heuristic that
  made its ad visible (your pick, EasyList rule for this site, ad-network markup, class-name guess, EasyList general
  rule, standard ad size, "Sponsored" label). Saves nothing.
- **Copy diagnostics**: a report for bug reports (version, settings, EasyList age, per ad: tag, id, classes, size, reason).
  No page text, no links; copied only when you click.
- **Options page**: sites that are on (switch off gives access back), and a "my filters" editor
  (`site##selector` / `site#@#selector`) with validation by line number, import and export.
- **ESLint** (dependency-free config, real-bug rules) in CI and in `scripts/build.py check`.
- **Fuzz test** over random nested pages (SVG, custom elements, mixed case, escapes) and random rules; checked by
  mutation. 40 seeds pass.
- **Regression corpus** framework (`tests/fixtures/corpus/`) with 7 *reconstructed* pages; real saved pages can be added
  in the same format.

### Fixed
- Outbrain's widget (`class="OUTBRAIN"`) was missed: the built-in ad-network patterns were case-sensitive. Found by the corpus.

### Not done / unverified
- `! Checksum` verification, regional lists, Firefox support (never loaded in Firefox), real-site corpus pages, and the
  first-use popup check in a real Chrome profile (see README). CI workflows have never run on GitHub.

## [0.9.2 beta] – 2026-11-22

### Fixed
- **Rule pruning dropped real matches** (0.9.1 regression): SVG attribute names keep their case
  (`svg[viewBox="…"]` was never shown) and a case flag written without a space (`[a="x"i]`) was read as part of
  the value. Both fixed. A new test runs 41 hand-picked selector shapes (SVG, case, flags, escapes, `:is`/`:not`,
  every attribute operator) against the browser's own matching.
- Large native-ad widgets (more than 60% of the window) were hidden by the "too big" guard. Ad-network markup
  and site rules no longer go through it.
- **Trusted matches no longer reveal a page wrapper.** A class/id such as `taboola-enabled` or `outbrain-page`
  on an element that holds the page (headline/main/article, lots of prose, most of the page's text) is rejected.
  Site-specific EasyList rules stay fully trusted.
- Images/videos in ads keep the size they have without AdShower (0.9.1 forced `height:auto`, turning a cropped
  300×100 banner into 300×300). Proportions are now fixed only for media that would be wider than the window.
- Class/id churn: toggling classes on many elements could count towards a page-wide rescan. States already scanned
  are remembered, and new ones are rescanned a few per pass. Measured on 4,000 rows with 150 class changes per
  100 ms: toggling +462 → +34 ms CPU over 6 s; a brand-new class every time +352 ms (capped).
- Sites whose access was revoked outside AdShower (chrome://extensions) are removed from the ON list.

### Changed
- Minimum Chrome is now **121**; the manifest also lists `background.scripts` and a Firefox extension id
  (an attempt to satisfy `web-ext lint`; **not verified**: the author's environment cannot run it).

## [0.9.1] – 2026-11-21

### Fixed
- **Release blocker: first use.** On a site that had not been granted yet, the popup could not read the tab's
  address (Chrome hides it without access), so it said "can't run on this page" and never reached the permission
  prompt. Added the `activeTab` permission (no install warning), and the popup now says something accurate
  when it still cannot see the tab. *Not verified by hand yet: see README → "Manual check before every release".*
- Overlapping updates could leave a site switched on but not registered (a stale registration run finished last).
  Registration runs are now serialized.
- Native-ad widgets (Taboola/Outbrain style, many links) were never shown; long text ads named explicitly by a
  site rule (`site##.textads`) were hidden. Matches by ad-network markup and by rules for the current site are
  now trusted; guesses from class names (`ad`, `sponsored`) are still sanity-checked.
- Ads wider than the window caused sideways scrolling at phone width (wrapper containing a wide iframe).
- A class change on a parent (`.flag .child` rules) did not reveal the child.
- Entity rules (`google.*##…`) are now supported (without a public-suffix list: one-label or `co.uk`-style tails).
- The permission for a site is now given back when the site is switched off.
- If the permission prompt closes the popup, the choice is already saved and the background finishes the job
  when the permission arrives (including starting the page that is already open).

### Changed
- **Scan cost with rules that cannot be indexed by id/class:** they are reduced to what they require
  and run only if the page can satisfy them (10,000 such rules: +2.5 s → +0.05 s CPU in the test).
  The earlier README claim that cost never depends on list size was too strong and is corrected.
- Host permissions are exactly the two download paths used (was all of `raw.githubusercontent.com`). Whether
  Chrome enforces the path part is not verified; `scripts/check.py` keeps manifest and code in step.
- EasyList is re-downloaded when its own `! Expires` has passed (about 4 days), using ETag / `If-None-Match`
  (an unchanged list is a tiny 304). The alarm checks twice a day, locally.
- The shadow hook marks itself on the patched function, not on `window`. The popup has no test code any more
  (the tests' build adds it) and `popup.html` has a `lang`.

### Added
- Smoke tests that load the manifest exactly as shipped; a differential test of the EasyList index (checked by
  mutation: breaking the index or the pruning makes it fail); tests for each fix above.
- `scripts/check.py` rules: popup reads `tab.url` ⇒ `activeTab` required; host permissions match the downloaded URLs;
  no URL parameters in the shipped popup.
- Pinned `requirements-dev.txt`, release workflow (tag → checks → tests → zip + SHA-256), `SECURITY.md`,
  bug-report template, `web-ext lint` now fails CI on warnings.

### Known limitations
- Still not verified on real websites or with the real EasyList download.
- `! Checksum` verification is not implemented; no regional lists; no options page / filter editor / import-export;
  no "why was this shown?" diagnostics; Chrome-family browsers only.

## [0.9.0] – 2026-11-21

### Fixed
- **Release blocker: web components.** The shadow-DOM hook added an attribute to the host element
  inside `attachShadow()`. Custom elements whose constructor attaches a shadow root (very common)
  were then rejected by the browser: `createElement()` returned an unknown element and parser-created
  elements were never upgraded. The hook now only dispatches an event on the host and never modifies
  it. A regression test and a static check guard against this.
- Shadow roots whose content the page replaces (`innerHTML = …`) kept losing AdShower's styles;
  they now use an adopted stylesheet that survives.
- Turning EasyList off did not remove the ads it had found.
- Permission checks used a `*://` pattern that Chrome does not treat as covered by the `http://`/`https://` grants.
- Picker on cross-origin ad iframes; clicking no longer reaches the advertiser.
- Short wrappers with a class like `sponsored` that hold the page's content are no longer shown.
- Fixed-size ads (e.g. 970 px) no longer cause sideways scrolling in narrow windows.
- "Sponsored" labels reveal the whole card, including plain-text creatives with no image or link.
- Only the popup can start the picker or trigger an update, never a page's content script.
- Update alarm survives browser restarts; failed downloads retry after 30 minutes.
- Gallery mode: no overlaps, no empty cells, no stray scrollbar.

### Changed
- **EasyList is now indexed** by the id/class each rule targets. A scan costs time proportional to
  the page for indexable rules (see 0.9.1 for the rest). On a 24,000-node test page with 10,000 rules the extension added about
  0.5 s of CPU (previously several seconds) and no long freezes.
- EasyList **site-specific rules** (`domain##…`) and **exceptions** (`#@#`) are now supported;
  a page only reads the rules for its own host.
- **Permissions:** install no longer asks for "all websites". Access is requested one site at a time
  when the site is switched on (`optional_host_permissions`).
- The picker is available only on sites that are switched on.
- The page-wide re-scan after load now only happens if the page changed a lot.
- All user-visible text moved to `_locales/` (English only so far).

### Added
- Repository layout with tests (Playwright), build/check scripts, CI workflow, README, PRIVACY, LICENSE.

### Known limitations
- Not yet verified on real websites or with the real EasyList download.
- The permission prompt cannot be exercised by automated tests.
- Chrome-family browsers only.
