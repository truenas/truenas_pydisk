from __future__ import annotations

from truenas_pydisk.scsi.inquiry import read_rotation_rate, read_vpd_page
from truenas_pydisk.scsi.reservation import (
    preempt_key,
    read_keys,
    read_reservation,
    register_ignore_key,
    register_new_key,
    reserve_key,
    update_key,
)
from truenas_pydisk.scsi.sgio import send_command

__all__ = (
    "preempt_key",
    "read_keys",
    "read_reservation",
    "read_rotation_rate",
    "read_vpd_page",
    "register_ignore_key",
    "register_new_key",
    "reserve_key",
    "send_command",
    "update_key",
)
