"""Isolated Git fetch and bounded archive extraction for deployment sources."""

import io
import os
import re
import shlex
import subprocess
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from backend.configuration_types import read_credential
from backend.credentials import read_secret
from backend.errors import ConfigError, OperationError


def definition(body, profiles):
    url = body.get("git_url", "")
    ref = body.get("ref") or "HEAD"
    automatic = body.get("auto_deploy", False)
    if type(automatic) is not bool:
        raise OperationError("Automatic deployment must be enabled or disabled.")
    if automatic:
        if (
            not isinstance(ref, str)
            or ref == "HEAD"
            or re.fullmatch(r"[0-9a-fA-F]{40,64}", ref)
            or (ref.startswith("refs/") and not ref.startswith("refs/heads/"))
        ):
            raise OperationError(
                "Choose an explicit branch to enable automatic deployment."
            )
        ref = ref if ref.startswith("refs/heads/") else "refs/heads/" + ref
    path = body.get("git_path") or "compose.yaml"
    credential = body.get("credential") or ""
    if (
        not isinstance(url, str)
        or len(url) > 2048
        or any(c.isspace() for c in url)
        or "\0" in url
    ):
        raise OperationError("Enter an HTTPS or ssh:// Git repository URL.")
    try:
        parsed = urlsplit(url)
        parsed.port
    except ValueError as error:
        raise OperationError(
            "Enter a valid Git repository hostname and port."
        ) from error
    if (
        parsed.scheme not in ("https", "ssh")
        or not parsed.hostname
        or not parsed.path
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (parsed.scheme == "https" and parsed.username)
    ):
        raise OperationError(
            "Use an HTTPS or ssh:// Git URL without embedded passwords, query strings or fragments."
        )
    if parsed.scheme == "ssh" and (
        not parsed.username
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", parsed.username)
    ):
        raise OperationError(
            "SSH Git URLs require an explicit user, for example ssh://git@host/team/repo.git."
        )
    if (
        not isinstance(ref, str)
        or len(ref) > 240
        or ref.startswith("-")
        or ref.endswith(".")
        or any(
            not part or part.startswith(".") or part.endswith(".lock")
            for part in ref.split("/")
        )
        or ".." in ref
        or "@{" in ref
        or re.search(r"[\x00-\x20\x7f~^:?*\[\\]", ref)
    ):
        raise OperationError(
            "Enter HEAD, a branch, tag, full refs/heads/... or refs/tags/... ref, or commit ID."
        )
    if (
        not isinstance(path, str)
        or not path
        or len(path) > 512
        or "\0" in path
        or "\\" in path
        or Path(path).is_absolute()
        or ".." in Path(path).parts
    ):
        raise OperationError(
            "Use a relative Compose file path within the Git repository."
        )
    if not isinstance(credential, str) or (credential and credential not in profiles):
        raise OperationError("Choose a Git credential ID configured on this target.")
    if credential:
        profile = profiles[credential]
        if profile["host"].lower() != parsed.netloc.split("@")[-1].lower():
            raise OperationError(
                "The Git credential hostname does not match this repository."
            )
        if (
            parsed.scheme == "ssh"
            and profile.get("user")
            and profile["user"] != parsed.username
        ):
            raise OperationError("Git SSH username must match the selected credential.")
        if ("identity_file" in profile) != (parsed.scheme == "ssh"):
            raise OperationError(
                "The Git credential does not match the repository transport."
            )
    return {
        "type": "git",
        "git_url": url,
        "ref": ref,
        "git_path": path,
        "credential": credential,
        **({"auto_deploy": True} if automatic else {}),
    }


def source_identity(source):
    """Compare deployment inputs without branch tracking policy or observed state."""
    values = {
        key: value
        for key, value in source.items()
        if key not in ("auto_deploy", "commit")
    }
    if isinstance(values.get("ref"), str):
        values["ref"] = values["ref"].removeprefix("refs/heads/")
    return values


def run(args, directory, env):
    with tempfile.TemporaryFile() as output:
        try:
            result = subprocess.run(
                [
                    "git",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "-c",
                    "init.templateDir=",
                    "-c",
                    "http.followRedirects=false",
                    *args,
                ],
                cwd=directory,
                env=env,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=90,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise OperationError("Git source retrieval timed out.", 504) from error
        except OSError as error:
            raise OperationError("Git is unavailable in this runtime.", 502) from error
        if result.returncode:
            raise OperationError(
                "Git could not retrieve this repository/ref. Check the URL, credentials and ref; no source was deployed.",
                502,
            )
        output.seek(0)
        data = output.read(64 * 1024 * 1024 + 1)
        if len(data) > 64 * 1024 * 1024:
            raise OperationError("Git source exceeds the 64 MiB limit.")
        return data


@contextmanager
def session(source, profiles):
    source = definition(source, profiles)
    with tempfile.TemporaryDirectory(prefix="declarack-git-") as temporary:
        root = Path(temporary)
        repo = root / "repo"
        repo.mkdir()
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(root),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "https:ssh",
            "GIT_LFS_SKIP_SMUDGE": "1",
        }
        profile = profiles.get(source["credential"])
        if profile:
            if "identity_file" in profile:
                for key in ("identity_file", "known_hosts_file"):
                    if not Path(profile[key]).is_file():
                        raise OperationError(
                            "Mount the configured Git SSH identity and known hosts files.",
                            409,
                        )
                env["GIT_SSH_COMMAND"] = shlex.join(
                    [
                        "ssh",
                        "-F",
                        "/dev/null",
                        "-o",
                        "BatchMode=yes",
                        "-o",
                        "StrictHostKeyChecking=yes",
                        "-o",
                        "IdentitiesOnly=yes",
                        "-o",
                        "GlobalKnownHostsFile=/dev/null",
                        "-o",
                        "UserKnownHostsFile=" + profile["known_hosts_file"],
                        "-i",
                        profile["identity_file"],
                    ]
                )
            else:
                try:
                    token = (
                        read_secret(profile["token_source"])
                        if "token_source" in profile
                        else read_credential(profile["token_file"])
                    )
                except (ConfigError, OSError) as error:
                    raise OperationError(
                        "Could not read the configured Git token file.", 409
                    ) from error
                helper = root / "askpass"
                helper.write_text(
                    '#!/bin/sh\ncase "$1" in *Username*) printf "%s" "$DECLARACK_GIT_USER" ;; *) printf "%s" "$DECLARACK_GIT_TOKEN" ;; esac\n'
                )
                helper.chmod(0o700)
                env.update(
                    GIT_ASKPASS=str(helper),
                    DECLARACK_GIT_USER=profile["username"],
                    DECLARACK_GIT_TOKEN=token,
                )
        elif urlsplit(source["git_url"]).scheme == "ssh":
            raise OperationError(
                "SSH Git sources require an explicit target credential with known hosts.",
                409,
            )
        yield source, repo, env


def branch_head(source, profiles):
    with session(source, profiles) as (source, repo, env):
        if not source.get("auto_deploy"):
            raise OperationError("Automatic deployment requires a tracked branch.")
        output = run(
            ["ls-remote", "--exit-code", "--heads", source["git_url"], source["ref"]],
            repo,
            env,
        )
        digest, separator, ref = output.decode().strip().partition("\t")
        if (
            not separator
            or ref != source["ref"]
            or not re.fullmatch("[0-9a-f]{40,64}", digest)
        ):
            raise OperationError("Git did not return the configured branch.", 502)
        return digest


def checkout(source, profiles, destination):
    with session(source, profiles) as (source, repo, env):
        run(["init", "--quiet"], repo, env)
        run(
            [
                "fetch",
                "--quiet",
                "--depth=1",
                "--no-tags",
                "--no-recurse-submodules",
                source["git_url"],
                source["ref"],
            ],
            repo,
            env,
        )
        sha = run(["rev-parse", "FETCH_HEAD^{commit}"], repo, env).decode().strip()
        if not re.fullmatch("[0-9a-f]{40,64}", sha):
            raise OperationError("Git returned an invalid commit ID.", 502)
        archive = run(["archive", "--format=tar", sha], repo, env)
        total = 0
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
            for index, member in enumerate(tar):
                total += member.size
                relative = Path(member.name)
                if (
                    relative.is_absolute()
                    or ".." in relative.parts
                    or total > 64 * 1024 * 1024
                    or index >= 5000
                ):
                    raise OperationError(
                        "Git source exceeds extraction limits or contains an invalid path."
                    )
                if member.isdir():
                    continue
                if not member.isfile():
                    raise OperationError(
                        "Git sources must contain regular files and directories; symlinks and submodules are unsupported."
                    )
                path = destination / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as stream, path.open("wb") as output:
                    output.write(stream.read())
        path = destination / source["git_path"]
        if not path.is_file():
            raise OperationError(
                "The selected Compose file is missing from this Git revision.", 409
            )
        return path, sha


def cached_checkout(source, profiles, directory):
    """Store a commit at a stable path for Compose file and bind references."""
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".checkout-", dir=directory) as staging:
        stage = Path(staging)
        tree = stage / "source"
        tree.mkdir()
        path, commit = checkout(source, profiles, tree)
        destination = directory / commit
        if not destination.exists():
            tree.rename(destination)
        return destination / path.relative_to(tree), commit
