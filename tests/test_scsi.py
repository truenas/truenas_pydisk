from __future__ import annotations

from collections.abc import Callable, Iterator
import ctypes
import os
from pathlib import Path
import struct
import subprocess

import pytest

from truenas_pydisk.errors import CommandError
from truenas_pydisk.scsi import (
    preempt_key,
    read_keys,
    read_reservation,
    register_ignore_key,
    register_new_key,
    reserve_key,
    update_key,
)
from truenas_pydisk.scsi.reservation import READ_LENGTH, parse_keys, parse_reservation
from truenas_pydisk.scsi.sgio import SgIoHdr, command_failed, sense_key

TARGET = Path("/sys/kernel/config/target")
BACKSTORE = TARGET / "core/fileio_0/pydisk"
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


def test_parse_keys() -> None:
    assert parse_keys(keys_data(16, (KEY_A, KEY_B))) == (KEY_A, KEY_B)
    assert parse_keys(keys_data(0, ())) == ()


def test_parse_keys_reads_only_the_keys_in_the_data() -> None:
    assert parse_keys(keys_data(32 * 8, tuple(range(30)))) == tuple(range(30))
    assert parse_keys(keys_data(8, (KEY_A, KEY_B))) == (KEY_A,)


def test_parse_reservation() -> None:
    assert parse_reservation(struct.pack(">II", 1, 0)) is None
    assert parse_reservation(struct.pack(">IIQ8x", 1, 16, KEY_A)) == KEY_A


@pytest.fixture
def scsi_hosts(tmp_path: Path) -> Iterator[Callable[[int], list[int]]]:
    """Give a function that makes tcm_loop hosts for one file and returns a file descriptor for each host."""
    if os.geteuid() != 0 or subprocess.run(("modprobe", "-a", "target_core_file", "tcm_loop")).returncode != 0:
        pytest.skip("These tests need root and the tcm_loop kernel module")
    # LIO writes a file in this directory at each register and fails the command when it cannot.
    Path("/var/target/pr").mkdir(parents=True, exist_ok=True)
    BACKSTORE.mkdir(parents=True)
    (BACKSTORE / "control").write_text(f"fd_dev_name={tmp_path / 'disk'},fd_dev_size=1048576")
    (BACKSTORE / "enable").write_text("1")
    ports: list[Path] = []
    fds: list[int] = []

    def make_hosts(count: int) -> list[int]:
        for number in range(count):
            port = TARGET / f"loopback/naa.5001405{number:09x}/tpgt_1"
            port.mkdir(parents=True)
            ports.append(port)
            # tcm_loop looks for disks when the LUN is made, so the nexus must be there first.
            (port / "nexus").write_text(f"naa.5001406{number:09x}")
            (port / "lun/lun_0").mkdir()
            (port / "lun/lun_0/disk").symlink_to(BACKSTORE)
        subprocess.run(("udevadm", "settle"), check=True)
        for port in ports:
            address = (port / "address").read_text().strip()
            (name,) = os.listdir(f"/sys/class/scsi_device/{address}:0/device/block")
            fds.append(os.open(f"/dev/{name}", os.O_RDONLY))
        return fds

    yield make_hosts
    for fd in fds:
        os.close(fd)
    for port in ports:
        (port / "lun/lun_0/disk").unlink()
        (port / "lun/lun_0").rmdir()
        port.rmdir()
        port.parent.rmdir()
    BACKSTORE.rmdir()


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
