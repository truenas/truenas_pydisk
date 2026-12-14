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
