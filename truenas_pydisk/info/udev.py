from __future__ import annotations

from collections.abc import Mapping

__all__ = (
    "SERIAL_KEYS",
    "UDEV_DATA",
    "clean",
    "lunid_from_wwn",
    "parse_udev_data",
    "read_udev_properties",
    "serial_from_udev",
    "udev_fallback_identity",
)

UDEV_DATA = "/run/udev/data"
# scsi_id sets ID_SCSI_SERIAL from VPD page 0x80. ID_SERIAL_SHORT is the serial from ata_id or usb_id, or the VPD page
# 0x83 name from scsi_id. ID_SERIAL is the vendor and model with the serial, or only the model when there is no serial.
SERIAL_KEYS = ("ID_SCSI_SERIAL", "ID_SERIAL_SHORT", "ID_SERIAL")


def parse_udev_data(data: bytes) -> dict[str, str]:
    """Return the properties in a udev database file.

    A property that is not valid UTF-8 is left out, because pyudev cannot decode it either.
    """
    properties = {}
    for line in data.splitlines():
        if line.startswith(b"E:"):
            key, _, value = line[2:].partition(b"=")
            try:
                properties[key.decode()] = value.decode()
            except UnicodeDecodeError:
                pass
    return properties


def read_udev_properties(name: str) -> dict[str, str]:
    """Return the properties that udev recorded for the block device `name`, or an empty dict when it has none."""
    try:
        with open(f"/sys/class/block/{name}/dev") as f:
            number = f.read().strip()
        with open(f"{UDEV_DATA}/b{number}", "rb") as f:
            return parse_udev_data(f.read())
    except OSError:
        return {}


def clean(value: str | None) -> str | None:
    return value.strip() or None if value is not None else None


def serial_from_udev(properties: Mapping[str, str]) -> str | None:
    """Return the serial of the disk as udev found it, or `None`."""
    for key in SERIAL_KEYS:
        if (serial := clean(properties.get(key))) is not None:
            return serial
    return None


def lunid_from_wwn(wwn: str | None) -> str | None:
    """Return the ID_WWN of udev as a lunid, without the 0x or eui. prefix."""
    if (lunid := clean(wwn)) is None:
        return None
    return lunid.removeprefix("0x").removeprefix("eui.") or None


def udev_fallback_identity(properties: Mapping[str, str]) -> tuple[str | None, str | None]:
    """Return the serial and the lunid that udev found for a disk that has no serial in sysfs.

    ID_SERIAL is not used, because for a disk without a serial it is the model, which all disks of that model have. The
    serial of a USB bridge is the same for all LUNs behind it. Only the first LUN gets it, so that the slots of a card
    reader do not become one disk.
    """
    if (instance := clean(properties.get("ID_INSTANCE"))) and instance != "0:0":
        return None, None
    serial = None
    for key in SERIAL_KEYS[:2]:
        if serial := clean(properties.get(key)):
            break
    return serial, lunid_from_wwn(properties.get("ID_WWN"))
