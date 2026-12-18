from __future__ import annotations

from collections.abc import Callable, Iterator
import ctypes
import os
from pathlib import Path
import struct
import subprocess

import pytest

from truenas_pydisk.errors import CommandError
from truenas_pydisk.nvme import (
    preempt_key,
    read_keys,
    read_reservation,
    register_ignore_key,
    register_new_key,
    reserve_key,
    update_key,
)
from truenas_pydisk.nvme.passthru import NvmePassthruCmd
from truenas_pydisk.nvme.reservation import REPORT_LENGTH, parse_report

NVMET = Path("/sys/kernel/config/nvmet")
SUBSYSTEM = NVMET / "subsystems/pydisk"
PORT = NVMET / "ports/4242"
KEY_A = 0x1111111100000001
KEY_B = 0x2222222200000001


def report(registrants: tuple[tuple[int, int], ...], count: int, extended: bool) -> bytes:
    """Make a reservation report with the reservation status and the key of each registrant."""
    data = struct.pack("<IBH2xB14x", 1, 1, count, 0)
    if extended:
        data += bytes(40)
    for number, (status, key) in enumerate(registrants):
        if extended:
            data += struct.pack("<HB5xQ16s32x", number, status, key, bytes(16))
        else:
            data += struct.pack("<HB5xQQ", number, status, number, key)
    return data


def test_nvme_passthru_cmd_has_the_kernel_layout() -> None:
    offsets = {name: getattr(NvmePassthruCmd, name).offset for name in ("addr", "cdw10", "timeout_ms", "result")}
    assert ctypes.sizeof(NvmePassthruCmd) == 72
    assert offsets == {"addr": 24, "cdw10": 40, "timeout_ms": 64, "result": 68}


@pytest.mark.parametrize("extended", (False, True))
def test_parse_report(extended: bool) -> None:
    assert parse_report(report(((0, KEY_A), (1, KEY_B)), 2, extended), extended) == ((KEY_A, KEY_B), KEY_B)
    assert parse_report(report(((0, KEY_A), (0, KEY_A)), 2, extended), extended) == ((KEY_A,), None)
    assert parse_report(report((), 0, extended), extended) == ((), None)


@pytest.mark.parametrize("extended", (False, True))
def test_parse_report_reads_only_the_registrants_in_the_data(extended: bool) -> None:
    assert parse_report(report(((1, KEY_A), (0, KEY_B)), 9, extended), extended) == ((KEY_A, KEY_B), KEY_A)
    assert parse_report(report(((0, KEY_A), (1, KEY_B)), 1, extended), extended) == ((KEY_A,), None)


@pytest.fixture
def nvme_hosts(tmp_path: Path) -> Iterator[Callable[[int], list[int]]]:
    """Give a function that connects nvmet loop controllers with different host IDs to one namespace.

    The function returns a file descriptor for the namespace of each controller.
    """
    if os.geteuid() != 0 or subprocess.run(("modprobe", "-a", "nvmet", "nvme-loop")).returncode != 0:
        pytest.skip("These tests need root and the nvmet and nvme-loop kernel modules")
    if Path("/sys/module/nvme_core/parameters/multipath").read_text().strip() == "Y":
        pytest.skip("These tests need nvme_core.multipath=N, so that each controller has its own namespace device")
    image = tmp_path / "disk"
    image.write_bytes(bytes(1024 * 1024))
    namespace = SUBSYSTEM / "namespaces/1"
    namespace.mkdir(parents=True)
    (SUBSYSTEM / "attr_allow_any_host").write_text("1")
    (namespace / "device_path").write_text(str(image))
    (namespace / "resv_enable").write_text("1")
    (namespace / "enable").write_text("1")
    PORT.mkdir()
    (PORT / "addr_trtype").write_text("loop")
    (PORT / "subsystems/pydisk").symlink_to(SUBSYSTEM)
    controllers: list[str] = []
    fds: list[int] = []

    def make_hosts(count: int) -> list[int]:
        for number in range(count):
            hostid = f"00000000-0000-4000-8000-{number:012d}"
            hostnqn = f"nqn.2014-08.org.nvmexpress:uuid:{hostid}"
            options = f"transport=loop,nqn=pydisk,nr_io_queues=1,hostid={hostid},hostnqn={hostnqn}"
            fabrics = os.open("/dev/nvme-fabrics", os.O_RDWR)
            try:
                os.write(fabrics, options.encode())
                reply = os.read(fabrics, 4096).decode()
            finally:
                os.close(fabrics)
            controllers.append("nvme" + reply.split(",")[0].removeprefix("instance="))
        subprocess.run(("udevadm", "settle"), check=True)
        for controller in controllers:
            (name,) = (path.name for path in Path(f"/sys/class/nvme/{controller}").glob(f"{controller}n*"))
            subprocess.run(("udevadm", "wait", "--settle", "--timeout", "10", f"/dev/{name}"), check=True)
            fds.append(os.open(f"/dev/{name}", os.O_RDONLY))
        return fds

    yield make_hosts
    for fd in fds:
        os.close(fd)
    for controller in controllers:
        Path(f"/sys/class/nvme/{controller}/delete_controller").write_text("1")
    (PORT / "subsystems/pydisk").unlink()
    PORT.rmdir()
    (namespace / "enable").write_text("0")
    namespace.rmdir()
    SUBSYSTEM.rmdir()


def test_reservation_between_two_hosts(nvme_hosts: Callable[[int], list[int]]) -> None:
    a, b = nvme_hosts(2)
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


def test_register_ignore_key_replaces_the_key_of_the_host(nvme_hosts: Callable[[int], list[int]]) -> None:
    (a,) = nvme_hosts(1)
    register_new_key(a, KEY_A)
    register_ignore_key(a, KEY_B)
    assert read_keys(a) == (KEY_B,)


def test_read_keys_with_more_registrants_than_the_first_report(nvme_hosts: Callable[[int], list[int]]) -> None:
    fds = nvme_hosts(REPORT_LENGTH // 64)
    for number, fd in enumerate(fds, 1):
        register_new_key(fd, number)
    assert read_keys(fds[0]) == tuple(range(1, len(fds) + 1))
