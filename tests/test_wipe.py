from __future__ import annotations

from collections.abc import Callable
import errno
import os
import shutil
import subprocess

import pytest

from truenas_pydisk.block import BlockGeometry, wipe_partitions, wipe_quick
from truenas_pydisk.block.wipe import PARTITION_WIPE_SIZE, WIPE_REGION_SIZE
from truenas_pydisk.gpt import boot_disk_table, data_disk_table, read_gpt, write_gpt

MIB = 1024 * 1024
GIB = 1024 * MIB
VMFS_VOLUME_MAGIC = b"\x0d\xd0\x01\xc0"
# Signatures that libblkid finds in a partition. The offset is from the start of the partition, or from the end
# when it is negative. The partition in the tests has a size that is a multiple of 64 KiB, so the Linux RAID 0.90
# superblock is 64 KiB before the end.
SIGNATURES = (
    ("VMFS_volume_member", MIB, VMFS_VOLUME_MAGIC),
    ("VMFS", 2 * MIB, b"\x5e\xf1\xab\x2f"),
    ("crypto_LUKS", 4 * MIB, b"SKUL\xba\xbe"),
    ("linux_raid_member", -64 * 1024, b"\xfc\x4e\x2b\xa9"),
    ("promise_fasttrack_raid_member", -3087 * 512, b"Promise Technology, Inc."),
)
BOOT_GEOMETRY = BlockGeometry(size_bytes=10 * GIB, logical_block_size=512, physical_block_size=4096)
BOOT_TABLE = boot_disk_table(BOOT_GEOMETRY, 4 * GIB)
ZFS_START = BOOT_TABLE.partitions[2].first_lba * 512
ZFS_END = (BOOT_TABLE.partitions[2].last_lba + 1) * 512
needs_blkid = pytest.mark.skipif(shutil.which("blkid") is None, reason="needs blkid from util-linux")


def fill(fd: int, start: int, size: int) -> None:
    for offset in range(start, start + size, MIB):
        os.pwrite(fd, b"\xab" * min(MIB, start + size - offset), offset)


def blkid_type(fd: int, start: int, end: int) -> str:
    """Return the type of the signature that blkid finds from `start` to `end`, or an empty string."""
    command = ["blkid", "-p", "-o", "value", "-s", "TYPE", "-O", str(start), "-S", str(end - start), f"/dev/fd/{fd}"]
    return subprocess.run(command, pass_fds=(fd,), capture_output=True, text=True).stdout.strip()


def stale_disk(disk: Callable[[int], int], offset: int, magic: bytes) -> tuple[int, int]:
    """Put `magic` at `offset` in the ZFS partition of `BOOT_TABLE`, as an old file system left it, and then write
    `BOOT_TABLE`. Return the file descriptor and the position of `magic`."""
    fd = disk(BOOT_GEOMETRY.size_bytes)
    position = (ZFS_START if offset >= 0 else ZFS_END) + offset
    os.pwrite(fd, magic, position)
    fill(fd, ZFS_START + PARTITION_WIPE_SIZE, MIB)
    write_gpt(fd, BOOT_GEOMETRY, BOOT_TABLE)
    return fd, position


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


@pytest.mark.parametrize("name,offset,magic", SIGNATURES)
def test_wipe_partitions(disk: Callable[[int], int], name: str, offset: int, magic: bytes) -> None:
    fd, position = stale_disk(disk, offset, magic)
    wipe_partitions(fd, 512, BOOT_TABLE.partitions)
    assert os.pread(fd, len(magic), position) == bytes(len(magic))
    assert os.pread(fd, MIB, ZFS_START + PARTITION_WIPE_SIZE) == b"\xab" * MIB
    assert read_gpt(fd, 512) == BOOT_TABLE


@needs_blkid
@pytest.mark.parametrize("name,offset,magic", SIGNATURES)
def test_wipe_partitions_blkid(disk: Callable[[int], int], name: str, offset: int, magic: bytes) -> None:
    """blkid finds the old signature in the new partition before the wipe and finds nothing after it."""
    fd, _ = stale_disk(disk, offset, magic)
    assert blkid_type(fd, ZFS_START, ZFS_END) == name
    wipe_partitions(fd, 512, BOOT_TABLE.partitions)
    assert blkid_type(fd, ZFS_START, ZFS_END) == ""


@needs_blkid
def test_wipe_quick_blkid(disk: Callable[[int], int]) -> None:
    """The middleware disk wipe test does the same check with a VMFS signature at 1 MiB of the disk."""
    fd = disk(GIB)
    os.pwrite(fd, VMFS_VOLUME_MAGIC, MIB)
    assert blkid_type(fd, 0, GIB) == "VMFS_volume_member"
    wipe_quick(fd, 512)
    assert blkid_type(fd, 0, GIB) == ""
