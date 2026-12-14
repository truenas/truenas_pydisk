from __future__ import annotations

import os

__all__ = ("device_size", "write_at")


def device_size(fd: int) -> int:
    """Return the size in bytes of the block device or file that `fd` refers to."""
    position = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        return os.lseek(fd, 0, os.SEEK_END)
    finally:
        os.lseek(fd, position, os.SEEK_SET)


def write_at(fd: int, data: bytes, offset: int) -> None:
    """Write all of `data` at `offset`, or raise `OSError`."""
    written = os.pwrite(fd, data, offset)
    if written != len(data):
        raise OSError(f"Wrote {written} of {len(data)} bytes at offset {offset}")
