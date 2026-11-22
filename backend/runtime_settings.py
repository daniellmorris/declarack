"""Framework-owned runtime paths shared by the host and built-in adapters."""

import tempfile
from pathlib import Path

from backend.compatibility import setting

_DEMO_DIRECTORY = (
    tempfile.TemporaryDirectory() if setting("DECLARACK_MODE") == "demo" else None
)


def data_directory():
    return Path(
        _DEMO_DIRECTORY.name if _DEMO_DIRECTORY else setting("DECLARACK_DATA", "/data")
    ).resolve()
