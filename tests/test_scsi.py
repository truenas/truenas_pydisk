from __future__ import annotations

from collections.abc import Callable
import ctypes
import fcntl
import struct

import pytest

from truenas_pydisk.errors import CommandError
from truenas_pydisk.scsi import (
    preempt_key,
    read_keys,
    read_reservation,
    register_ignore_key,
    register_new_key,
    reserve_key,
    send_command,
    update_key,
)
from truenas_pydisk.scsi.reservation import READ_LENGTH, parse_keys, parse_reservation
from truenas_pydisk.scsi.sgio import TIMEOUT_MS, SgIoHdr, command_failed, sense_key

KEY_A = 0x1111111100000001
KEY_B = 0x2222222200000001


def keys_data(length: int, keys: tuple[int, ...]) -> bytes:
    return struct.pack(">II", 1, length) + b"".join(key.to_bytes(8) for key in keys)


def test_sg_io_hdr_has_the_kernel_layout() -> None:
    offsets = {name: getattr(SgIoHdr, name).offset for name in ("dxferp", "usr_ptr", "status", "info")}
    assert ctypes.sizeof(SgIoHdr) == 88
    assert offsets == {"dxferp": 16, "usr_ptr": 56, "status": 64, "info": 80}


@pytest.mark.parametrize(
    "sense,key",
    (
        (bytes((0x70, 0, 0x06)) + bytes(15), 0x06),
        (bytes((0xF1, 0, 0x22)), 0x02),
        (bytes((0x72, 0x06, 0x2A, 0x05)), 0x06),
        (b"", None),
    ),
)
def test_sense_key(sense: bytes, key: int | None) -> None:
    assert sense_key(sense) == key


@pytest.mark.parametrize(
    "info,status,host_status,sense,failed",
    (
        (0, 0, 0, b"", False),
        (1, 0x02, 0, bytes((0x70, 0, 0x01)), False),
        (1, 0x02, 0, bytes((0x72, 0x00)), False),
        (1, 0x02, 0, bytes((0x70, 0, 0x06)), True),
        (1, 0x18, 0, b"", True),
        (1, 0, 0x03, b"", True),
    ),
)
def test_command_failed(info: int, status: int, host_status: int, sense: bytes, failed: bool) -> None:
    assert command_failed(SgIoHdr(info=info, status=status, host_status=host_status), sense) is failed


def test_send_command_uses_the_timeout_of_the_caller(monkeypatch: pytest.MonkeyPatch) -> None:
    timeouts = []

    def ioctl(fd: int, number: int, header: SgIoHdr) -> int:
        timeouts.append(header.timeout)
        return 0

    monkeypatch.setattr(fcntl, "ioctl", ioctl)
    send_command(0, bytes(6), data_in_length=8)
    send_command(0, bytes(6), data_in_length=8, timeout_ms=60000)
    assert timeouts == [TIMEOUT_MS, 60000]


def test_parse_keys() -> None:
    assert parse_keys(keys_data(16, (KEY_A, KEY_B))) == (KEY_A, KEY_B)
    assert parse_keys(keys_data(0, ())) == ()


def test_parse_keys_reads_only_the_keys_in_the_data() -> None:
    assert parse_keys(keys_data(32 * 8, tuple(range(30)))) == tuple(range(30))
    assert parse_keys(keys_data(8, (KEY_A, KEY_B))) == (KEY_A,)


def test_parse_reservation() -> None:
    assert parse_reservation(struct.pack(">II", 1, 0)) is None
    assert parse_reservation(struct.pack(">IIQ8x", 1, 16, KEY_A)) == KEY_A


def test_reservation_between_two_hosts(scsi_hosts: Callable[[int], list[int]]) -> None:
    a, b = scsi_hosts(2)
    register_new_key(a, KEY_A)
    reserve_key(a, KEY_A)
    register_ignore_key(b, KEY_B)
    assert read_keys(a) == (KEY_A, KEY_B)
    assert read_reservation(b) == KEY_A
    with pytest.raises(CommandError) as error:
        reserve_key(b, KEY_B)
    assert error.value.reservation_conflict

    preempt_key(b, key=KEY_B, preempted_key=KEY_A)
    assert read_reservation(a) == KEY_B
    with pytest.raises(CommandError) as error:
        update_key(a, key=KEY_A, new_key=KEY_A + 1)
    assert error.value.reservation_conflict

    update_key(b, key=KEY_B, new_key=KEY_B + 1)
    assert read_reservation(a) == KEY_B + 1
    assert read_keys(a) == (KEY_B + 1,)


def test_read_keys_with_more_keys_than_the_first_read(scsi_hosts: Callable[[int], list[int]]) -> None:
    fds = scsi_hosts(READ_LENGTH // 8)
    for number, fd in enumerate(fds, 1):
        register_new_key(fd, number)
    assert read_keys(fds[0]) == tuple(range(1, len(fds) + 1))
