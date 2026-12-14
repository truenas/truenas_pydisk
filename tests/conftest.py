from __future__ import annotations

from collections.abc import Callable, Iterator
import os
from pathlib import Path

import pytest


@pytest.fixture
def disk(tmp_path: Path) -> Iterator[Callable[[int], int]]:
    """Give a function that opens a new sparse file of a given size and returns its file descriptor."""
    fds: list[int] = []

    def open_disk(size: int) -> int:
        fd = os.open(tmp_path / f"disk{len(fds)}", os.O_RDWR | os.O_CREAT)
        os.ftruncate(fd, size)
        fds.append(fd)
        return fd

    yield open_disk
    for fd in fds:
        os.close(fd)
