from __future__ import annotations

from collections.abc import Callable
import re
import string

from truenas_pydisk.info.udev import read_udev_properties, udev_fallback_identity
from truenas_pydisk.scsi.inquiry import rotation_rate, valid_rpm

__all__ = (
    "HEX_DIGITS",
    "SERIAL_STRIP",
    "build_identifier",
    "cached_rotation_rate",
    "join_serial_lunid",
    "lunid_from_wwid",
    "read_bytes",
    "read_identity",
    "read_inquiry",
    "read_sysfs_serial",
    "read_text",
    "read_wwid",
    "serial_from_vpd_page",
)

HEX_DIGITS = frozenset(string.hexdigits.lower())
# SPC does not allow control characters and DEL in a serial. The quote and the backslash are allowed, but no real serial
# has them, and they break the JSON that netdata makes from serials without escaping.
SERIAL_STRIP = re.compile(r"[\x00-\x1f\x7f\x22\x5c]")


def read_text(path: str) -> str | None:
    """Return the text of the sysfs file `path` without the spaces at the ends, or `None` when it cannot be read."""
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, ValueError):
        return None


def read_bytes(path: str) -> bytes | None:
    """Return the bytes of the sysfs file `path`, or `None` when it cannot be read."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def serial_from_vpd_page(page: bytes) -> str:
    """Return the serial in the Unit Serial Number VPD page (0x80)."""
    if len(page) < 4:
        return ""
    return SERIAL_STRIP.sub("", page[4 : 4 + page[3]].decode("ascii", errors="ignore")).strip()


def read_sysfs_serial(name: str) -> str | None:
    """Return the serial of the disk `name` from sysfs, or `None` when sysfs has none."""
    serial = read_text(f"/sys/block/{name}/device/serial") or read_text(f"/sys/block/{name}/serial")
    if not serial and (page := read_bytes(f"/sys/block/{name}/device/vpd_pg80")):
        serial = serial_from_vpd_page(page)
    if not serial:
        serial = read_text(f"/sys/block/{name}/uuid")
    return serial or None


def read_wwid(name: str) -> str | None:
    """Return the WWID of the disk `name` from sysfs, or `None` when sysfs has none."""
    return read_text(f"/sys/block/{name}/device/wwid") or read_text(f"/sys/block/{name}/wwid") or None


def lunid_from_wwid(wwid: str | None) -> str | None:
    """Return the lunid of a sysfs WWID, or `None` when the WWID is not an NAA or EUI name.

    The lunid is the WWID in lower case without the naa., 0x or eui. prefix and without spaces. An NAA name is cut to 16
    hex digits, as udev does for ID_WWN.
    """
    if wwid is None:
        return None
    wwid = wwid.strip().lower()
    for prefix in ("naa.", "0x", "eui."):
        if wwid.startswith(prefix):
            break
    else:
        return None
    lunid = wwid.removeprefix(prefix).replace(" ", "")
    if prefix != "eui." and len(lunid) > 16 and set(lunid[:16]) <= HEX_DIGITS:
        lunid = lunid[:16]
    return lunid or None


def read_identity(name: str) -> tuple[str | None, str | None]:
    """Return the serial and the lunid of the disk `name`.

    When sysfs has no serial, which is the case for USB disks, use the serial that udev found. Then use the lunid of
    udev only when sysfs has no lunid.
    """
    serial = read_sysfs_serial(name)
    lunid = lunid_from_wwid(read_wwid(name))
    if serial:
        return serial, lunid
    udev_serial, udev_lunid = udev_fallback_identity(read_udev_properties(name))
    return udev_serial, udev_lunid if lunid is None else lunid


def read_inquiry(device: str) -> tuple[str, str, str]:
    """Return the vendor, product and revision of the SCSI device with the sysfs directory `device`.

    Remove all spaces, also the spaces inside the strings, because the enclosure code compares the strings in this form.
    """
    vendor = read_text(f"{device}/vendor") or ""
    product = read_text(f"{device}/model") or ""
    revision = read_text(f"{device}/rev") or ""
    return vendor.replace(" ", ""), product.replace(" ", ""), revision.replace(" ", "")


def cached_rotation_rate(name: str) -> int | None:
    """Return the rotation rate in RPM of the disk `name` that the kernel or udev has, or `None` when neither has it.

    The rate is 0 when the disk does not rotate or reports no valid rate. The kernel keeps the Block Device
    Characteristics VPD page, but not for a USB disk. For a SATA disk in a USB enclosure, ata_id keeps the rate in the
    udev database.
    """
    if page := read_bytes(f"/sys/block/{name}/device/vpd_pgb1"):
        return rotation_rate(page)
    rpm = read_udev_properties(name).get("ID_ATA_ROTATION_RATE_RPM", "")
    if rpm.isdigit():
        return valid_rpm(int(rpm))
    return None


def join_serial_lunid(serial: str | None, lunid: str | None) -> str | None:
    return f"{serial}_{lunid}" if serial and lunid else None


def build_identifier(
    name: str, serial_lunid: str | None, serial: str | None, zfs_partition_uuid: Callable[[], str | None]
) -> str:
    """Return the identifier of the disk `name`, which middleware keeps in its database.

    Call `zfs_partition_uuid` only when the disk has no serial, because it reads the partition table. Disks behind a
    USB hub can have the same serial and lunid, and then the identifiers are not unique.
    """
    if serial_lunid:
        return f"{{serial_lunid}}{serial_lunid}"
    if serial:
        return f"{{serial}}{serial}"
    if (uuid := zfs_partition_uuid()) is not None:
        return f"{{uuid}}{uuid}"
    return f"{{devicename}}{name}"
