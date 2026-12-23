from __future__ import annotations

__all__ = ("read_bytes", "read_celsius", "read_int", "read_text")


def read_text(path: str) -> str | None:
    """Return the text of the file `path` without the spaces at the ends, or `None` when it cannot be read."""
    try:
        with open(path) as f:
            return f.read().strip()
    except (OSError, ValueError):
        return None


def read_bytes(path: str) -> bytes | None:
    """Return the bytes of the file `path`, or `None` when it cannot be read."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def read_int(path: str, default: int) -> int:
    """Return the number in the sysfs file `path`, or `default` when the file has no number."""
    try:
        return int(read_text(path) or "")
    except ValueError:
        return default


def read_celsius(path: str) -> float | None:
    """Return the millidegrees Celsius in the sysfs file `path` as degrees, or `None` when the file has no number."""
    try:
        return int(read_text(path) or "") / 1000
    except ValueError:
        return None
