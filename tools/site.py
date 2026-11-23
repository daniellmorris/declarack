"""Assemble the demo and docs into one static bundle for the existing Astro site."""

import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".site-build"


def main():
    OUTPUT.mkdir(exist_ok=True)
    for name, source in (
        ("demo", ROOT / "frontend/dist-demo"),
        ("docs", ROOT / ".docs-build/site"),
    ):
        if not (source / "index.html").is_file():
            raise SystemExit(f"Build {name} before assembling the website.")
        target = OUTPUT / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
    shutil.copy2(ROOT / "landing/index.html", OUTPUT / "index.html")
    assets = OUTPUT / "assets"
    if assets.exists():
        shutil.rmtree(assets)
    shutil.copytree(ROOT / "landing/assets", assets)
    shutil.copy2(ROOT / "LICENSE", assets / "LICENSE.txt")
    print(json.dumps({"bundle": str(OUTPUT), "paths": ["/declarack/demo/", "/declarack/docs/"]}))


if __name__ == "__main__":
    main()
