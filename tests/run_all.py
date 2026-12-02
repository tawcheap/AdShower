"""Run the whole suite (or chosen modules) in one browser session.

    python tests/run_all.py                 # everything
    python tests/run_all.py shadow picker   # only these modules

Environment:
    CHROME_PATH   use this Chrome/Chromium binary instead of Playwright's bundled Chromium
    ADSHOWER_EXT  test an already-prepared extension folder instead of a generated test build
"""
import asyncio
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import Harness  # noqa: E402

MODULES = ["smoke", "detection", "gallery", "shadow", "lifecycle", "perms", "trust", "narrow", "ancestor", "entity", "differential", "shapes", "fuzz", "diagnostics", "options", "corpus", "subdomains", "review5", "listhygiene", "picker", "easylist", "popup", "perf"]


async def main(selected):
    results = []
    names = [n for n in MODULES if not selected or n in selected]
    mods = {n: importlib.import_module(f"test_{n}") for n in names}
    # Modules flagged REAL run against the extension exactly as shipped, in their own browser.
    for real in (True, False):
        group = [n for n in names if bool(getattr(mods[n], "REAL", False)) == real]
        if not group:
            continue
        async with Harness(real=real) as h:
            for name in group:
                print(f"\n== {name}" + (" (unmodified manifest)" if real else ""))
                await mods[name].run(h)
            results += h.results
    bad = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(bad)}/{len(results)} passed")
    for n in bad:
        print("  FAILED:", n)
    return not bad


if __name__ == "__main__":
    ok = asyncio.run(main(sys.argv[1:]))
    sys.exit(0 if ok else 1)
