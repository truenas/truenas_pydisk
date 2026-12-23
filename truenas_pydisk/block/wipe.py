from __future__ import annotations

from collections.abc import Iterable
import errno
import os

from truenas_pydisk.block.rawio import device_size, write_at
from truenas_pydisk.gpt.read import read_gpt
from truenas_pydisk.gpt.types import GptPartition

__all__ = (
    "PARTITION_WIPE_SIZE",
    "WIPE_CHUNK_SIZE",
    "WIPE_REGION_SIZE",
    "wipe_partitions",
    "wipe_quick",
    "zero_ends",
    "zero_range",
)

WIPE_CHUNK_SIZE = 1024 * 1024
WIPE_REGION_SIZE = 32 * WIPE_CHUNK_SIZE
# libblkid looks for signatures up to 4 MiB after the start of a partition (the last LUKS2 secondary header) and up
# to 3087 sectors before the end (Promise RAID). ZFS labels 2 and 3 are in the last 1 MiB. 8 MiB at each end of a
# partition covers all of them.
PARTITION_WIPE_SIZE = 8 * 1024 * 1024


def zero_range(fd: int, start: int, end: int) -> None:
    chunk = bytes(WIPE_CHUNK_SIZE)
    for offset in range(start, end, WIPE_CHUNK_SIZE):
        write_at(fd, chunk[: end - offset], offset)


def zero_ends(fd: int, start: int, end: int, size: int) -> None:
    """Write zeros to the first and the last `size` bytes of the range from `start` to `end`."""
    zero_range(fd, start, min(end, start + size))
    zero_range(fd, max(start, end - size), end)


def wipe_partitions(fd: int, block_size: int, partitions: Iterable[GptPartition]) -> None:
    """Write zeros to the first and the last 8 MiB of each partition.

    After `write_gpt` with a new table, call this with the partitions of the new table and then call
    `reread_partitions`. Then blkid and udev find no signatures of old file systems or old pools in the new
    partitions. Do not call this for a partition that has data to keep.
    """
    for partition in partitions:
        zero_ends(fd, partition.first_lba * block_size, (partition.last_lba + 1) * block_size, PARTITION_WIPE_SIZE)
    os.fsync(fd)


def wipe_quick(fd: int, block_size: int) -> None:
    """Write zeros to the first and the last 32 MiB of the device, and to the first and the last 8 MiB of each
    partition in its GPT.

    This removes the partition tables, the ZFS labels and the signatures that blkid finds at the start or the end
    of the device or of a partition.
    """
    size = device_size(fd)
    if size == 0:
        raise OSError(errno.ENOSPC, "The device has a size of 0 bytes")

    table = read_gpt(fd, block_size)
    zero_ends(fd, 0, size, WIPE_REGION_SIZE)
    wipe_partitions(fd, block_size, table.partitions if table is not None else ())
