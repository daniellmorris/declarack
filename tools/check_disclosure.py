"""Scan proposed Git changes and pull request text without printing matches."""

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

GITLEAKS_IMAGE = (
    "ghcr.io/gitleaks/gitleaks@"
    "sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"
)


def commit_range(event):
    pull = event.get("pull_request")
    if pull:
        base, head = pull["base"]["sha"], pull["head"]["sha"]
    else:
        base, head = event["before"], event["after"]
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (base, head)):
        raise ValueError("Invalid commit range")
    return (head,) if base == "0" * 40 else (f"{base}..{head}",)


def write_scan_input(event, scan_input):
    pull = event.get("pull_request")
    if pull:
        for field in ("title", "body"):
            scan_input.write((pull.get(field) or "").encode() + b"\n")
        scan_input.flush()

    # Scan each commit, including temporary additions later removed in the PR.
    # Exclude deleted lines so removing a disclosure can pass this check.
    revisions = commit_range(event)
    subprocess.run(
        ["git", "log", "--format=%B", *revisions],
        stdout=scan_input,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    with tempfile.TemporaryFile() as patch:
        subprocess.run(
            [
                "git",
                "log",
                "--format=",
                "--patch",
                "--full-history",
                "--diff-merges=separate",
                "--text",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--no-color",
                *revisions,
            ],
            stdout=patch,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        patch.seek(0)
        for line in patch:
            if line.startswith(b"+") and line != b"+++ /dev/null\n":
                scan_input.write(line[1:])


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    blocklist = [
        value.strip().encode().lower()
        for value in os.environ.get("DECLARACK_PRIVATE_BLOCKLIST", "").splitlines()
        if value.strip()
    ]
    if not blocklist:
        raise SystemExit("The private identifier blocklist is missing or empty.")

    with tempfile.TemporaryFile() as scan_input:
        write_scan_input(event, scan_input)
        scan_input.seek(0)
        private_match = any(
            any(value in line.lower() for value in blocklist) for line in scan_input
        )
        scan_input.seek(0)
        result = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-i",
                "--network=none",
                GITLEAKS_IMAGE,
                "stdin",
                "--redact=100",
                "--ignore-gitleaks-allow",
                "--exit-code=42",
            ],
            stdin=scan_input,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    if private_match:
        print("A private identifier matched in the proposed commits or PR text.")
    if result.returncode == 42:
        print("A potential credential matched in the proposed commits or PR text.")
    elif result.returncode:
        print("The credential scanner could not complete.")
    if private_match or result.returncode:
        raise SystemExit(1)
    print("Credential and private identifier checks passed.")


if __name__ == "__main__":
    main()
