from __future__ import annotations

import dataclasses

from truenas_pydisk.constants import PARTITION_TYPE_NAMES

__all__ = ("GptPartition", "GptTable")


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class GptPartition:
    """A GPT partition. Each GUID is a lowercase string in the form that `str(uuid.UUID(...))` gives."""

    number: int
    type_guid: str
    unique_guid: str
    first_lba: int
    last_lba: int
    attributes: int = 0
    name: str = ""

    @property
    def type_name(self) -> str:
        return PARTITION_TYPE_NAMES.get(self.type_guid, "UNKNOWN")


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class GptTable:
    """A GPT. The partitions are in the order of their numbers."""

    disk_guid: str
    first_usable_lba: int
    last_usable_lba: int
    partitions: tuple[GptPartition, ...]
