from __future__ import annotations

from collections.abc import Callable, Iterator
import os
from pathlib import Path
import subprocess

import pytest

TARGET = Path("/sys/kernel/config/target")
BACKSTORE = TARGET / "core/fileio_0/pydisk"
SERIAL = "8c1a6f2e-0d3b-4a5c-9e7f-1b2c3d4e5f60"


@pytest.fixture
def disk(tmp_path: Path) -> Iterator[Callable[[int], int]]:
    """Give a function that opens a new sparse file of a given size and returns its file descriptor."""
    fds: list[int] = []

    def open_disk(size: int) -> int:
        fd = os.open(tmp_path / f"disk{len(fds)}", os.O_RDWR | os.O_CREAT)
        os.ftruncate(fd, size)
        fds.append(fd)
        return fd

    yield open_disk
    for fd in fds:
        os.close(fd)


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
    # LIO has the VPD pages 0x80 and 0x83 only when the backstore has a unit serial.
    (BACKSTORE / "wwn/vpd_unit_serial").write_text(SERIAL)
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
            subprocess.run(("udevadm", "wait", "--settle", "--timeout", "10", f"/dev/{name}"), check=True)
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
