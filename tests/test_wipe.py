from __future__ import annotations

from collections.abc import Callable
import errno
import os

import pytest

from truenas_pydisk.block import BlockGeometry, wipe_quick
from truenas_pydisk.block.wipe import PARTITION_WIPE_SIZE, WIPE_REGION_SIZE
from truenas_pydisk.gpt import data_disk_table, write_gpt

MIB = 1024 * 1024
GIB = 1024 * MIB


def fill(fd: int, start: int, size: int) -> None:
    for offset in range(start, start + size, MIB):
        os.pwrite(fd, b"\xab" * min(MIB, start + size - offset), offset)


def test_wipe_quick(disk: Callable[[int], int]) -> None:
    size = 100 * MIB + 4096
    fd = disk(size)
    fill(fd, 0, size)
    wipe_quick(fd, 512)
    assert os.pread(fd, WIPE_REGION_SIZE, 0) == bytes(WIPE_REGION_SIZE)
    assert os.pread(fd, WIPE_REGION_SIZE, size - WIPE_REGION_SIZE) == bytes(WIPE_REGION_SIZE)
    middle = size - 2 * WIPE_REGION_SIZE
    assert os.pread(fd, middle, WIPE_REGION_SIZE) == b"\xab" * middle
    assert os.fstat(fd).st_size == size


def test_wipe_quick_small_disk(disk: Callable[[int], int]) -> None:
    size = 10 * MIB
    fd = disk(size)
    fill(fd, 0, size)
    wipe_quick(fd, 512)
    assert os.pread(fd, size, 0) == bytes(size)
    assert os.fstat(fd).st_size == size


def test_wipe_quick_partition_labels(disk: Callable[[int], int]) -> None:
    geometry = BlockGeometry(size_bytes=10 * GIB, logical_block_size=512, physical_block_size=4096)
    fd = disk(geometry.size_bytes)
    table = data_disk_table(geometry)
    write_gpt(fd, geometry, table)
    (partition,) = table.partitions
    start = partition.first_lba * 512
    end = (partition.last_lba + 1) * 512
    fill(fd, start + WIPE_REGION_SIZE, MIB)
    fill(fd, end - PARTITION_WIPE_SIZE - MIB, MIB + PARTITION_WIPE_SIZE)

    wipe_quick(fd, 512)
    assert os.pread(fd, PARTITION_WIPE_SIZE, end - PARTITION_WIPE_SIZE) == bytes(PARTITION_WIPE_SIZE)
    assert os.pread(fd, MIB, end - PARTITION_WIPE_SIZE - MIB) == b"\xab" * MIB
    assert os.pread(fd, MIB, start + WIPE_REGION_SIZE) == b"\xab" * MIB


def test_wipe_quick_empty_device(disk: Callable[[int], int]) -> None:
    with pytest.raises(OSError) as error:
        wipe_quick(disk(0), 512)
    assert error.value.errno == errno.ENOSPC
