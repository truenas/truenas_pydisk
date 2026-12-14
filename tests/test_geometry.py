from __future__ import annotations

import pytest

from truenas_pydisk.block import BlockGeometry

GIB = 1024**3


@pytest.mark.parametrize(
    "size,logical,physical",
    (
        (GIB, 1000, 1000),
        (GIB, 256, 512),
        (GIB, 128 * 1024, 128 * 1024),
        (GIB, 512, 0),
        (GIB, 512, 1000),
        (GIB, 4096, 512),
        (GIB + 512, 4096, 4096),
        (-4096, 4096, 4096),
    ),
)
def test_geometry_errors(size: int, logical: int, physical: int) -> None:
    with pytest.raises(ValueError):
        BlockGeometry(size_bytes=size, logical_block_size=logical, physical_block_size=physical)


def test_logical_blocks() -> None:
    assert BlockGeometry(size_bytes=GIB, logical_block_size=4096, physical_block_size=4096).logical_blocks == 262144
