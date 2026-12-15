from __future__ import annotations

from collections.abc import Callable
import dataclasses
import gzip
import os
from pathlib import Path
import uuid
import zlib

import pytest

from truenas_pydisk.block import BlockGeometry
from truenas_pydisk.constants import BIOS_BOOT_PARTITION_GUID, EFI_SYSTEM_PARTITION_GUID, ZFS_LINUX_PARTITION_GUID
from truenas_pydisk.gpt import (
    GptPartition,
    GptTable,
    boot_disk_table,
    check_table,
    data_disk_table,
    grow_partition,
    read_gpt,
    write_gpt,
)
from truenas_pydisk.gpt.ondisk import (
    BOOT_CODE_SIZE,
    BOOT_INDICATOR,
    ENTRIES_SIZE,
    ENTRY_STRUCT,
    HEADER_STRUCT,
    PMBR_ENTRY_OFFSET,
    PMBR_ENTRY_STRUCT,
    GptHeader,
    entries_blocks,
    pack_entries,
    pack_header,
    unpack_entry,
    unpack_header,
)

GIB = 1024**3
GOLDEN = Path(__file__).parent / "golden"
GEOMETRIES = tuple(
    BlockGeometry(size_bytes=10 * GIB, logical_block_size=logical, physical_block_size=physical)
    for logical, physical in ((512, 512), (512, 4096), (4096, 4096), (32768, 32768), (65536, 65536))
)
SMALL_GEOMETRY = BlockGeometry(size_bytes=GIB, logical_block_size=512, physical_block_size=512)
GEOMETRY_4096 = BlockGeometry(size_bytes=GIB, logical_block_size=4096, physical_block_size=4096)
GEOMETRY_65536 = BlockGeometry(size_bytes=GIB, logical_block_size=65536, physical_block_size=65536)
BOOT_TABLE = GptTable(
    disk_guid=str(uuid.UUID(int=1)),
    first_usable_lba=34,
    last_usable_lba=SMALL_GEOMETRY.logical_blocks - 34,
    partitions=(
        GptPartition(
            number=1,
            type_guid=BIOS_BOOT_PARTITION_GUID,
            unique_guid=str(uuid.UUID(int=2)),
            first_lba=4096,
            last_lba=6143,
            attributes=1 << 2,
        ),
        GptPartition(
            number=2,
            type_guid=EFI_SYSTEM_PARTITION_GUID,
            unique_guid=str(uuid.UUID(int=3)),
            first_lba=6144,
            last_lba=1054719,
            name="EFI",
        ),
        GptPartition(
            number=3,
            type_guid=ZFS_LINUX_PARTITION_GUID,
            unique_guid=str(uuid.UUID(int=4)),
            first_lba=1054720,
            last_lba=SMALL_GEOMETRY.logical_blocks - 34,
            name="boot-pool",
        ),
    ),
)


def fixed_data_table(geometry: BlockGeometry) -> GptTable:
    table = data_disk_table(geometry)
    partition = dataclasses.replace(table.partitions[0], unique_guid=str(uuid.UUID(int=2)))
    return dataclasses.replace(table, disk_guid=str(uuid.UUID(int=1)), partitions=(partition,))


GOLDEN_CASES = (
    ("boot_512", SMALL_GEOMETRY, BOOT_TABLE),
    ("data_4096", GEOMETRY_4096, fixed_data_table(GEOMETRY_4096)),
    ("data_65536", GEOMETRY_65536, fixed_data_table(GEOMETRY_65536)),
)


def gpt_regions(fd: int, geometry: BlockGeometry) -> bytes:
    """Return the blocks from the protective MBR to the primary entries and from the backup entries to the end."""
    block_size = geometry.logical_block_size
    blocks = 1 + entries_blocks(block_size)
    head = os.pread(fd, (1 + blocks) * block_size, 0)
    tail = os.pread(fd, blocks * block_size, (geometry.logical_blocks - blocks) * block_size)
    return head + tail


def primary_header(fd: int, block_size: int) -> GptHeader:
    header = unpack_header(os.pread(fd, block_size, block_size))
    assert header is not None
    return header


@pytest.mark.parametrize("layout", (data_disk_table, boot_disk_table))
@pytest.mark.parametrize("geometry", GEOMETRIES)
def test_layout_round_trip(
    disk: Callable[[int], int], geometry: BlockGeometry, layout: Callable[[BlockGeometry], GptTable]
) -> None:
    fd = disk(geometry.size_bytes)
    table = layout(geometry)
    write_gpt(fd, geometry, table)
    assert read_gpt(fd, geometry.logical_block_size) == table
    assert os.fstat(fd).st_size == geometry.size_bytes


def test_grow_partition_round_trip(disk: Callable[[int], int]) -> None:
    small = GEOMETRIES[1]
    large = dataclasses.replace(small, size_bytes=2 * small.size_bytes)
    fd = disk(small.size_bytes)
    write_gpt(fd, small, boot_disk_table(small, 4 * GIB))
    os.ftruncate(fd, large.size_bytes)
    table = read_gpt(fd, small.logical_block_size)
    assert table is not None
    grown = grow_partition(large, table, 3)
    write_gpt(fd, large, grown)
    assert read_gpt(fd, large.logical_block_size) == grown
    assert primary_header(fd, large.logical_block_size).backup_lba == large.logical_blocks - 1


def test_boot_table_round_trip(disk: Callable[[int], int]) -> None:
    fd = disk(SMALL_GEOMETRY.size_bytes)
    write_gpt(fd, SMALL_GEOMETRY, BOOT_TABLE)
    assert read_gpt(fd, SMALL_GEOMETRY.logical_block_size) == BOOT_TABLE


@pytest.mark.parametrize("name,geometry,table", GOLDEN_CASES)
def test_golden_bytes(disk: Callable[[int], int], name: str, geometry: BlockGeometry, table: GptTable) -> None:
    """Compare the written bytes with files that this library wrote. For `boot_512`, sgdisk writes the same
    headers and entries for the same table."""
    fd = disk(geometry.size_bytes)
    write_gpt(fd, geometry, table)
    assert gpt_regions(fd, geometry) == gzip.decompress((GOLDEN / f"{name}.bin.gz").read_bytes())


@pytest.mark.parametrize("geometry", GEOMETRIES)
def test_backup_header_and_entries(disk: Callable[[int], int], geometry: BlockGeometry) -> None:
    fd = disk(geometry.size_bytes)
    write_gpt(fd, geometry, data_disk_table(geometry))
    block_size = geometry.logical_block_size
    last_lba = geometry.logical_blocks - 1

    primary = primary_header(fd, block_size)
    backup = unpack_header(os.pread(fd, block_size, last_lba * block_size))
    assert backup is not None
    assert backup == dataclasses.replace(
        primary, current_lba=last_lba, backup_lba=1, entries_lba=last_lba - entries_blocks(block_size)
    )
    for header in (primary, backup):
        entries = os.pread(fd, ENTRIES_SIZE, header.entries_lba * block_size)
        assert zlib.crc32(entries) == header.entries_crc32


@pytest.mark.parametrize("pmbr_boot,indicator", ((False, 0), (True, BOOT_INDICATOR)))
@pytest.mark.parametrize("geometry", GEOMETRIES)
def test_protective_mbr(disk: Callable[[int], int], geometry: BlockGeometry, pmbr_boot: bool, indicator: int) -> None:
    fd = disk(geometry.size_bytes)
    write_gpt(fd, geometry, data_disk_table(geometry), pmbr_boot=pmbr_boot)
    entry = PMBR_ENTRY_STRUCT.unpack_from(os.pread(fd, 512, 0), PMBR_ENTRY_OFFSET)
    assert entry == (indicator, b"\x00\x02\x00", 0xEE, b"\xff\xff\xff", 1, geometry.logical_blocks - 1)


def test_write_gpt_keeps_boot_code(disk: Callable[[int], int]) -> None:
    small = GEOMETRIES[1]
    large = dataclasses.replace(small, size_bytes=2 * small.size_bytes)
    boot_code = bytes(range(1, 221)) * 2
    fd = disk(small.size_bytes)
    write_gpt(fd, small, boot_disk_table(small, 4 * GIB))
    os.pwrite(fd, boot_code, 0)
    os.ftruncate(fd, large.size_bytes)
    table = read_gpt(fd, small.logical_block_size)
    assert table is not None
    write_gpt(fd, large, grow_partition(large, table, 3), pmbr_boot=True)
    sector = os.pread(fd, 512, 0)
    assert sector[:BOOT_CODE_SIZE] == boot_code
    entry = PMBR_ENTRY_STRUCT.unpack_from(sector, PMBR_ENTRY_OFFSET)
    assert entry == (BOOT_INDICATOR, b"\x00\x02\x00", 0xEE, b"\xff\xff\xff", 1, large.logical_blocks - 1)


def test_read_gpt_without_gpt(disk: Callable[[int], int]) -> None:
    assert read_gpt(disk(GIB), 512) is None


@pytest.mark.parametrize(
    "change",
    (
        {"entries_crc32": 0},
        {"current_lba": 5},
        {"last_usable_lba": 2**40},
        {"entry_count": 2**20},
        {"entries_lba": 2**40},
    ),
)
def test_read_gpt_rejects_header(disk: Callable[[int], int], change: dict[str, int]) -> None:
    fd = disk(GIB)
    write_gpt(fd, SMALL_GEOMETRY, BOOT_TABLE)
    header = dataclasses.replace(primary_header(fd, 512), **change)  # type: ignore[arg-type]
    os.pwrite(fd, pack_header(header, 512), 512)
    assert read_gpt(fd, 512) is None


def test_read_gpt_rejects_header_crc32(disk: Callable[[int], int]) -> None:
    fd = disk(GIB)
    write_gpt(fd, SMALL_GEOMETRY, BOOT_TABLE)
    header = bytearray(os.pread(fd, 512, 512))
    header[HEADER_STRUCT.size // 2] ^= 0xFF
    os.pwrite(fd, header, 512)
    assert read_gpt(fd, 512) is None


def test_read_gpt_skips_partition_past_the_end(disk: Callable[[int], int]) -> None:
    fd = disk(GIB)
    write_gpt(fd, SMALL_GEOMETRY, BOOT_TABLE)
    outside = dataclasses.replace(BOOT_TABLE.partitions[0], number=4, first_lba=1, last_lba=2**40)
    entries = pack_entries(BOOT_TABLE.partitions + (outside,))
    os.pwrite(fd, entries, 2 * 512)
    header = dataclasses.replace(primary_header(fd, 512), entries_crc32=zlib.crc32(entries))
    os.pwrite(fd, pack_header(header, 512), 512)
    assert read_gpt(fd, 512) == BOOT_TABLE


def test_unpack_entry_name_ends_at_nul() -> None:
    name = "boot-pool".encode("utf-16-le") + b"\x00\x00" + b"\x00\xdc"
    entry = ENTRY_STRUCT.pack(uuid.UUID(ZFS_LINUX_PARTITION_GUID).bytes_le, bytes(16), 34, 100, 0, name)
    partition = unpack_entry(1, entry, 0)
    assert partition is not None and partition.name == "boot-pool"


def replace_partition(target: int, /, **change: object) -> dict[str, object]:
    partitions = tuple(
        dataclasses.replace(p, **change) if p.number == target else p  # type: ignore[arg-type]
        for p in BOOT_TABLE.partitions
    )
    return {"partitions": partitions}


@pytest.mark.parametrize(
    "change,error",
    (
        ({"disk_guid": ZFS_LINUX_PARTITION_GUID.upper()}, "disk GUID"),
        ({"disk_guid": "not-a-guid"}, "disk GUID"),
        ({"disk_guid": uuid.UUID(int=1)}, "disk GUID"),
        ({"last_usable_lba": SMALL_GEOMETRY.logical_blocks}, "usable range"),
        ({"partitions": BOOT_TABLE.partitions[::-1]}, "increasing order"),
        ({"partitions": BOOT_TABLE.partitions + BOOT_TABLE.partitions[:1]}, "increasing order"),
        (replace_partition(1, number=0), "not in 1-128"),
        (replace_partition(3, number=129), "not in 1-128"),
        (replace_partition(1, type_guid=str(uuid.UUID(int=0))), "unused entry"),
        (replace_partition(1, unique_guid="X"), "unique GUID"),
        (replace_partition(1, first_lba=10), "usable range"),
        (replace_partition(2, first_lba=6143), "overlaps"),
        (replace_partition(2, name="x" * 37), "name"),
        (replace_partition(2, name="a\x00b"), "name"),
        (replace_partition(1, attributes=-1), "attributes"),
        (replace_partition(1, attributes=2**64), "attributes"),
    ),
)
def test_check_table_errors(change: dict[str, object], error: str) -> None:
    with pytest.raises(ValueError, match=error):
        check_table(SMALL_GEOMETRY, dataclasses.replace(BOOT_TABLE, **change))  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "geometry,table",
    (
        (SMALL_GEOMETRY, dataclasses.replace(BOOT_TABLE, disk_guid="not-a-guid")),
        (dataclasses.replace(SMALL_GEOMETRY, size_bytes=2 * GIB), BOOT_TABLE),
    ),
)
def test_write_gpt_writes_nothing_when_invalid(
    disk: Callable[[int], int], geometry: BlockGeometry, table: GptTable
) -> None:
    fd = disk(GIB)
    with pytest.raises(ValueError):
        write_gpt(fd, geometry, table)
    assert os.pread(fd, 64 * 512, 0) == bytes(64 * 512)
