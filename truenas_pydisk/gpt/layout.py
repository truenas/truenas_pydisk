from __future__ import annotations

import dataclasses
import uuid

from truenas_pydisk.block.geometry import BlockGeometry
from truenas_pydisk.constants import (
    BIOS_BOOT_PARTITION_GUID,
    EFI_SYSTEM_PARTITION_GUID,
    LEGACY_BIOS_BOOTABLE_ATTRIBUTE,
    ZFS_LINUX_PARTITION_GUID,
)
from truenas_pydisk.gpt.ondisk import entries_blocks
from truenas_pydisk.gpt.types import GptPartition, GptTable

__all__ = (
    "ALIGNMENT_BYTES",
    "BIOS_BOOT_SIZE_BYTES",
    "EFI_SYSTEM_SIZE_BYTES",
    "MAX_END_RESERVE_BYTES",
    "align_down",
    "align_up",
    "boot_disk_table",
    "data_disk_table",
    "data_partition_size",
    "grow_partition",
    "stacked_table",
    "usable_range",
)

ALIGNMENT_BYTES = 1024 * 1024
BIOS_BOOT_SIZE_BYTES = 1024 * 1024
EFI_SYSTEM_SIZE_BYTES = 512 * 1024 * 1024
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


def usable_range(geometry: BlockGeometry) -> tuple[int, int]:
    """Return the first and the last usable LBA of a table that `write_gpt` writes to a device with `geometry`."""
    entries = entries_blocks(geometry.logical_block_size)
    return 2 + entries, geometry.logical_blocks - 2 - entries


def stacked_table(geometry: BlockGeometry, partitions: tuple[tuple[str, int | None, int], ...]) -> GptTable:
    """Return a table with `partitions` one after the other, from the start of the disk.

    Each item of `partitions` has the type GUID, the size in bytes and the attributes of a partition. A size of `None`
    on the last item makes that partition use the rest of the disk. Each partition starts on a 1 MiB boundary. If the
    partitions do not fit with that alignment, they start on the largest smaller power of two boundary that fits, down
    to the physical block size.
    """
    block_size = geometry.logical_block_size
    for _, size_bytes, _ in partitions:
        if size_bytes is not None and (size_bytes <= 0 or size_bytes % block_size):
            raise ValueError(f"The partition size {size_bytes} is not a positive multiple of {block_size}")

    first_usable_lba, last_usable_lba = usable_range(geometry)
    alignment = max(ALIGNMENT_BYTES, geometry.physical_block_size)
    while alignment >= geometry.physical_block_size:
        placed: list[GptPartition] = []
        next_lba = first_usable_lba
        for number, (type_guid, size_bytes, attributes) in enumerate(partitions, start=1):
            first_lba = align_up(next_lba, alignment // block_size)
            last_lba = last_usable_lba if size_bytes is None else first_lba + size_bytes // block_size - 1
            if not first_lba <= last_lba <= last_usable_lba:
                break
            placed.append(
                GptPartition(
                    number=number,
                    type_guid=type_guid,
                    unique_guid=str(uuid.uuid4()),
                    first_lba=first_lba,
                    last_lba=last_lba,
                    attributes=attributes,
                )
            )
            next_lba = last_lba + 1
        if len(placed) == len(partitions):
            return GptTable(
                disk_guid=str(uuid.uuid4()),
                first_usable_lba=first_usable_lba,
                last_usable_lba=last_usable_lba,
                partitions=tuple(placed),
            )
        alignment //= 2

    raise ValueError("The disk is too small for the partitions")


def data_disk_table(geometry: BlockGeometry, size_bytes: int | None = None) -> GptTable:
    """Return a table with one ZFS partition for a data disk.

    The partition has `size_bytes`, or `data_partition_size(geometry)` when no size is given. The alignment is the
    same as in `stacked_table`. A disk that replaces a disk that an old TrueNAS system partitioned needs the smaller
    alignments, because those systems used the whole disk for the partition.
    """
    if size_bytes is None:
        size_bytes = data_partition_size(geometry)
    return stacked_table(geometry, ((ZFS_LINUX_PARTITION_GUID, size_bytes, 0),))


def boot_disk_table(geometry: BlockGeometry, size_bytes: int | None = None) -> GptTable:
    """Return a table for a boot disk.

    Partition 1 is a 1 MiB BIOS boot partition with the legacy BIOS bootable attribute. Partition 2 is a 512 MiB EFI
    system partition. Partition 3 is the ZFS partition for the boot pool. It has `size_bytes`, or the rest of the disk
    when no size is given. The alignment is the same as in `stacked_table`. Some boot disks that TrueNAS partitioned
    with sgdisk have partitions aligned to 4 KiB. A disk that joins a mirror with such a disk needs the
    smaller alignments to fit a ZFS partition of the same size.
    """
    return stacked_table(
        geometry,
        (
            (BIOS_BOOT_PARTITION_GUID, BIOS_BOOT_SIZE_BYTES, LEGACY_BIOS_BOOTABLE_ATTRIBUTE),
            (EFI_SYSTEM_PARTITION_GUID, EFI_SYSTEM_SIZE_BYTES, 0),
            (ZFS_LINUX_PARTITION_GUID, size_bytes, 0),
        ),
    )


def grow_partition(geometry: BlockGeometry, table: GptTable, number: int, size_bytes: int | None = None) -> GptTable:
    """Return a copy of `table` for a device with `geometry` in which partition `number` has `size_bytes`.

    With no size, the partition ends at the last usable LBA. The usable range is the one for `geometry`, so that
    `write_gpt` puts the backup GPT at the end of a disk that became larger. The start, the GUIDs, the type, the name
    and the attributes of the partition do not change. After `write_gpt`, call `resize_partition` to tell the kernel.
    """
    block_size = geometry.logical_block_size
    if size_bytes is not None and (size_bytes <= 0 or size_bytes % block_size):
        raise ValueError(f"The partition size {size_bytes} is not a positive multiple of {block_size}")

    first_usable_lba, last_usable_lba = usable_range(geometry)
    partitions = list(table.partitions)
    for index, partition in enumerate(partitions):
        if partition.number == number:
            last_lba = last_usable_lba if size_bytes is None else partition.first_lba + size_bytes // block_size - 1
            if last_lba < partition.last_lba:
                raise ValueError(f"Partition {number} cannot become smaller")
            partitions[index] = dataclasses.replace(partition, last_lba=last_lba)
            break
    else:
        raise ValueError(f"The table has no partition {number}")

    return dataclasses.replace(
        table, first_usable_lba=first_usable_lba, last_usable_lba=last_usable_lba, partitions=tuple(partitions)
    )
