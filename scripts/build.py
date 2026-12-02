#!/usr/bin/env python3
"""Build helpers.

    python scripts/build.py check      # static checks (manifest, locales, syntax)
    python scripts/build.py package    # dist/adshower-<version>.zip, ready for the Web Store

Also imported by the tests (make_test_build).
"""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"


def manifest():
    return json.loads((EXT / "manifest.json").read_text())


TEST_HOOK = """  const wanted = new URLSearchParams(location.search).get('tab');
  if (wanted) { window.__adshowerTest = true; chrome.tabs.get(Number(wanted), cb); return; }"""


def make_test_build(dest, grant_hosts=True):
    """A copy of the extension for automated tests.

    - The popup gets a `?tab=<id>` hook (tests open popup.html in a normal tab and point it at
      another tab). The shipped popup.js has no such code.
    - grant_hosts=True: Chrome shows a permission prompt for optional host permissions and automation
      cannot click it, so the copy lists them as ordinary host permissions (the prompt is the only
      difference). grant_hosts=False leaves the manifest EXACTLY as shipped (first-use smoke tests).
    """
    dest = Path(dest)
    shutil.copytree(EXT, dest)
    popup = (dest / "popup.js").read_text()
    marker = "// @test-hook:tab"
    assert marker in popup, "popup.js lost its test-hook marker"
    start = popup.index(marker)
    end = popup.index("\n", start)
    (dest / "popup.js").write_text(popup[:end] + "\n" + TEST_HOOK + popup[end:])
    if grant_hosts:
        m = json.loads((dest / "manifest.json").read_text())
        extra = m.pop("optional_host_permissions", [])
        m["host_permissions"] = sorted(set(m.get("host_permissions", []) + extra))
        (dest / "manifest.json").write_text(json.dumps(m, indent=2))
    return dest


def package():
    m = manifest()
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    target = out / f"adshower-{m['version']}.zip"
    if target.exists():
        target.unlink()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(EXT.rglob("*")):
            if f.is_file() and f.name not in {".DS_Store", "Thumbs.db"}:
                z.write(f, f.relative_to(EXT).as_posix())
    print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size} bytes)")
    return target


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "package":
        package()
    elif cmd == "check":
        import check
        sys.exit(check.main())
    else:
        print(__doc__)
        sys.exit(2)
