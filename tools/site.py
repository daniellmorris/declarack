"""Assemble the demo and docs into one static bundle for the existing Astro site."""

import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / ".site-build"


def add_analytics(output, measurement_id):
    """Instrument only assembled public HTML, never runtime/build sources."""
    if not measurement_id:
        return
    if not re.fullmatch(r"G-[A-Z0-9]+", measurement_id):
        raise SystemExit("GA4_MEASUREMENT_ID must be a GA4 web stream ID (G-…).")
    for page in output.rglob("*.html"):
        script = os.path.relpath(output / "assets/analytics.js", page.parent)
        tag = (
            f'<script defer src="{script}" '
            f'data-measurement-id="{measurement_id}"></script>'
        )
        page.write_text(page.read_text().replace("</head>", tag + "\n</head>"))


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
    add_analytics(OUTPUT, os.environ.get("GA4_MEASUREMENT_ID", "").strip())
    print(json.dumps({"bundle": str(OUTPUT), "paths": ["/declarack/demo/", "/declarack/docs/"]}))


if __name__ == "__main__":
    main()
