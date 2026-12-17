from __future__ import annotations

import dataclasses

import pytest

from truenas_pydisk.block import BlockGeometry
from truenas_pydisk.constants import (
    BIOS_BOOT_PARTITION_GUID,
    EFI_SYSTEM_PARTITION_GUID,
    LEGACY_BIOS_BOOTABLE_ATTRIBUTE,
    ZFS_LINUX_PARTITION_GUID,
)
from truenas_pydisk.gpt import boot_disk_table, data_disk_table, data_partition_size, grow_partition

MIB = 1024**2
GIB = 1024**3
TIB = 1024**4


def geometry(size: int, logical: int, physical: int) -> BlockGeometry:
    return BlockGeometry(size_bytes=size, logical_block_size=logical, physical_block_size=physical)


@pytest.mark.parametrize(
    "size,expected",
    (
        (100 * GIB, 99 * GIB),
        (30 * 10**12 // 4096 * 4096, (30 * 10**12 // 4096 * 4096 - 2 * GIB) // MIB * MIB),
    ),
)
def test_data_partition_size(size: int, expected: int) -> None:
    assert data_partition_size(geometry(size, 4096, 4096)) == expected


@pytest.mark.parametrize(
    "disk_geometry,size,partition,usable",
    (
        (geometry(10 * GIB, 512, 512), None, (2048, 20762623), (34, 20971486)),
        (geometry(10 * GIB, 4096, 4096), None, (256, 2595327), (6, 2621434)),
        (geometry(4 * TIB, 512, 4096), None, (2048, 8585742335), (34, 8589934558)),
        (geometry(100 * MIB, 4096, 4096), None, (128, 25471), (6, 25594)),
        pytest.param(geometry(GIB, 512, 512), (2097152 - 69) * 512, (36, 2097118), (34, 2097118), id="512n-replace"),
        pytest.param(geometry(GIB, 4096, 4096), (262144 - 13) * 4096, (8, 262138), (6, 262138), id="4kn-replace"),
        pytest.param(
            geometry(GIB, 512, 16384), (2097152 - 69) * 512, (36, 2097118), (34, 2097118), id="16k-physical-replace"
        ),
    ),
)
def test_data_disk_table(
    disk_geometry: BlockGeometry, size: int | None, partition: tuple[int, int], usable: tuple[int, int]
) -> None:
    table = data_disk_table(disk_geometry, size)
    (data,) = table.partitions
    assert (data.first_lba, data.last_lba) == partition
    assert (table.first_usable_lba, table.last_usable_lba) == usable
    assert (data.number, data.type_guid, data.name) == (1, ZFS_LINUX_PARTITION_GUID, "")


@pytest.mark.parametrize("size,error", ((GIB, "too small"), (1000, "multiple"), (0, "multiple")))
def test_data_disk_table_errors(size: int, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        data_disk_table(geometry(GIB, 512, 512), size)


@pytest.mark.parametrize(
    "disk_geometry,size,partitions",
    (
        (geometry(10 * GIB, 512, 512), None, ((2048, 4095), (4096, 1052671), (1052672, 20971486))),
        (geometry(10 * GIB, 512, 4096), None, ((2048, 4095), (4096, 1052671), (1052672, 20971486))),
        (geometry(10 * GIB, 4096, 4096), None, ((256, 511), (512, 131583), (131584, 2621434))),
        (geometry(10 * GIB, 65536, 65536), None, ((16, 31), (32, 8223), (8224, 163837))),
        pytest.param(
            geometry(16 * GIB, 512, 512),
            (33554398 - 1050664 + 1) * 512,
            ((40, 2087), (2088, 1050663), (1050664, 33554398)),
            id="512n-4k-aligned-mirror",
        ),
        pytest.param(
            geometry(10 * GIB, 512, 16384),
            (20971486 - 1050664 + 1) * 512,
            ((40, 2087), (2088, 1050663), (1050664, 20971486)),
            id="16k-physical-4k-aligned-mirror",
        ),
    ),
)
def test_boot_disk_table(
    disk_geometry: BlockGeometry, size: int | None, partitions: tuple[tuple[int, int], ...]
) -> None:
    table = boot_disk_table(disk_geometry, size)
    assert tuple((p.first_lba, p.last_lba) for p in table.partitions) == partitions
    assert tuple((p.number, p.type_guid, p.attributes, p.name) for p in table.partitions) == (
        (1, BIOS_BOOT_PARTITION_GUID, LEGACY_BIOS_BOOTABLE_ATTRIBUTE, ""),
        (2, EFI_SYSTEM_PARTITION_GUID, 0, ""),
        (3, ZFS_LINUX_PARTITION_GUID, 0, ""),
    )


@pytest.mark.parametrize("disk_size,size,error", ((512 * MIB, None, "too small"), (GIB, 1000, "multiple")))
def test_boot_disk_table_errors(disk_size: int, size: int | None, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        boot_disk_table(geometry(disk_size, 512, 512), size)


SMALL_BOOT = geometry(10 * GIB, 512, 4096)
LARGE_BOOT = geometry(20 * GIB, 512, 4096)


def test_grow_partition() -> None:
    table = boot_disk_table(SMALL_BOOT, 4 * GIB)
    grown = grow_partition(LARGE_BOOT, table, 3)
    last_usable_lba = LARGE_BOOT.logical_blocks - 34
    assert (grown.first_usable_lba, grown.last_usable_lba) == (34, last_usable_lba)
    assert grown.partitions == (
        *table.partitions[:2],
        dataclasses.replace(table.partitions[2], last_lba=last_usable_lba),
    )
    sized = grow_partition(LARGE_BOOT, table, 3, 8 * GIB).partitions[2]
    assert sized.last_lba == table.partitions[2].first_lba + 8 * GIB // 512 - 1


@pytest.mark.parametrize("number,size", ((4, None), (3, 2 * GIB), (3, 4 * GIB + 1)))
def test_grow_partition_errors(number: int, size: int | None) -> None:
    with pytest.raises(ValueError):
        grow_partition(LARGE_BOOT, boot_disk_table(SMALL_BOOT, 4 * GIB), number, size)
