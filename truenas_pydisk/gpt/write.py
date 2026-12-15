from __future__ import annotations

import dataclasses
import os
import uuid
import zlib

from truenas_pydisk.block.geometry import BlockGeometry
from truenas_pydisk.block.rawio import device_size, write_at
from truenas_pydisk.gpt.ondisk import (
    BOOT_CODE_SIZE,
    ENTRY_COUNT,
    UNUSED_TYPE_GUID,
    GptHeader,
    entries_blocks,
    pack_entries,
    pack_header,
    pack_pmbr,
)
from truenas_pydisk.gpt.types import GptPartition, GptTable

__all__ = ("MAX_ATTRIBUTES", "MAX_NAME_BYTES", "check_guid", "check_partition", "check_table", "write_gpt")

MAX_NAME_BYTES = 72
MAX_ATTRIBUTES = 2**64 - 1


def check_guid(value: object, description: str) -> None:
    """Raise `ValueError` if `value` is not a GUID in the form that `str(uuid.UUID(...))` gives."""
    try:
        valid = isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(f"{description} {value!r} is not a lowercase GUID string")


def check_partition(table: GptTable, partition: GptPartition) -> None:
    """Raise `ValueError` if `partition` cannot be written as it is in `table`."""
    number = partition.number
    if not 1 <= number <= ENTRY_COUNT:
        raise ValueError(f"The partition number {number} is not in 1-{ENTRY_COUNT}")
    check_guid(partition.type_guid, f"The type GUID of partition {number}")
    check_guid(partition.unique_guid, f"The unique GUID of partition {number}")
    if partition.type_guid == UNUSED_TYPE_GUID:
        raise ValueError(f"Partition {number} has the type GUID of an unused entry")
    if not table.first_usable_lba <= partition.first_lba <= partition.last_lba <= table.last_usable_lba:
        raise ValueError(f"Partition {number} is not in the usable range")
    if "\x00" in partition.name or len(partition.name.encode("utf-16-le")) > MAX_NAME_BYTES:
        raise ValueError(f"The name of partition {number} has a NUL character or is too long")
    if not 0 <= partition.attributes <= MAX_ATTRIBUTES:
        raise ValueError(f"The attributes of partition {number} are not a 64-bit value")


def check_table(geometry: BlockGeometry, table: GptTable) -> None:
    """Raise `ValueError` if `table` is not a valid GPT for a device with `geometry`."""
    check_guid(table.disk_guid, "The disk GUID")
    lowest = 2 + entries_blocks(geometry.logical_block_size)
    highest = geometry.logical_blocks - 2 - entries_blocks(geometry.logical_block_size)
    if not lowest <= table.first_usable_lba <= table.last_usable_lba <= highest:
        raise ValueError(
            f"The usable range {table.first_usable_lba}-{table.last_usable_lba} is not in {lowest}-{highest}"
        )

    numbers = [partition.number for partition in table.partitions]
    if numbers != sorted(set(numbers)):
        raise ValueError(f"The partition numbers {numbers} are not unique and in increasing order")

    previous_last_lba = -1
    for partition in sorted(table.partitions, key=lambda p: p.first_lba):
        check_partition(table, partition)
        if partition.first_lba <= previous_last_lba:
            raise ValueError(f"Partition {partition.number} overlaps with another partition")
        previous_last_lba = partition.last_lba


def write_gpt(fd: int, geometry: BlockGeometry, table: GptTable, *, pmbr_boot: bool = False) -> None:
    """Write the protective MBR, the primary GPT and the backup GPT of `table` to the device.

    With `pmbr_boot`, the partition in the protective MBR has the boot indicator. This is the same as the `pmbr_boot`
    flag of parted. Some BIOS firmware does not boot from a GPT disk without it. The boot code in the first 440 bytes
    of the device does not change, so that a boot loader that is installed there stays. sgdisk also keeps it.

    Raise `ValueError` before anything is written if `table` is not valid or if the device does not have the size
    in `geometry`. The kernel does not see the new table until `reread_partitions` is called.
    """
    check_table(geometry, table)
    if device_size(fd) != geometry.size_bytes:
        raise ValueError(f"The device has {device_size(fd)} bytes and not {geometry.size_bytes}")

    block_size = geometry.logical_block_size
    last_lba = geometry.logical_blocks - 1
    boot_code = os.pread(fd, BOOT_CODE_SIZE, 0)
    entries = pack_entries(table.partitions)
    primary = GptHeader(
        current_lba=1,
        backup_lba=last_lba,
        first_usable_lba=table.first_usable_lba,
        last_usable_lba=table.last_usable_lba,
        disk_guid=table.disk_guid,
        entries_lba=2,
        entry_count=ENTRY_COUNT,
        entries_crc32=zlib.crc32(entries),
    )
    backup = dataclasses.replace(
        primary,
        current_lba=last_lba,
        backup_lba=1,
        entries_lba=last_lba - entries_blocks(block_size),
    )

    padded_entries = entries.ljust(entries_blocks(block_size) * block_size, b"\x00")
    writes = (
        (pack_pmbr(geometry.logical_blocks, block_size, pmbr_boot, boot_code), 0),
        (pack_header(primary, block_size), primary.current_lba * block_size),
        (padded_entries, primary.entries_lba * block_size),
        (padded_entries, backup.entries_lba * block_size),
        (pack_header(backup, block_size), backup.current_lba * block_size),
    )
    for data, offset in writes:
        write_at(fd, data, offset)
    os.fsync(fd)
