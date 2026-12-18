from __future__ import annotations

from dataclasses import dataclass
import os

from truenas_pydisk.info.identity import read_text
from truenas_pydisk.info.udev import read_udev_properties

__all__ = ("DiskAttributes", "read_attributes", "read_int", "translation")


@dataclass(frozen=True, slots=True, kw_only=True)
class DiskAttributes:
    vendor: str | None
    model: str | None
    revision: str | None
    logical_block_size: int
    physical_block_size: int
    size: int
    """The size of the disk in bytes."""
    rotational: bool
    translation: str | None
    """SATL for an ATA disk behind a SCSI translation layer, SNTL for an NVMe disk with a SCSI name, or `None`."""


def read_int(path: str, default: int) -> int:
    """Return the number in the sysfs file `path`, or `default` when the file has no number."""
    try:
        return int(read_text(path) or "")
    except ValueError:
        return default


def translation(name: str, vendor: str | None, ata_information: bool, udev_ata: bool) -> str | None:
    """Return the translation layer of the disk `name`.

    An ATA disk has the ATA Information VPD page (0x89), or the vendor ATA. The kernel does not read the VPD pages of a
    USB disk, so for a SATA disk in a USB enclosure the only sign is that ata_id could read it through the bridge.
    """
    if ata_information or vendor == "ATA" or udev_ata:
        return "SATL"
    if name.startswith("sd") and vendor == "NVMe":
        return "SNTL"
    return None


def read_attributes(name: str) -> DiskAttributes:
    """Return the attributes of the disk `name` from sysfs and the udev database, without a command to the disk."""
    block = f"/sys/block/{name}"
    vendor = read_text(f"{block}/device/vendor")
    revision = read_text(f"{block}/device/rev")
    if revision is None:
        revision = read_text(f"{block}/device/firmware_rev")
    return DiskAttributes(
        vendor=vendor,
        model=read_text(f"{block}/device/model"),
        revision=revision,
        logical_block_size=read_int(f"{block}/queue/logical_block_size", 512),
        physical_block_size=read_int(f"{block}/queue/physical_block_size", 512),
        # The kernel gives the size in 512-byte units for all block sizes.
        size=read_int(f"{block}/size", 0) * 512,
        rotational=read_text(f"{block}/queue/rotational") == "1",
        translation=translation(
            name,
            vendor,
            os.path.exists(f"{block}/device/vpd_pg89"),
            read_udev_properties(name).get("ID_ATA") == "1",
        ),
    )
