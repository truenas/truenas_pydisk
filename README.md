# truenas_pydisk

Python library for working with disks on TrueNAS, such as partitioning, wiping and identifying them.

The library uses only the Python standard library and runs only on Linux.

## Layout

| Package | Contents |
|---------|----------|
| `truenas_pydisk.constants` | ioctl numbers and partition type GUIDs |
| `truenas_pydisk.block` | Disk discovery, identity, block sizes, udev data and wipe |
| `truenas_pydisk.gpt` | GPT read and write for data disks and boot disks |
| `truenas_pydisk.scsi` | SG_IO and VPD pages |
| `truenas_pydisk.nvme` | NVMe admin commands |

A package is added when its first module is added.

## Usage

```python
import os

from truenas_pydisk.block import read_geometry, reread_partitions, wipe_partitions, wipe_quick
from truenas_pydisk.gpt import data_disk_table, read_gpt, write_gpt

fd = os.open("/dev/sdb", os.O_RDWR | os.O_EXCL)
try:
    geometry = read_geometry(fd)
    wipe_quick(fd, geometry.logical_block_size)
    table = data_disk_table(geometry)
    write_gpt(fd, geometry, table)
    wipe_partitions(fd, geometry.logical_block_size, table.partitions)
    reread_partitions(fd)
finally:
    os.close(fd)

fd = os.open("/dev/sdb", os.O_RDONLY)
try:
    table = read_gpt(fd, read_geometry(fd).logical_block_size)
finally:
    os.close(fd)
```

## Checks

```sh
ruff check
ruff format --check
mypy
mypy --platform linux
pytest
```

## License

LGPL-3.0-or-later. See `LICENSE`.
