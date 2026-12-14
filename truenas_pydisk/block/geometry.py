from __future__ import annotations

import dataclasses
import fcntl
import struct

from truenas_pydisk.constants import BLK_MAX_BLOCK_SIZE, BLKGETSIZE64, BLKPBSZGET, BLKSSZGET

__all__ = ("BlockGeometry", "is_power_of_two", "read_geometry")


def is_power_of_two(value: int) -> bool:
    return value > 0 and value & (value - 1) == 0


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class BlockGeometry:
    size_bytes: int
    logical_block_size: int
    physical_block_size: int

    def __post_init__(self) -> None:
        lbs = self.logical_block_size
        if not is_power_of_two(lbs) or not 512 <= lbs <= BLK_MAX_BLOCK_SIZE:
            raise ValueError(f"The logical block size {lbs} is not a power of two in 512-{BLK_MAX_BLOCK_SIZE}")
        if not is_power_of_two(self.physical_block_size) or self.physical_block_size < lbs:
            raise ValueError(
                f"The physical block size {self.physical_block_size} is not a power of two of {lbs} or more"
            )
        if self.size_bytes < 0 or self.size_bytes % lbs:
            raise ValueError(f"The size {self.size_bytes} is not a multiple of {lbs}")

    @property
    def logical_blocks(self) -> int:
        return self.size_bytes // self.logical_block_size


def read_geometry(fd: int) -> BlockGeometry:
    """Return the geometry of the block device that `fd` refers to."""
    (size,) = struct.unpack("@Q", fcntl.ioctl(fd, BLKGETSIZE64, bytes(8)))
    (logical_block_size,) = struct.unpack("@i", fcntl.ioctl(fd, BLKSSZGET, bytes(4)))
    (physical_block_size,) = struct.unpack("@I", fcntl.ioctl(fd, BLKPBSZGET, bytes(4)))
    return BlockGeometry(
        size_bytes=size,
        logical_block_size=logical_block_size,
        physical_block_size=physical_block_size,
    )
