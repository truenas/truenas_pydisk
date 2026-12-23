# truenas_pydisk

Python library for working with disks on TrueNAS, such as partitioning, wiping and identifying them.

The library uses only the Python standard library and runs only on Linux.

## Layout

| Package | Contents |
|---------|----------|
| `truenas_pydisk.constants` | ioctl numbers, SCSI and NVMe command values, and partition type GUIDs |
| `truenas_pydisk.errors` | The error of a failed disk command |
| `truenas_pydisk.block` | Open and lock a disk, block sizes, wipe, and partition re-read and resize in the kernel |
| `truenas_pydisk.gpt` | GPT read and write, and the partition layouts of data disks and boot disks |
| `truenas_pydisk.scsi` | SG_IO, persistent reservations and INQUIRY |
| `truenas_pydisk.nvme` | NVMe passthrough and reservations |
| `truenas_pydisk.info` | Disk identity, rotation rate, temperature and the list of disks from sysfs and the udev database |

A package is added when its first module is added.

## Usage

```python
import os

from truenas_pydisk.block import open_disk, read_geometry, reread_partitions, wipe_partitions, wipe_quick
from truenas_pydisk.gpt import data_disk_table, read_gpt, write_gpt

with open_disk("/dev/sdb") as fd:
    geometry = read_geometry(fd)
    wipe_quick(fd, geometry.logical_block_size)
    table = data_disk_table(geometry)
    write_gpt(fd, geometry, table)
    wipe_partitions(fd, geometry.logical_block_size, table.partitions)
    reread_partitions(fd)

with open_disk("/dev/sdb", os.O_RDONLY) as fd:
    table = read_gpt(fd, read_geometry(fd).logical_block_size)
```

## Checks

```sh
ruff check
ruff format --check
mypy
mypy --platform linux
pytest
```

The tests that use tcm_loop or nvmet run only as root on a system with these kernel modules. The nvmet tests also
need `nvme_core.multipath=N`.

## License

LGPL-3.0-or-later. See `LICENSE`.
