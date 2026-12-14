from __future__ import annotations

import pytest

from truenas_pydisk.block import BlockGeometry
from truenas_pydisk.constants import ZFS_LINUX_PARTITION_GUID
from truenas_pydisk.gpt import data_disk_table, data_partition_size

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
