"""Update only generated public/declarack in a checked-out personal website.

The caller owns authentication and git push. No application sources are copied.
"""

import argparse
import shutil
import subprocess
from pathlib import Path

FILES = ("demo", "docs", "index.html", "assets")


def publish(bundle, website):
    bundle, website = bundle.resolve(), website.resolve()
    if not (website / ".git").is_dir() or not (website / "astro.config.mjs").is_file():
        raise SystemExit("Expected a checked-out Astro website repository.")
    root = website / "public" / "declarack"
    for path in (website / "public", root):
        if path.is_symlink():
            raise SystemExit("Refusing to publish through a symlink.")
    for name in FILES:
        if not (bundle / name).exists():
            raise SystemExit(f"Missing bundle entry: {name}")
    root.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        source, target = bundle / name, root / name
        if target.is_symlink():
            raise SystemExit("Refusing to replace a symlink.")
        if source.is_dir():
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
    subprocess.run(["git", "add", "--", "public/declarack"], cwd=website, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("website", type=Path)
    args = parser.parse_args()
    publish(args.bundle, args.website)


if __name__ == "__main__":
    main()
