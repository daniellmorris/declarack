"""Recoverable publication of logical configuration documents to local files."""

import os
import secrets
import stat
from pathlib import Path

from backend.configuration_loader import configuration_snapshot
from backend.configuration_store import FolderSettings
from backend.errors import OperationError


def recover(source, before, after):
    root = source.path if isinstance(source, FolderSettings) else source.path.parent
    old, new = ({f["path"]: f["yaml"] for f in files} for files in (before, after))
    if set(old) - set(new):
        raise OperationError(
            "Write-back cannot delete source files. Reconcile the file set before activation.",
            409,
        )

    def verify():
        current = {
            f["path"]: f["yaml"] for f in configuration_snapshot(source.path)["files"]
        }
        if set(current) - set(new) or any(
            current.get(name) not in (old.get(name), new.get(name))
            for name in set(new) | set(current)
        ):
            raise OperationError(
                "Write-back stopped: source files contain external edits. Restore each file to its pre-activation or proposed content and retry activation.",
                409,
            )
        return current

    verify()
    for name, content in new.items():
        current = verify()
        if current.get(name) == content:
            continue
        destination = Path(root) / name
        relative = FolderSettings(root, True).new_path(
            name, existing=destination.exists()
        )
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        temporary = ".declarack-writeback-" + secrets.token_hex(8)
        created = False
        try:
            for part in relative.parts[:-1]:
                try:
                    following = os.open(
                        part,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=directory,
                    )
                except FileNotFoundError:
                    parent_owner = os.fstat(directory)
                    os.mkdir(part, 0o700, dir_fd=directory)
                    following = os.open(
                        part,
                        os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                        dir_fd=directory,
                    )
                    if os.geteuid() == 0:
                        os.fchown(following, parent_owner.st_uid, parent_owner.st_gid)
                os.close(directory)
                directory = following
            try:
                owner = os.stat(relative.name, dir_fd=directory, follow_symlinks=False)
            except FileNotFoundError:
                owner = os.fstat(directory)
            mode = stat.S_IMODE(owner.st_mode) if name in current else 0o600
            fd = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                mode,
                dir_fd=directory,
            )
            created = True
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                if os.geteuid() == 0:
                    os.fchown(stream.fileno(), owner.st_uid, owner.st_gid)
                os.fchmod(stream.fileno(), mode)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            verify()
            os.replace(
                temporary, relative.name, src_dir_fd=directory, dst_dir_fd=directory
            )
            created = False
            os.fsync(directory)
        except OSError as error:
            raise OperationError(
                "Could not complete configuration write-back. The previous active database revision is retained; fix mount permissions and retry activation or restart to recover.",
                409,
            ) from error
        finally:
            if created:
                os.unlink(temporary, dir_fd=directory)
            os.close(directory)
    verify()
