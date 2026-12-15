from __future__ import annotations

import ctypes
import errno
import fcntl
import os
from pathlib import Path

import pytest

from truenas_pydisk.block import open_disk
from truenas_pydisk.block.rawio import BlkpgIoctlArg, BlkpgPartition


def test_open_disk_closes_fd_after_error(tmp_path: Path) -> None:
    path = tmp_path / "disk"
    path.write_bytes(bytes(4096))
    with pytest.raises(RuntimeError):
        with open_disk(path) as fd:
            os.pwrite(fd, b"\xab", 0)
            raise RuntimeError
    with pytest.raises(OSError) as error:
        os.fstat(fd)
    assert error.value.errno == errno.EBADF
    assert path.read_bytes()[0] == 0xAB


def test_blkpg_structures_have_the_kernel_sizes() -> None:
    assert ctypes.sizeof(BlkpgPartition) == 152
    assert ctypes.sizeof(BlkpgIoctlArg) == 24


@pytest.mark.parametrize(
    "flags,lock,locked",
    (
        (os.O_RDWR | os.O_EXCL, True, True),
        (os.O_WRONLY, True, True),
        (os.O_RDONLY, True, False),
        (os.O_RDWR, False, False),
    ),
)
def test_open_disk_lock(tmp_path: Path, flags: int, lock: bool, locked: bool) -> None:
    path = tmp_path / "disk"
    path.write_bytes(bytes(4096))
    other = os.open(path, os.O_RDONLY)
    try:
        with open_disk(path, flags, lock=lock):
            try:
                fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
                shared = True
            except BlockingIOError:
                shared = False
        assert shared is not locked
        fcntl.flock(other, fcntl.LOCK_SH | fcntl.LOCK_NB)
    finally:
        os.close(other)
