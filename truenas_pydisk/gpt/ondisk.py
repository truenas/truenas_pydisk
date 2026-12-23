from __future__ import annotations

import dataclasses
import struct
import uuid
import zlib

from truenas_pydisk.block.geometry import BlockGeometry
from truenas_pydisk.gpt.types import GptPartition

__all__ = (
    "BOOT_CODE_SIZE",
    "BOOT_INDICATOR",
    "ENTRIES_SIZE",
    "ENTRY_COUNT",
    "ENTRY_STRUCT",
    "GptHeader",
    "HEADER_CRC32_OFFSET",
    "HEADER_STRUCT",
    "MAX_NAME_BYTES",
    "MBR_SIGNATURE",
    "PMBR_ENTRY_OFFSET",
    "PMBR_ENTRY_STRUCT",
    "REVISION",
    "SIGNATURE",
    "UNUSED_TYPE_GUID",
    "entries_blocks",
    "pack_entries",
    "pack_header",
    "pack_pmbr",
    "unpack_entry",
    "unpack_header",
    "usable_range",
)

SIGNATURE = b"EFI PART"
REVISION = 0x00010000
# The header fields are the signature, the revision, the header size, the header CRC32, a reserved field, the
# current LBA, the backup LBA, the first and the last usable LBA, the disk GUID, the LBA of the entries, the entry
# count, the entry size and the CRC32 of the entries.
HEADER_STRUCT = struct.Struct("<8sIIIIQQQQ16sQIII")
HEADER_CRC32_OFFSET = struct.calcsize("<8sII")
MAX_NAME_BYTES = 72
# The entry fields are the type GUID, the unique GUID, the first and the last LBA, the attributes and the name in
# UTF-16LE.
ENTRY_STRUCT = struct.Struct(f"<16s16sQQQ{MAX_NAME_BYTES}s")
ENTRY_COUNT = 128
ENTRIES_SIZE = ENTRY_COUNT * ENTRY_STRUCT.size
UNUSED_TYPE_GUID = str(uuid.UUID(int=0))

# The first 440 bytes of an MBR are boot code. grub-install --target=i386-pc puts its boot code there.
BOOT_CODE_SIZE = 440
# The fields of the protective partition are the boot indicator, the first CHS address, the partition type, the last
# CHS address, the first LBA and the size in LBAs.
PMBR_ENTRY_STRUCT = struct.Struct("<B3sB3sII")
PMBR_ENTRY_OFFSET = 446
MBR_SIGNATURE = b"\x55\xaa"
# The boot indicator of an MBR partition that BIOS firmware can boot from.
BOOT_INDICATOR = 0x80


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class GptHeader:
    current_lba: int
    backup_lba: int
    first_usable_lba: int
    last_usable_lba: int
    disk_guid: str
    entries_lba: int
    entry_count: int
    entries_crc32: int


def entries_blocks(block_size: int) -> int:
    """Return the number of logical blocks that the partition entries array uses."""
    return -(-ENTRIES_SIZE // block_size)


def usable_range(geometry: BlockGeometry) -> tuple[int, int]:
    """Return the first and the last usable LBA of a table that `write_gpt` writes to a device with `geometry`."""
    entries = entries_blocks(geometry.logical_block_size)
    return 2 + entries, geometry.logical_blocks - 2 - entries


def pack_pmbr(logical_blocks: int, block_size: int, boot: bool, boot_code: bytes) -> bytes:
    """Return a protective MBR with one partition of type 0xEE for the whole disk.

    With `boot`, the partition has the boot indicator. The MBR starts with `boot_code`.
    """
    if len(boot_code) > BOOT_CODE_SIZE:
        raise ValueError(f"The boot code has {len(boot_code)} bytes and not {BOOT_CODE_SIZE} or less")
    pmbr = bytearray(block_size)
    pmbr[: len(boot_code)] = boot_code
    size = min(logical_blocks - 1, 0xFFFFFFFF)
    indicator = BOOT_INDICATOR if boot else 0
    PMBR_ENTRY_STRUCT.pack_into(pmbr, PMBR_ENTRY_OFFSET, indicator, b"\x00\x02\x00", 0xEE, b"\xff\xff\xff", 1, size)
    pmbr[510:512] = MBR_SIGNATURE
    return bytes(pmbr)


def pack_header(header: GptHeader, block_size: int) -> bytes:
    """Return `header` with its CRC32, padded to one logical block."""
    fields = (
        header.current_lba,
        header.backup_lba,
        header.first_usable_lba,
        header.last_usable_lba,
        uuid.UUID(header.disk_guid).bytes_le,
        header.entries_lba,
        header.entry_count,
        ENTRY_STRUCT.size,
        header.entries_crc32,
    )
    crc32 = zlib.crc32(HEADER_STRUCT.pack(SIGNATURE, REVISION, HEADER_STRUCT.size, 0, 0, *fields))
    packed = HEADER_STRUCT.pack(SIGNATURE, REVISION, HEADER_STRUCT.size, crc32, 0, *fields)
    return packed.ljust(block_size, b"\x00")


def unpack_header(data: bytes) -> GptHeader | None:
    """Return the header in `data`, or `None` if `data` does not start with a valid GPT header.

    The header is valid if its signature, its size, its CRC32 and its entry size are correct.
    """
    if len(data) < HEADER_STRUCT.size:
        return None

    (
        signature,
        _revision,
        header_size,
        header_crc32,
        _reserved,
        current_lba,
        backup_lba,
        first_usable_lba,
        last_usable_lba,
        disk_guid,
        entries_lba,
        entry_count,
        entry_size,
        entries_crc32,
    ) = HEADER_STRUCT.unpack_from(data)
    if signature != SIGNATURE or not HEADER_STRUCT.size <= header_size <= len(data):
        return None

    unsigned = bytearray(data[:header_size])
    unsigned[HEADER_CRC32_OFFSET : HEADER_CRC32_OFFSET + 4] = bytes(4)
    if zlib.crc32(unsigned) != header_crc32 or entry_size != ENTRY_STRUCT.size:
        return None

    return GptHeader(
        current_lba=current_lba,
        backup_lba=backup_lba,
        first_usable_lba=first_usable_lba,
        last_usable_lba=last_usable_lba,
        disk_guid=str(uuid.UUID(bytes_le=disk_guid)),
        entries_lba=entries_lba,
        entry_count=entry_count,
        entries_crc32=entries_crc32,
    )


def pack_entries(partitions: tuple[GptPartition, ...]) -> bytes:
    """Return the partition entries array with each partition in the slot of its number."""
    entries = bytearray(ENTRIES_SIZE)
    for partition in partitions:
        ENTRY_STRUCT.pack_into(
            entries,
            (partition.number - 1) * ENTRY_STRUCT.size,
            uuid.UUID(partition.type_guid).bytes_le,
            uuid.UUID(partition.unique_guid).bytes_le,
            partition.first_lba,
            partition.last_lba,
            partition.attributes,
            partition.name.encode("utf-16-le"),
        )
    return bytes(entries)


def unpack_entry(number: int, data: bytes, offset: int) -> GptPartition | None:
    """Return the partition in the entry at `offset` in `data`, or `None` if the entry is not used."""
    type_guid, unique_guid, first_lba, last_lba, attributes, name = ENTRY_STRUCT.unpack_from(data, offset)
    if type_guid == bytes(16):
        return None

    return GptPartition(
        number=number,
        type_guid=str(uuid.UUID(bytes_le=type_guid)),
        unique_guid=str(uuid.UUID(bytes_le=unique_guid)),
        first_lba=first_lba,
        last_lba=last_lba,
        attributes=attributes,
        # The name ends at the first NUL character. Bytes after it can be left from an older, longer name.
        name=name.decode("utf-16-le", errors="replace").partition("\x00")[0],
    )
