"""Compatibility API matching uuid_utils.compat."""

from __future__ import annotations

from uuid import (
    NAMESPACE_DNS,
    NAMESPACE_OID,
    NAMESPACE_URL,
    NAMESPACE_X500,
    RESERVED_FUTURE,
    RESERVED_MICROSOFT,
    RESERVED_NCS,
    RFC_4122,
    UUID,
    getnode,
)

import uuid_utils

NIL = UUID("00000000-0000-0000-0000-000000000000")
MAX = UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")


def uuid1(node=None, clock_seq=None):
    return UUID(int=uuid_utils.uuid1(node, clock_seq).int)


def uuid3(namespace, name):
    return UUID(int=uuid_utils.uuid3(namespace, name).int)


def uuid4():
    return UUID(int=uuid_utils.uuid4().int)


def uuid5(namespace, name):
    return UUID(int=uuid_utils.uuid5(namespace, name).int)


def uuid6(node=None, timestamp=None):
    return UUID(int=uuid_utils.uuid6(node, timestamp).int)


def uuid7(timestamp=None, nanos=None):
    return UUID(int=uuid_utils.uuid7(timestamp, nanos).int)


def uuid8(bytes):
    return UUID(bytes=uuid_utils.uuid8(bytes).bytes)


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
    "getnode",
    "uuid1",
    "uuid3",
    "uuid4",
    "uuid5",
    "uuid6",
    "uuid7",
    "uuid8",
]
