from __future__ import annotations

import os
import zlib

from truenas_pydisk.block.rawio import device_size
from truenas_pydisk.gpt.ondisk import ENTRY_STRUCT, unpack_entry, unpack_header
from truenas_pydisk.gpt.types import GptPartition, GptTable

__all__ = ("MAX_ENTRIES_SIZE", "read_gpt")

# This limit stops a damaged header from making read_gpt read a very large entries array.
MAX_ENTRIES_SIZE = 1024 * 1024


def read_gpt(fd: int, block_size: int) -> GptTable | None:
    """Return the primary GPT of the device, or `None` if the device has no valid primary GPT.

    The header and the partitions must pass the same checks that the kernel does. Open the device read-only.
    When a device that was opened for writing is closed, udev removes and adds again the by-partuuid links of the
    device, also if nothing was written.
    """
    last_lba = device_size(fd) // block_size - 1
    header = unpack_header(os.pread(fd, block_size, block_size))
    if header is None or header.current_lba != 1:
        return None
    if not header.first_usable_lba <= header.last_usable_lba <= last_lba:
        return None

    entries_size = header.entry_count * ENTRY_STRUCT.size
    entries_offset = header.entries_lba * block_size
    if entries_size > MAX_ENTRIES_SIZE or entries_offset + entries_size > (last_lba + 1) * block_size:
        return None
    entries = os.pread(fd, entries_size, entries_offset)
    if len(entries) != entries_size or zlib.crc32(entries) != header.entries_crc32:
        return None

    partitions: list[GptPartition] = []
    for index in range(header.entry_count):
        partition = unpack_entry(index + 1, entries, index * ENTRY_STRUCT.size)
        if partition is not None and partition.first_lba <= partition.last_lba <= last_lba:
            partitions.append(partition)

    return GptTable(
        disk_guid=header.disk_guid,
        first_usable_lba=header.first_usable_lba,
        last_usable_lba=header.last_usable_lba,
        partitions=tuple(partitions),
    )
