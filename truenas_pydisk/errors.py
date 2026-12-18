from __future__ import annotations

__all__ = ("CommandError",)


class CommandError(OSError):
    """A disk command that ended with an error status."""

    def __init__(self, message: str, *, status: int, reservation_conflict: bool, sense: bytes = b"") -> None:
        super().__init__(message)
        self.status = status
        self.reservation_conflict = reservation_conflict
        self.sense = sense
