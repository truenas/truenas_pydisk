from __future__ import annotations

from collections.abc import Callable
import os
from pathlib import Path

from conftest import BACKSTORE, SERIAL
import pytest

from truenas_pydisk.constants import VPD_BLOCK_DEVICE_CHARACTERISTICS
from truenas_pydisk.info import (
    DiskAttributes,
    Temperature,
    build_identifier,
    cached_rotation_rate,
    is_disk,
    list_disks,
    lunid_from_wwid,
    lunid_from_wwn,
    read_attributes,
    read_identity,
    read_inquiry,
    read_temperature,
    read_udev_properties,
    read_wwid,
    serial_from_udev,
)
from truenas_pydisk.info.attributes import translation
from truenas_pydisk.info.identity import serial_from_vpd_page
from truenas_pydisk.info.sysfs import read_celsius
from truenas_pydisk.info.udev import parse_udev_data, udev_fallback_identity
from truenas_pydisk.scsi.inquiry import read_rotation_rate, read_vpd_page, rotation_rate


def vpd_page(serial: bytes, length: int | None = None) -> bytes:
    return bytes((0, 0x80, 0, len(serial) if length is None else length)) + serial


@pytest.mark.parametrize(
    "page,serial",
    (
        (vpd_page(b"  3FJ1U1HT  "), "3FJ1U1HT"),
        (vpd_page(b'AB\x00C"D\\E\x7f\x1f'), "ABCDE"),
        (vpd_page(b"ABCDEF", 3), "ABC"),
        (vpd_page(b"ABC", 200), "ABC"),
        (b"\x00\x80", ""),
    ),
)
def test_serial_from_vpd_page(page: bytes, serial: str) -> None:
    assert serial_from_vpd_page(page) == serial


@pytest.mark.parametrize(
    "wwid,lunid",
    (
        ("naa.5000C500A1B2C3D4E5F60718293A4B5C", "5000c500a1b2c3d4"),
        ("naa.5000c500a1b2c3d4", "5000c500a1b2c3d4"),
        ("0x5000c500a1b2c3d4ff", "5000c500a1b2c3d4"),
        ("eui.0025385b71b0a1b2c3d4e5f6a7b8c9d0", "0025385b71b0a1b2c3d4e5f6a7b8c9d0"),
        ("naa.5000 c500 a1b2", "5000c500a1b2"),
        ("t10.ATA     QEMU HARDDISK", None),
        ("naa.", None),
        (None, None),
    ),
)
def test_lunid_from_wwid(wwid: str | None, lunid: str | None) -> None:
    assert lunid_from_wwid(wwid) == lunid


def test_parse_udev_data() -> None:
    data = b"S:disk/by-id/ata-X\nI:123\nE:ID_SERIAL=X_1\nE:ID_SCSI_SERIAL=\xff\xfe\n"
    data += b"E:ID_WWN=0x5000c500a1b2c3d4\nG:systemd\n"
    assert parse_udev_data(data) == {"ID_SERIAL": "X_1", "ID_WWN": "0x5000c500a1b2c3d4"}


def test_serial_and_lunid_from_udev() -> None:
    assert serial_from_udev({"ID_SERIAL": "Model_1", "ID_SERIAL_SHORT": " 1 "}) == "1"
    assert serial_from_udev({"ID_SERIAL": "Model_1"}) == "Model_1"
    assert serial_from_udev({}) is None
    assert lunid_from_wwn("0x5000c500a1b2c3d4") == "5000c500a1b2c3d4"
    assert lunid_from_wwn("eui.0025385b71b0a1b2") == "0025385b71b0a1b2"
    assert lunid_from_wwn(" ") is None


@pytest.mark.parametrize(
    "properties,identity",
    (
        ({"ID_SCSI_SERIAL": "A", "ID_SERIAL_SHORT": "B", "ID_WWN": "0x5000c500a1b2c3d4"}, ("A", "5000c500a1b2c3d4")),
        ({"ID_SERIAL_SHORT": "B", "ID_INSTANCE": "0:0"}, ("B", None)),
        ({"ID_SERIAL": "Model_1"}, (None, None)),
        ({"ID_SERIAL_SHORT": "B", "ID_INSTANCE": "0:1", "ID_WWN": "0x5000c500a1b2c3d4"}, (None, None)),
        ({}, (None, None)),
    ),
)
def test_udev_fallback_identity(properties: dict[str, str], identity: tuple[str | None, str | None]) -> None:
    assert udev_fallback_identity(properties) == identity


@pytest.mark.parametrize(
    "name,vendor,ata_information,udev_ata,result",
    (
        ("sda", "SATA", True, False, "SATL"),
        ("sda", "ATA", False, False, "SATL"),
        ("sdb", "JMicron", False, True, "SATL"),
        ("sdc", "NVMe", False, False, "SNTL"),
        ("nvme0n1", "NVMe", False, False, None),
        ("sdd", "HGST", False, False, None),
    ),
)
def test_translation(name: str, vendor: str, ata_information: bool, udev_ata: bool, result: str | None) -> None:
    assert translation(name, vendor, ata_information, udev_ata) == result


@pytest.mark.parametrize(
    "name,result",
    (
        ("sda", True),
        ("sdaa", True),
        ("vdb", True),
        ("xvdc", True),
        ("nvme0n1", True),
        ("nvme12n3", True),
        ("pmem0", True),
        ("sda1", False),
        ("nvme0n1p1", False),
        ("nvme0c0n1", False),
        ("nvme0", False),
        ("sr0", False),
        ("md127", False),
        ("dm-0", False),
        ("loop0", False),
        ("zd16", False),
        ("mmcblk0", False),
        ("nbd0", False),
        ("zram0", False),
    ),
)
def test_is_disk(name: str, result: bool) -> None:
    assert is_disk(name) is result


def test_read_celsius(tmp_path: Path) -> None:
    (tmp_path / "temp1_input").write_text("35000\n")
    (tmp_path / "temp1_crit").write_text("\n")
    assert read_celsius(str(tmp_path / "temp1_input")) == 35.0
    assert read_celsius(str(tmp_path / "temp1_crit")) is None
    assert read_celsius(str(tmp_path / "missing")) is None


def test_build_identifier() -> None:
    def no_uuid() -> str | None:
        return None

    assert build_identifier("sda", "S_L", "S", no_uuid) == "{serial_lunid}S_L"
    assert build_identifier("sda", None, "S", no_uuid) == "{serial}S"
    assert build_identifier("sda", None, None, lambda: "1234") == "{uuid}1234"
    assert build_identifier("sda", None, None, no_uuid) == "{devicename}sda"


def test_read_inquiry(tmp_path: Path) -> None:
    (tmp_path / "vendor").write_text("HGST    \n")
    (tmp_path / "model").write_text("H4060-J 12G SAS\n")
    (tmp_path / "rev").write_text("3R0A\n")
    assert read_inquiry(str(tmp_path)) == ("HGST", "H4060-J12GSAS", "3R0A")
    assert read_inquiry(str(tmp_path / "missing")) == ("", "", "")


@pytest.mark.parametrize(
    "page,rate",
    (
        (bytes((0, 0xB1, 0, 0x3C, 0x1C, 0x20)) + bytes(58), 7200),
        (bytes((0, 0xB1, 0, 0x3C, 0x04, 0x01)) + bytes(58), 1025),
        (bytes((0, 0xB1, 0, 0x3C, 0xFF, 0xFE)) + bytes(58), 65534),
        (bytes((0, 0xB1, 0, 0x3C, 0, 0)) + bytes(58), 0),
        (bytes((0, 0xB1, 0, 0x3C, 0, 1)) + bytes(58), 0),
        (bytes((0, 0xB1, 0, 0x3C, 0x04, 0x00)) + bytes(58), 0),
        (bytes((0, 0xB1, 0, 0x3C, 0xFF, 0xFF)) + bytes(58), 0),
        (bytes((0, 0xB0, 0, 0x3C, 0x1C, 0x20)) + bytes(58), 0),
        (bytes((0, 0xB1, 0, 0x3C, 0x1C)), 0),
    ),
)
def test_rotation_rate(page: bytes, rate: int) -> None:
    assert rotation_rate(page) == rate


def test_identity_of_a_tcm_loop_disk(scsi_hosts: Callable[[int], list[int]]) -> None:
    (fd,) = scsi_hosts(1)
    name = os.path.basename(os.readlink(f"/proc/self/fd/{fd}"))
    wwid = read_wwid(name)
    assert wwid is not None and wwid.startswith("naa.6001405")
    assert read_identity(name) == (SERIAL, wwid[4:20])
    properties = read_udev_properties(name)
    assert properties["ID_SCSI_SERIAL"] == SERIAL
    assert lunid_from_wwn(properties["ID_WWN"]) == wwid[4:20]
    assert read_inquiry(f"/sys/block/{name}/device") == ("LIO-ORG", "FILEIO", "4.0")
    assert name in list_disks()
    assert read_temperature(name) == Temperature(current=None, critical=None)
    assert read_attributes(name) == DiskAttributes(
        vendor="LIO-ORG",
        model="FILEIO",
        revision="4.0",
        logical_block_size=512,
        physical_block_size=512,
        size=1024 * 1024,
        rotational=True,
        translation=None,
    )


def test_rotation_rate_of_a_tcm_loop_disk(scsi_hosts: Callable[[int], list[int]]) -> None:
    (fd,) = scsi_hosts(1)
    name = os.path.basename(os.readlink(f"/proc/self/fd/{fd}"))
    assert cached_rotation_rate(name) == 0
    (BACKSTORE / "attrib/is_nonrot").write_text("1")
    page = read_vpd_page(fd, VPD_BLOCK_DEVICE_CHARACTERISTICS)
    assert page[1] == VPD_BLOCK_DEVICE_CHARACTERISTICS and page[4:6] == b"\x00\x01"
    assert read_rotation_rate(fd) == 0
