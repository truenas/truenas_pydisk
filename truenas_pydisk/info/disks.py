from __future__ import annotations

import os
import re

__all__ = ("ISCSI_SESSION", "WHOLE_DISK", "is_disk", "list_disks")

WHOLE_DISK = re.compile(r"(sd|vd|xvd)[a-z]+|nvme\d+n\d+|pmem\d+")
ISCSI_SESSION = re.compile(r"/session\d+/")


def is_disk(name: str) -> bool:
    """Return `True` when `name` is a whole disk that is not on an iSCSI session of this host."""
    if WHOLE_DISK.fullmatch(name) is None:
        return False
    try:
        return ISCSI_SESSION.search(os.readlink(f"/sys/block/{name}")) is None
    except OSError:
        # A disk that is not in sysfs, for example after a remove event, has only its name to go by.
        return True


def list_disks() -> tuple[str, ...]:
    """Return the names of the whole disks in sysfs that are not on an iSCSI session of this host."""
    return tuple(name for name in os.listdir("/sys/block") if is_disk(name))
