from __future__ import annotations

import ctypes
import fcntl

from truenas_pydisk.constants import (
    NVME_IOCTL_ADMIN_CMD,
    NVME_IOCTL_ID,
    NVME_IOCTL_IO_CMD,
    NVME_SC_RESERVATION_CONFLICT,
    NVME_SCT_SC_MASK,
)
from truenas_pydisk.errors import CommandError

__all__ = ("TIMEOUT_MS", "NvmePassthruCmd", "send_command")

TIMEOUT_MS = 5000


class NvmePassthruCmd(ctypes.Structure):
    """struct nvme_passthru_cmd from include/uapi/linux/nvme_ioctl.h."""

    _fields_ = (
        ("opcode", ctypes.c_uint8),
        ("flags", ctypes.c_uint8),
        ("rsvd1", ctypes.c_uint16),
        ("nsid", ctypes.c_uint32),
        ("cdw2", ctypes.c_uint32),
        ("cdw3", ctypes.c_uint32),
        ("metadata", ctypes.c_uint64),
        ("addr", ctypes.c_uint64),
        ("metadata_len", ctypes.c_uint32),
        ("data_len", ctypes.c_uint32),
        ("cdw10", ctypes.c_uint32),
        ("cdw11", ctypes.c_uint32),
        ("cdw12", ctypes.c_uint32),
        ("cdw13", ctypes.c_uint32),
        ("cdw14", ctypes.c_uint32),
        ("cdw15", ctypes.c_uint32),
        ("timeout_ms", ctypes.c_uint32),
        ("result", ctypes.c_uint32),
    )


def send_command(
    fd: int,
    opcode: int,
    *,
    admin: bool = False,
    cdw10: int = 0,
    cdw11: int = 0,
    data_out: bytes = b"",
    data_in_length: int = 0,
) -> bytes:
    """Send the NVMe command `opcode` and return the data that the controller sent back.

    This is an I/O command for the namespace of `fd`, or with `admin` an admin command for the controller. Raise
    `CommandError` with the NVMe status when the command fails.
    """
    if data_out:
        data = ctypes.create_string_buffer(data_out, len(data_out))
    else:
        data = ctypes.create_string_buffer(data_in_length)
    command = NvmePassthruCmd(
        opcode=opcode,
        nsid=0 if admin else fcntl.ioctl(fd, NVME_IOCTL_ID),
        addr=ctypes.addressof(data),
        data_len=len(data),
        cdw10=cdw10,
        cdw11=cdw11,
        timeout_ms=TIMEOUT_MS,
    )
    status = fcntl.ioctl(fd, NVME_IOCTL_ADMIN_CMD if admin else NVME_IOCTL_IO_CMD, command)
    if status:
        raise CommandError(
            f"NVMe command {opcode:#04x} failed with status {status:#x}",
            status=status,
            reservation_conflict=status & NVME_SCT_SC_MASK == NVME_SC_RESERVATION_CONFLICT,
        )
    return data.raw
