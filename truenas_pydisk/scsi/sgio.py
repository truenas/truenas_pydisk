from __future__ import annotations

import ctypes
import fcntl

from truenas_pydisk.constants import (
    NO_SENSE,
    RECOVERED_ERROR,
    SAM_STAT_RESERVATION_CONFLICT,
    SCSI_SENSE_BUFFERSIZE,
    SG_DXFER_FROM_DEV,
    SG_DXFER_TO_DEV,
    SG_INFO_OK,
    SG_INFO_OK_MASK,
    SG_IO,
    UNIT_ATTENTION,
)
from truenas_pydisk.errors import CommandError

__all__ = ("TIMEOUT_MS", "SgIoHdr", "command_failed", "send_command", "sense_key")

TIMEOUT_MS = 5000


class SgIoHdr(ctypes.Structure):
    """struct sg_io_hdr from include/scsi/sg.h."""

    _fields_ = (
        ("interface_id", ctypes.c_int),
        ("dxfer_direction", ctypes.c_int),
        ("cmd_len", ctypes.c_ubyte),
        ("mx_sb_len", ctypes.c_ubyte),
        ("iovec_count", ctypes.c_ushort),
        ("dxfer_len", ctypes.c_uint),
        ("dxferp", ctypes.c_void_p),
        ("cmdp", ctypes.c_void_p),
        ("sbp", ctypes.c_void_p),
        ("timeout", ctypes.c_uint),
        ("flags", ctypes.c_uint),
        ("pack_id", ctypes.c_int),
        ("usr_ptr", ctypes.c_void_p),
        ("status", ctypes.c_ubyte),
        ("masked_status", ctypes.c_ubyte),
        ("msg_status", ctypes.c_ubyte),
        ("sb_len_wr", ctypes.c_ubyte),
        ("host_status", ctypes.c_ushort),
        ("driver_status", ctypes.c_ushort),
        ("resid", ctypes.c_int),
        ("duration", ctypes.c_uint),
        ("info", ctypes.c_uint),
    )


def sense_key(sense: bytes) -> int | None:
    """Return the sense key of fixed or descriptor format sense data, or `None` when there is no sense key."""
    if len(sense) > 2 and sense[0] & 0x7F in (0x70, 0x71):
        return sense[2] & 0x0F
    if len(sense) > 1 and sense[0] & 0x7F in (0x72, 0x73):
        return sense[1] & 0x0F
    return None


def command_failed(header: SgIoHdr, sense: bytes) -> bool:
    """Tell if the command failed. A command that ends with NO SENSE or RECOVERED ERROR did not fail."""
    if header.info & SG_INFO_OK_MASK == SG_INFO_OK:
        return False
    return bool(header.host_status) or sense_key(sense) not in (NO_SENSE, RECOVERED_ERROR)


def send_command(
    fd: int, cdb: bytes, *, data_out: bytes = b"", data_in_length: int = 0, timeout_ms: int = TIMEOUT_MS
) -> bytes:
    """Send the SCSI command `cdb` to the device and return the data that the device sent back.

    Send the command one more time after a unit attention, because the device reports a unit attention only one
    time. Raise `CommandError` when the device, the HBA or the driver reports an error.
    """
    command = ctypes.create_string_buffer(cdb, len(cdb))
    sense = ctypes.create_string_buffer(SCSI_SENSE_BUFFERSIZE)
    if data_out:
        data = ctypes.create_string_buffer(data_out, len(data_out))
    else:
        data = ctypes.create_string_buffer(data_in_length)
    header = SgIoHdr(
        interface_id=ord("S"),
        dxfer_direction=SG_DXFER_TO_DEV if data_out else SG_DXFER_FROM_DEV,
        cmd_len=len(cdb),
        mx_sb_len=SCSI_SENSE_BUFFERSIZE,
        dxfer_len=len(data),
        dxferp=ctypes.addressof(data),
        cmdp=ctypes.addressof(command),
        sbp=ctypes.addressof(sense),
        timeout=timeout_ms,
    )
    fcntl.ioctl(fd, SG_IO, header)
    if sense_key(sense.raw[: header.sb_len_wr]) == UNIT_ATTENTION:
        fcntl.ioctl(fd, SG_IO, header)
    if command_failed(header, sense.raw[: header.sb_len_wr]):
        raise CommandError(
            f"SCSI command {cdb[0]:#04x} failed with status {header.status:#04x}, host status "
            f"{header.host_status:#x}, driver status {header.driver_status:#x} and sense "
            f"{sense.raw[: header.sb_len_wr].hex()}",
            status=header.status,
            reservation_conflict=header.status == SAM_STAT_RESERVATION_CONFLICT,
            sense=sense.raw[: header.sb_len_wr],
        )
    return data.raw[: len(data) - header.resid]
