from __future__ import annotations

import struct

from truenas_pydisk.constants import INQUIRY, VPD_BLOCK_DEVICE_CHARACTERISTICS
from truenas_pydisk.scsi.sgio import send_command

__all__ = ("MAX_RPM", "MIN_RPM", "VPD_LENGTH", "read_rotation_rate", "read_vpd_page", "rotation_rate", "valid_rpm")

VPD_LENGTH = 255
# SBC-4 allows these rotation rates in RPM. 0 means not reported, 1 means not rotating and the other values are
# reserved.
MIN_RPM = 0x0401
MAX_RPM = 0xFFFE


def read_vpd_page(fd: int, page: int) -> bytes:
    """Send INQUIRY for the vital product data page `page` and return the page."""
    cdb = struct.pack(">BBBHx", INQUIRY, 1, page, VPD_LENGTH)
    return send_command(fd, cdb, data_in_length=VPD_LENGTH)


def valid_rpm(rate: int) -> int:
    """Return `rate` when it is a rotation rate in RPM that SBC-4 allows, or else 0."""
    return rate if MIN_RPM <= rate <= MAX_RPM else 0


def rotation_rate(page: bytes) -> int:
    """Return the rotation rate in RPM in the Block Device Characteristics VPD page, or 0 when it has no valid rate."""
    if len(page) < 6 or page[1] != VPD_BLOCK_DEVICE_CHARACTERISTICS:
        return 0
    return valid_rpm(int.from_bytes(page[4:6]))


def read_rotation_rate(fd: int) -> int:
    """Send INQUIRY for the Block Device Characteristics VPD page and return the rotation rate in RPM, or 0."""
    return rotation_rate(read_vpd_page(fd, VPD_BLOCK_DEVICE_CHARACTERISTICS))
