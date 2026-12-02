# Regression corpus

Each folder is one page plus what AdShower must do with it:

```
corpus/<name>/page.html     the page (served at /corpus/<name>/page.html)
corpus/<name>/expected.json {"ads": [selectors that must be SHOWN],
                             "hidden": [selectors that must NOT be shown],
                             "min_ads": n,          badge count at least n
                             "wait_ms": 2500}       optional: how long to wait
corpus/<name>/rules.txt     optional EasyList-syntax rules to install first (e.g. "localhost##.textads")
```

`python tests/run_all.py corpus` checks every folder in normal and gallery mode and at 360 px width
(no sideways scrolling).

## What is in here today — read this

**The pages are RECONSTRUCTIONS, not saved real sites.** They were written to imitate real structures
(Google Publisher Tag slots, AdSense `ins`, Taboola/Outbrain widgets, "Sponsored" product cards,
player ad containers, ads injected late by a script) and to contain traps that must stay hidden
(newsletter box, class names such as `loading`/`shadow-card`/`badge`, a `sponsored` class on a wrapper that holds
real content). They guard against regressions; they do not prove anything about real websites.

## Adding a real page

1. In Chrome: *Save as → Webpage, HTML only* (or copy the page's HTML from DevTools).
2. Put it in `corpus/<name>/page.html`. Remove personal data, and only commit pages you may redistribute.
3. Open it through the test server, switch AdShower on, and write `expected.json` from what you can SEE on the
   real page (which boxes are ads, which are not). Do not copy what AdShower currently outputs.
