from __future__ import annotations

from collections.abc import Iterator
import contextlib
import fcntl
import os

from truenas_pydisk.constants import BLKRRPART

__all__ = ("device_size", "open_disk", "reread_partitions", "write_at")


def device_size(fd: int) -> int:
    """Return the size in bytes of the block device or file that `fd` refers to."""
    position = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        return os.lseek(fd, 0, os.SEEK_END)
    finally:
        os.lseek(fd, position, os.SEEK_SET)


@contextlib.contextmanager
def open_disk(path: str | os.PathLike[str], flags: int = os.O_RDWR | os.O_EXCL) -> Iterator[int]:
    """Open the disk at `path` with `flags` and give the file descriptor to the `with` block.

    Close the file descriptor when the block ends. With the default flags the open fails with `EBUSY` when the kernel
    or another process holds the disk with an exclusive open.
    """
    fd = os.open(path, flags)
    try:
        yield fd
    finally:
        os.close(fd)


def write_at(fd: int, data: bytes, offset: int) -> None:
    """Write all of `data` at `offset`, or raise `OSError`."""
    written = os.pwrite(fd, data, offset)
    if written != len(data):
        raise OSError(f"Wrote {written} of {len(data)} bytes at offset {offset}")


def reread_partitions(fd: int) -> None:
    """Tell the kernel to read the partition table of the disk again.

    `fd` must refer to a whole disk. Raise `OSError` with `EBUSY` when a partition of the disk is open. Also raise it
    when another process has the disk open with `O_EXCL` and `fd` was not opened with `O_EXCL`. udev creates the
    partition device nodes some time after this returns.
    """
    fcntl.ioctl(fd, BLKRRPART)
