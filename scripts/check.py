#!/usr/bin/env python3
"""Static checks for the extension folder. Run: python scripts/build.py check

Catches the mistakes that are cheap to catch before a browser is involved:
  - manifest sanity (version format, icons, locale, every referenced file exists)
  - every localized string that is used exists in _locales (and none is left unused)
  - every JavaScript file parses
  - shadow-hook.js never modifies the page (this guards against the release blocker of 0.9.0-rc1:
    touching a custom element's attributes inside attachShadow() breaks the element)
  - no remote code, no eval
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
problems = []


def fail(msg):
    problems.append(msg)
    print("FAIL", msg)


def ok(msg):
    print("ok  ", msg)


def main():
    m = json.loads((EXT / "manifest.json").read_text())

    # ---- manifest ----
    if m.get("manifest_version") != 3:
        fail("manifest_version must be 3")
    if not re.fullmatch(r"\d+(\.\d+){0,3}", m.get("version", "")):
        fail(f"bad version {m.get('version')!r}")
    for size, path in m.get("icons", {}).items():
        if not (EXT / path).is_file():
            fail(f"icon {path} missing")
    for path in m.get("action", {}).get("default_icon", {}).values():
        if not (EXT / path).is_file():
            fail(f"action icon {path} missing")
    for key in ("default_popup",):
        p = m.get("action", {}).get(key)
        if p and not (EXT / p).is_file():
            fail(f"{key} {p} missing")
    bg = m.get("background", {}).get("service_worker")
    if bg and not (EXT / bg).is_file():
        fail(f"service worker {bg} missing")
    if "content_scripts" in m:
        fail("static content_scripts found: scripts must only be registered for sites the user switched on")
    broad = [p for p in m.get("host_permissions", []) if p in ("<all_urls>", "http://*/*", "https://*/*", "*://*/*")]
    if broad:
        fail(f"broad host_permissions {broad}: use optional_host_permissions so the install prompt stays small")
    if not m.get("optional_host_permissions"):
        fail("optional_host_permissions missing")
    # The popup reads tab.url. Without "activeTab" (or host access) Chrome leaves tab.url out on a
    # site that has not been granted yet, so the popup would never reach the permission prompt.
    popup_src = (EXT / "popup.js").read_text()
    if re.search(r"\btab\.url\b", popup_src) and "activeTab" not in m.get("permissions", []):
        fail("popup.js reads tab.url but 'activeTab' is missing from permissions "
             "(the popup can't see a site that has not been granted yet; first use would be broken)")
    # Host permissions must be exactly what the downloader needs: every URL it fetches is covered, and
    # no pattern is left over (e.g. all of raw.githubusercontent.com when one folder is enough).
    # NOTE: whether Chrome enforces the PATH part of a host permission is not something this repo has
    # verified; the narrow pattern states the intent and is what a reviewer reads.
    fetched = set(u for u in re.findall(r"'(https://[^']+)'", (EXT / "background.js").read_text())
               if "*" not in u.split("/")[2])   # '*' in the host = a permission pattern, not a URL we fetch
    def rx(pat):
        return re.compile("^" + re.escape(pat).replace(r"\*", ".*") + "$")
    hp = [rx(p) for p in m.get("host_permissions", [])]
    for u in sorted(fetched):
        if not any(r.match(u) for r in hp):
            fail(f"background.js fetches {u} but no host_permission covers it")
    for p in m.get("host_permissions", []):
        if not any(rx(p).match(u) for u in fetched):
            fail(f"host_permission {p} is not needed by any URL background.js fetches")
    if re.search(r"location\.search|URLSearchParams", popup_src):
        fail("popup.js must not read URL parameters: test hooks belong in scripts/build.py (TEST_HOOK)")
    ok("manifest")

    # files the background script registers
    bg_src = (EXT / "background.js").read_text()
    registered = set(re.findall(r"'([\w./-]+\.(?:js|css))'", bg_src))
    for f in sorted(registered):
        if not (EXT / f).is_file():
            fail(f"background.js references {f}, which does not exist")
    ok(f"files referenced by the background script exist ({len(registered)})")

    # ---- locales ----
    msgs = json.loads((EXT / "_locales" / m.get("default_locale", "en") / "messages.json").read_text())
    used = set(re.findall(r"__MSG_(\w+)__", json.dumps(m)))
    for f in EXT.glob("*.js"):
        used |= set(re.findall(r"""(?:i18n|msg)\(\s*['"](\w+)['"]""", f.read_text()))
        used |= set(re.findall(r"""getMessage\(\s*['"](\w+)['"]""", f.read_text()))
    for page in sorted(EXT.glob("*.html")):
        used |= set(re.findall(r'data-i18n="(\w+)"', page.read_text()))
    # computed keys (mode === 'ad' ? 'pickBarAd' : 'pickBarNotAd')
    used |= set(re.findall(r"""['"](pickBar\w+)['"]""", (EXT / "content.js").read_text()))
    for key in sorted(used - set(msgs)):
        fail(f"string {key!r} is used but not in messages.json")
    for key in sorted(set(msgs) - used):
        fail(f"string {key!r} is in messages.json but never used")
    ok(f"strings: {len(used)} used, all defined")

    # ---- JavaScript ----
    for f in sorted(EXT.glob("*.js")):
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        if r.returncode:
            fail(f"{f.name} does not parse:\n{r.stderr}")
    ok("all JavaScript parses")
    for f in sorted(EXT.glob("*.js")):
        src = f.read_text()
        if re.search(r"\beval\s*\(|new Function\s*\(|importScripts\s*\(\s*['\"]https?:", src):
            fail(f"{f.name}: eval / remote code")
        if re.search(r"<script[^>]+src=['\"]https?:", src):
            fail(f"{f.name}: remote script")
    for f in sorted(EXT.glob("*.html")):
        if re.search(r"<script[^>]+src=['\"]https?:", f.read_text()):
            fail(f"{f.name}: remote script")
    ok("no remote code")

    # ---- the page-world hook must never modify the page ----
    hook = re.sub(r"//[^\n]*", "", (EXT / "shadow-hook.js").read_text())
    for bad in ("setAttribute", "removeAttribute", "appendChild", "append(", "innerHTML", "textContent", "classList", "insertBefore", "style."):
        if bad in hook:
            fail(f"shadow-hook.js uses {bad}: it must only dispatch an event (custom elements forbid touching the host)")
    ok("shadow hook only dispatches events")

    # ---- ESLint (real-bug rules; config has no dependencies). CI always runs it; locally only if installed ----
    import shutil
    if shutil.which("eslint"):
        r = subprocess.run(["eslint", "extension"], cwd=ROOT, capture_output=True, text=True)
        if r.returncode:
            fail("eslint:\n" + r.stdout + r.stderr)
        else:
            ok("eslint clean")
    else:
        print("  (skipped) eslint is not installed here; CI runs it")

    print()
    if problems:
        print(f"{len(problems)} problem(s)")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
