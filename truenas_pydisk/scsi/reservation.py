from __future__ import annotations

import struct

from truenas_pydisk.constants import (
    PERSISTENT_RESERVE_IN,
    PERSISTENT_RESERVE_OUT,
    PRI_READ_KEYS,
    PRI_READ_RESERVATION,
    PRO_PREEMPT,
    PRO_REGISTER,
    PRO_REGISTER_AND_IGNORE_EXISTING_KEY,
    PRO_RESERVE,
    SCSI_PR_WRITE_EXCLUSIVE,
)
from truenas_pydisk.scsi.sgio import send_command

__all__ = (
    "READ_LENGTH",
    "parse_keys",
    "parse_reservation",
    "preempt_key",
    "read_keys",
    "read_reservation",
    "register_ignore_key",
    "register_new_key",
    "reserve_key",
    "reservation_in",
    "reservation_out",
    "update_key",
)

READ_LENGTH = 256


def reservation_in(fd: int, action: int, length: int) -> bytes:
    """Send PERSISTENT RESERVE IN with the service action `action` and return at most `length` bytes of data."""
    cdb = struct.pack(">BB5xHx", PERSISTENT_RESERVE_IN, action, length)
    return send_command(fd, cdb, data_in_length=length)


def reservation_out(fd: int, action: int, key: int, service_action_key: int) -> None:
    """Send PERSISTENT RESERVE OUT with the service action `action` and the write exclusive type."""
    parameters = struct.pack(">QQ8x", key, service_action_key)
    cdb = struct.pack(">BBB2xIx", PERSISTENT_RESERVE_OUT, action, SCSI_PR_WRITE_EXCLUSIVE, len(parameters))
    send_command(fd, cdb, data_out=parameters)


def parse_keys(data: bytes) -> tuple[int, ...]:
    """Return the keys in the data of READ KEYS, but only the keys that are complete in `data`."""
    length = min(len(data), 8 + int.from_bytes(data[4:8]))
    return struct.unpack_from(f">{(length - 8) // 8}Q", data, 8)


def parse_reservation(data: bytes) -> int | None:
    """Return the key of the reservation holder in the data of READ RESERVATION, or `None` when there is none."""
    if int.from_bytes(data[4:8]) < 16:
        return None
    return int.from_bytes(data[8:16])


def read_keys(fd: int) -> tuple[int, ...]:
    """Return the registered keys of the disk."""
    data = reservation_in(fd, PRI_READ_KEYS, READ_LENGTH)
    length = 8 + int.from_bytes(data[4:8])
    if length > READ_LENGTH:
        data = reservation_in(fd, PRI_READ_KEYS, length)
    return parse_keys(data)


def read_reservation(fd: int) -> int | None:
    """Return the key of the reservation holder of the disk, or `None` when the disk has no reservation."""
    return parse_reservation(reservation_in(fd, PRI_READ_RESERVATION, READ_LENGTH))


def register_new_key(fd: int, key: int) -> None:
    """Register `key` when this host has no registered key."""
    reservation_out(fd, PRO_REGISTER, 0, key)


def register_ignore_key(fd: int, key: int) -> None:
    """Register `key` and replace the key that this host has registered, if there is one."""
    reservation_out(fd, PRO_REGISTER_AND_IGNORE_EXISTING_KEY, 0, key)


def update_key(fd: int, *, key: int, new_key: int) -> None:
    """Replace the registered key `key` of this host with `new_key`, also in the reservation that `key` holds."""
    reservation_out(fd, PRO_REGISTER, key, new_key)


def reserve_key(fd: int, key: int) -> None:
    """Take the write exclusive reservation with the registered key `key`."""
    reservation_out(fd, PRO_RESERVE, key, 0)


def preempt_key(fd: int, *, key: int, preempted_key: int) -> None:
    """Remove the registration of `preempted_key` and take the reservation with `key` when `preempted_key` holds it."""
    reservation_out(fd, PRO_PREEMPT, key, preempted_key)
