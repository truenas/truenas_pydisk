from __future__ import annotations

import struct

from truenas_pydisk.constants import (
    NVME_ADMIN_IDENTIFY,
    NVME_CMD_RESV_ACQUIRE,
    NVME_CMD_RESV_REGISTER,
    NVME_CMD_RESV_REPORT,
    NVME_CTRL_CTRATT_128_ID,
    NVME_EXTENDED_DATA_STRUCT,
    NVME_ID_CNS_CTRL,
    NVME_PR_ACQUIRE_ACT_ACQUIRE,
    NVME_PR_ACQUIRE_ACT_PREEMPT,
    NVME_PR_CPTPL_CLEARED,
    NVME_PR_IGNORE_KEY,
    NVME_PR_REGISTER_ACT_REG,
    NVME_PR_REGISTER_ACT_REPLACE,
    NVME_PR_WRITE_EXCLUSIVE,
)
from truenas_pydisk.nvme.passthru import send_command

__all__ = (
    "IDENTIFY_LENGTH",
    "REPORT_LENGTH",
    "extended_host_ids",
    "parse_report",
    "preempt_key",
    "read_keys",
    "read_report",
    "read_reservation",
    "register_ignore_key",
    "register_new_key",
    "registrant_layout",
    "reservation_command",
    "reservation_report",
    "reserve_key",
    "update_key",
)

IDENTIFY_LENGTH = 4096
REPORT_LENGTH = 4096


def extended_host_ids(fd: int) -> bool:
    """Tell if the controller has 128-bit host IDs, which need the extended reservation report."""
    try:
        data = send_command(fd, NVME_ADMIN_IDENTIFY, admin=True, cdw10=NVME_ID_CNS_CTRL, data_in_length=IDENTIFY_LENGTH)
    except OSError:
        return False
    return bool(int.from_bytes(data[96:100], "little") & NVME_CTRL_CTRATT_128_ID)


def registrant_layout(extended: bool) -> struct.Struct:
    """Return the layout of a registrant in a reservation report. The header of the report has the same length."""
    return struct.Struct("<2xB5xQ48x" if extended else "<2xB13xQ")


def reservation_report(fd: int, extended: bool, length: int) -> bytes:
    """Send Reservation Report and return `length` bytes of the report."""
    cdw11 = NVME_EXTENDED_DATA_STRUCT if extended else 0
    return send_command(fd, NVME_CMD_RESV_REPORT, cdw10=length // 4 - 1, cdw11=cdw11, data_in_length=length)


def parse_report(data: bytes, extended: bool) -> tuple[tuple[int, ...], int | None]:
    """Return the keys of the registrants in a reservation report and the key of the holder, or `None`.

    Read only the registrants that are complete in `data`. Give each key one time, also when a host registered it on
    more than one controller.
    """
    layout = registrant_layout(extended)
    count = min(int.from_bytes(data[5:7], "little"), len(data) // layout.size - 1)
    registrants = tuple(layout.unpack_from(data, number * layout.size) for number in range(1, count + 1))
    holder = next((key for status, key in registrants if status & 1), None)
    return tuple(dict.fromkeys(key for _, key in registrants)), holder


def read_report(fd: int) -> tuple[tuple[int, ...], int | None]:
    """Return the registered keys of the namespace and the key of the holder, or `None`."""
    extended = extended_host_ids(fd)
    data = reservation_report(fd, extended, REPORT_LENGTH)
    length = (1 + int.from_bytes(data[5:7], "little")) * registrant_layout(extended).size
    if length > REPORT_LENGTH:
        data = reservation_report(fd, extended, length)
    return parse_report(data, extended)


def read_keys(fd: int) -> tuple[int, ...]:
    """Return the registered keys of the namespace."""
    return read_report(fd)[0]


def read_reservation(fd: int) -> int | None:
    """Return the key of the reservation holder of the namespace, or `None` when it has no reservation."""
    return read_report(fd)[1]


def reservation_command(fd: int, opcode: int, cdw10: int, key: int, other_key: int) -> None:
    """Send Reservation Register or Reservation Acquire with the two keys of its data."""
    send_command(fd, opcode, cdw10=cdw10, data_out=struct.pack("<QQ", key, other_key))


def register_new_key(fd: int, key: int) -> None:
    """Register `key` when this host has no registered key."""
    reservation_command(fd, NVME_CMD_RESV_REGISTER, NVME_PR_REGISTER_ACT_REG | NVME_PR_CPTPL_CLEARED, 0, key)


def register_ignore_key(fd: int, key: int) -> None:
    """Register `key` and replace the key that this host has registered, if there is one.

    Some drives fail the register action when the host has a key, so send the replace action when it fails.
    """
    ignore = NVME_PR_IGNORE_KEY | NVME_PR_CPTPL_CLEARED
    try:
        reservation_command(fd, NVME_CMD_RESV_REGISTER, NVME_PR_REGISTER_ACT_REG | ignore, 0, key)
    except OSError:
        reservation_command(fd, NVME_CMD_RESV_REGISTER, NVME_PR_REGISTER_ACT_REPLACE | ignore, 0, key)


def update_key(fd: int, *, key: int, new_key: int) -> None:
    """Replace the registered key `key` of this host with `new_key`, also in the reservation that `key` holds."""
    reservation_command(fd, NVME_CMD_RESV_REGISTER, NVME_PR_REGISTER_ACT_REPLACE, key, new_key)


def reserve_key(fd: int, key: int) -> None:
    """Take the write exclusive reservation with the registered key `key`."""
    reservation_command(fd, NVME_CMD_RESV_ACQUIRE, NVME_PR_ACQUIRE_ACT_ACQUIRE | NVME_PR_WRITE_EXCLUSIVE << 8, key, 0)


def preempt_key(fd: int, *, key: int, preempted_key: int) -> None:
    """Remove the registration of `preempted_key` and take the reservation with `key` when `preempted_key` holds it."""
    reservation_command(
        fd, NVME_CMD_RESV_ACQUIRE, NVME_PR_ACQUIRE_ACT_PREEMPT | NVME_PR_WRITE_EXCLUSIVE << 8, key, preempted_key
    )
