from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from truenas_pydisk.block import open_disk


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
