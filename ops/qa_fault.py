"""One registered QA-only failure switch for the classroom exercise."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
from uuid import uuid4

from ops.discord_reports import FAULT_ID

MARKER = "invalid-round"
INVALID_ROUND = "00000000-0000-4000-8000-000000000001"


@contextmanager
def locked(directory: Path):
    fd = os.open(directory / "lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield directory / MARKER


def marker_id(path: Path) -> str | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            value = source.read(33).decode("ascii")
    except FileNotFoundError:
        return None
    if not FAULT_ID.fullmatch(value):
        raise ValueError("Invalid QA fault marker.")
    return value


def inject(directory: Path) -> str:
    with locked(directory) as path:
        value = uuid4().hex
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
        with os.fdopen(fd, "w") as marker:
            os.fchmod(marker.fileno(), 0o640)
            marker.write(value)
        return value


def restore(directory: Path, expected: str) -> None:
    with locked(directory) as path:
        if marker_id(path) != expected:
            raise ValueError("QA fault marker changed since the failed test.")
        path.unlink()
