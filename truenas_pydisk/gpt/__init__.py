from __future__ import annotations

from truenas_pydisk.gpt.layout import data_disk_table, data_partition_size
from truenas_pydisk.gpt.read import read_gpt
from truenas_pydisk.gpt.types import GptPartition, GptTable
from truenas_pydisk.gpt.write import check_table, write_gpt

__all__ = (
    "GptPartition",
    "GptTable",
    "check_table",
    "data_disk_table",
    "data_partition_size",
    "read_gpt",
    "write_gpt",
)
