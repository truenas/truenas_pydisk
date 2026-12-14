from __future__ import annotations

import uuid

from truenas_pydisk.block.geometry import BlockGeometry
from truenas_pydisk.constants import ZFS_LINUX_PARTITION_GUID
from truenas_pydisk.gpt.ondisk import entries_blocks
from truenas_pydisk.gpt.types import GptPartition, GptTable

__all__ = (
    "ALIGNMENT_BYTES",
    "MAX_END_RESERVE_BYTES",
    "align_down",
    "align_up",
    "data_disk_table",
    "data_partition_size",
)

ALIGNMENT_BYTES = 1024 * 1024
MAX_END_RESERVE_BYTES = 2 * 1024 * 1024 * 1024


def align_up(value: int, alignment: int) -> int:
    return -(-value // alignment) * alignment


def align_down(value: int, alignment: int) -> int:
    return value // alignment * alignment


def data_partition_size(geometry: BlockGeometry) -> int:
    """Return the size in bytes of a data partition when no size is requested.

    The partition leaves 1% of the disk, and at most 2 GiB, unused at the end, so that a slightly smaller disk can
    replace this disk. The size is a multiple of 1 MiB.
    """
    reserve = min(MAX_END_RESERVE_BYTES, geometry.size_bytes // 100)
    return align_down(geometry.size_bytes - reserve, ALIGNMENT_BYTES)


def data_disk_table(geometry: BlockGeometry, size_bytes: int | None = None) -> GptTable:
    """Return a table with one ZFS partition for a data disk.

    The partition has `size_bytes`, or `data_partition_size(geometry)` when no size is given. It starts on a 1 MiB
    boundary. If it does not fit with that alignment, it starts on the largest smaller power of two boundary that
    fits, down to the physical block size. A disk that replaces a disk that an old TrueNAS system partitioned needs
    this, because those systems used the whole disk for the partition.
    """
    if size_bytes is None:
        size_bytes = data_partition_size(geometry)
    block_size = geometry.logical_block_size
    if size_bytes <= 0 or size_bytes % block_size:
        raise ValueError(f"The partition size {size_bytes} is not a positive multiple of {block_size}")

    first_usable_lba = 2 + entries_blocks(block_size)
    last_usable_lba = geometry.logical_blocks - 2 - entries_blocks(block_size)
    alignment = max(ALIGNMENT_BYTES, geometry.physical_block_size)
    while alignment >= geometry.physical_block_size:
        first_lba = align_up(first_usable_lba, alignment // block_size)
        last_lba = first_lba + size_bytes // block_size - 1
        if last_lba <= last_usable_lba:
            partition = GptPartition(
                number=1,
                type_guid=ZFS_LINUX_PARTITION_GUID,
                unique_guid=str(uuid.uuid4()),
                first_lba=first_lba,
                last_lba=last_lba,
            )
            return GptTable(
                disk_guid=str(uuid.uuid4()),
                first_usable_lba=first_usable_lba,
                last_usable_lba=last_usable_lba,
                partitions=(partition,),
            )
        alignment //= 2

    raise ValueError(f"The disk is too small for a data partition of {size_bytes} bytes")
