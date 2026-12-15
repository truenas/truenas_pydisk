from __future__ import annotations

from collections.abc import Iterator
import contextlib
import ctypes
import fcntl
import os

from truenas_pydisk.constants import BLKPG, BLKPG_DEVNAMELTH, BLKPG_RESIZE_PARTITION, BLKPG_VOLNAMELTH, BLKRRPART

__all__ = (
    "BlkpgIoctlArg",
    "BlkpgPartition",
    "device_size",
    "open_disk",
    "reread_partitions",
    "resize_partition",
    "write_at",
)


class BlkpgPartition(ctypes.Structure):
    """struct blkpg_partition from include/uapi/linux/blkpg.h."""

    _fields_ = (
        ("start", ctypes.c_longlong),
        ("length", ctypes.c_longlong),
        ("pno", ctypes.c_int),
        ("devname", ctypes.c_char * BLKPG_DEVNAMELTH),
        ("volname", ctypes.c_char * BLKPG_VOLNAMELTH),
    )


class BlkpgIoctlArg(ctypes.Structure):
    """struct blkpg_ioctl_arg from include/uapi/linux/blkpg.h."""

    _fields_ = (
        ("op", ctypes.c_int),
        ("flags", ctypes.c_int),
        ("datalen", ctypes.c_int),
        ("data", ctypes.c_void_p),
    )


def device_size(fd: int) -> int:
    """Return the size in bytes of the block device or file that `fd` refers to."""
    position = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        return os.lseek(fd, 0, os.SEEK_END)
    finally:
        os.lseek(fd, position, os.SEEK_SET)


@contextlib.contextmanager
def open_disk(path: str | os.PathLike[str], flags: int = os.O_RDWR | os.O_EXCL, *, lock: bool = True) -> Iterator[int]:
    """Open the disk at `path` with `flags` and give the file descriptor to the `with` block.

    Close the file descriptor when the block ends. With the default flags the open fails with `EBUSY` when the kernel
    or another process holds the disk with an exclusive open.

    With `lock`, when `flags` open the disk for writing, take an exclusive `flock` on the disk as
    https://systemd.io/BLOCK_DEVICE_LOCKING/ describes. udev does not probe a disk while another process holds this
    lock, so udev does not keep a partition open while the caller changes the table and calls `reread_partitions`.
    The lock waits until a probe that is running ends. Give `lock=False` when the caller must not wait, because
    another process can hold the lock for a long time.
    """
    fd = os.open(path, flags)
    try:
        if lock and (flags & os.O_ACCMODE) != os.O_RDONLY:
            fcntl.flock(fd, fcntl.LOCK_EX)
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


def resize_partition(fd: int, number: int, start: int, length: int) -> None:
    """Tell the kernel that partition `number` of the disk has `length` bytes from byte `start`.

    Write the new table with `write_gpt` first. `start` must be the start that the kernel has for the partition. This
    works also when the partition is in use and `reread_partitions` fails with `EBUSY`. `fd` must refer to the whole
    disk. Open the disk without `O_EXCL`, because that open fails when a partition of the disk is in use.
    """
    partition = BlkpgPartition(start=start, length=length, pno=number)
    argument = BlkpgIoctlArg(
        op=BLKPG_RESIZE_PARTITION,
        datalen=ctypes.sizeof(partition),
        data=ctypes.addressof(partition),
    )
    fcntl.ioctl(fd, BLKPG, argument)
