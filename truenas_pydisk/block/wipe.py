from __future__ import annotations

import errno
import os

from truenas_pydisk.block.rawio import device_size, write_at
from truenas_pydisk.gpt.read import read_gpt

__all__ = ("PARTITION_WIPE_SIZE", "WIPE_CHUNK_SIZE", "WIPE_REGION_SIZE", "wipe_quick", "zero_range")

WIPE_CHUNK_SIZE = 1024 * 1024
WIPE_REGION_SIZE = 32 * WIPE_CHUNK_SIZE
# ZFS keeps labels 2 and 3 in the last 512 KiB of the partition size aligned down to 256 KiB, so the last 1 MiB
# of a partition holds both of them.
PARTITION_WIPE_SIZE = 1024 * 1024


def zero_range(fd: int, start: int, end: int) -> None:
    chunk = bytes(WIPE_CHUNK_SIZE)
    for offset in range(start, end, WIPE_CHUNK_SIZE):
        write_at(fd, chunk[: end - offset], offset)


def wipe_quick(fd: int, block_size: int) -> None:
    """Write zeros to the first and the last 32 MiB of the device, and to the first and the last 1 MiB of each
    partition in its GPT.

    This removes the partition tables, the ZFS labels and most file system labels.
    """
    size = device_size(fd)
    if size == 0:
        raise OSError(errno.ENOSPC, "The device has a size of 0 bytes")

    ranges = [(0, min(size, WIPE_REGION_SIZE)), (max(0, size - WIPE_REGION_SIZE), size)]
    table = read_gpt(fd, block_size)
    for partition in table.partitions if table is not None else ():
        start = partition.first_lba * block_size
        end = (partition.last_lba + 1) * block_size
        ranges.append((start, min(end, start + PARTITION_WIPE_SIZE)))
        ranges.append((max(start, end - PARTITION_WIPE_SIZE), end))

    for start, end in ranges:
        zero_range(fd, start, end)
    os.fsync(fd)
