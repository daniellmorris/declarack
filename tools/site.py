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
    (OUTPUT / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Declarack</title><style>body{font:18px system-ui;max-width:48rem;'
        'margin:12vh auto;padding:2rem;background:#10141e;color:#edf3f2}'
        'a{color:#8ed5be;margin-right:2rem}p{line-height:1.6}</style>'
        '<main><h1>Declarack</h1><p>Build administration interfaces with configuration. '
        'Manage Docker, Swarm, SSH hosts and HTTP APIs in one place.</p>'
        '<p><a href="demo/">Try the browser demo</a>'
        '<a href="docs/">Read the documentation</a></p></main></html>\n'
    )
    print(json.dumps({"bundle": str(OUTPUT), "paths": ["/declarack/demo/", "/declarack/docs/"]}))


if __name__ == "__main__":
    main()
