"""Pure Python compatibility shim for environments without uuid_utils DLL.

This module mimics the minimal public API used by langchain/langgraph.
"""

from __future__ import annotations

import os
import random
import time
from uuid import (
    NAMESPACE_DNS,
    NAMESPACE_OID,
    NAMESPACE_URL,
    NAMESPACE_X500,
    RESERVED_FUTURE,
    RESERVED_MICROSOFT,
    RESERVED_NCS,
    RFC_4122,
    SafeUUID,
    UUID,
    getnode,
    uuid1 as _uuid1,
    uuid3 as _uuid3,
    uuid4 as _uuid4,
    uuid5 as _uuid5,
)

__version__ = "0.0.0-local-shim"
NIL = UUID("00000000-0000-0000-0000-000000000000")
MAX = UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")


def reseed_rng() -> None:
    random.seed(os.urandom(16))


def uuid1(node=None, clock_seq=None) -> UUID:
    return _uuid1(node=node, clock_seq=clock_seq)


def uuid3(namespace: UUID, name: str) -> UUID:
    return _uuid3(namespace, name)


def uuid4() -> UUID:
    return _uuid4()


def uuid5(namespace: UUID, name: str) -> UUID:
    return _uuid5(namespace, name)


def uuid6(node=None, timestamp=None) -> UUID:
    # Best-effort fallback: preserve API shape.
    _ = (node, timestamp)
    return _uuid4()


def uuid7(timestamp=None, nanos=None) -> UUID:
    # Python 3.13+ may provide native uuid7.
    if hasattr(__import__("uuid"), "uuid7"):
        if timestamp is None and nanos is None:
            return __import__("uuid").uuid7()
        return __import__("uuid").uuid7()
    _ = (timestamp, nanos)
    return _uuid4()


def uuid8(bytes) -> UUID:
    if isinstance(bytes, (bytes, bytearray)) and len(bytes) == 16:
        return UUID(bytes=bytes)
    return _uuid4()


if hasattr(os, "fork"):
    os.register_at_fork(after_in_child=reseed_rng)


__all__ = [
    "MAX",
    "NAMESPACE_DNS",
    "NAMESPACE_OID",
    "NAMESPACE_URL",
    "NAMESPACE_X500",
    "NIL",
    "RESERVED_FUTURE",
    "RESERVED_MICROSOFT",
    "RESERVED_NCS",
    "RFC_4122",
    "UUID",
    "SafeUUID",
    "__version__",
    "getnode",
    "reseed_rng",
    "uuid1",
    "uuid3",
    "uuid4",
    "uuid5",
    "uuid6",
    "uuid7",
    "uuid8",
]
