"""Domain enumerations."""

from enum import StrEnum


class UserStatus(StrEnum):
    """Lifecycle of an account.

    PENDING users are retained as re-engagement targets for reminder campaigns.
    """

    PENDING = "PENDING"
    ACTIVE = "ACTIVE"


class CodeCheck(StrEnum):
    """Outcome of consuming a verification code (ephemeral, in Redis under a TTL).

    * ``OK`` — matched and consumed (single-use, deleted in the same op);
    * ``INVALID`` — a code is present but the supplied one is wrong;
    * ``EXPIRED`` — nothing stored (TTL elapsed or already consumed).
    """

    OK = "ok"
    INVALID = "invalid"
    EXPIRED = "expired"
