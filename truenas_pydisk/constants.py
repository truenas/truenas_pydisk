from __future__ import annotations

from types import MappingProxyType

__all__ = (
    "BIOS_BOOT_PARTITION_GUID",
    "BLKGETSIZE64",
    "BLKPG",
    "BLKPG_DEVNAMELTH",
    "BLKPG_RESIZE_PARTITION",
    "BLKPG_VOLNAMELTH",
    "BLKPBSZGET",
    "BLKRRPART",
    "BLKSSZGET",
    "BLK_MAX_BLOCK_SIZE",
    "EFI_SYSTEM_PARTITION_GUID",
    "LEGACY_BIOS_BOOTABLE_ATTRIBUTE",
    "PARTITION_TYPE_NAMES",
    "ZFS_FREEBSD_PARTITION_GUID",
    "ZFS_LINUX_PARTITION_GUID",
)

# The ioctl numbers are from include/uapi/linux/fs.h. BLKRRPART is _IO(0x12, 95), BLKSSZGET is _IO(0x12, 104),
# BLKPG is _IO(0x12, 105), BLKPBSZGET is _IO(0x12, 123) and BLKGETSIZE64 is _IOR(0x12, 114, size_t) with an 8-byte
# size_t.
BLKSSZGET = 0x1268
BLKPG = 0x1269
BLKPBSZGET = 0x127B
BLKRRPART = 0x125F
BLKGETSIZE64 = 0x80081272

# The BLKPG operation and the name sizes in struct blkpg_partition are from include/uapi/linux/blkpg.h.
BLKPG_RESIZE_PARTITION = 3
BLKPG_DEVNAMELTH = 64
BLKPG_VOLNAMELTH = 64

# The largest logical block size that the kernel supports, from include/linux/blkdev.h.
BLK_MAX_BLOCK_SIZE = 64 * 1024

BIOS_BOOT_PARTITION_GUID = "21686148-6449-6e6f-744e-656564454649"
EFI_SYSTEM_PARTITION_GUID = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
ZFS_LINUX_PARTITION_GUID = "6a898cc3-1dd2-11b2-99a6-080020736631"
ZFS_FREEBSD_PARTITION_GUID = "516e7cba-6ecf-11d6-8ff8-00022d09712b"

# Bit 2 of the GPT partition attributes, from the UEFI specification.
LEGACY_BIOS_BOOTABLE_ATTRIBUTE = 1 << 2

PARTITION_TYPE_NAMES = MappingProxyType(
    {
        BIOS_BOOT_PARTITION_GUID: "BIOS Boot Partition",
        EFI_SYSTEM_PARTITION_GUID: "EFI System Partition",
        ZFS_LINUX_PARTITION_GUID: "ZFS",
        ZFS_FREEBSD_PARTITION_GUID: "ZFS",
    }
)
