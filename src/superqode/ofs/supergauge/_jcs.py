"""RFC 8785 JSON Canonicalization Scheme, vendored from SuperGauge conformance/check.py.

Source: https://github.com/SuperagenticAI/supergauge conformance/check.py at tag
checker-v0.4.0, commit c9778d4299f231b0498217a8311988f446b81dfb, where check.py has
sha256 68bc891ba8d79164f415841f3ae2f46ad0b74c7dc369e02b196a94ad2ef7e07f. The
canonicalizer is unchanged from 66cdab27. Apache-2.0; see LICENSE-APACHE-2.0.txt.
This copy may later be replaced by the pinned checker from SuperQode PR #71.
Copied unchanged apart from this header and imports: the constants MAX_SAFE_INTEGER, CanonicalizationError, _jcs_number, _JCS_ESCAPES,
_jcs_string, _utf16_key and jcs.
"""

from __future__ import annotations

import math

from typing import Any

MAX_SAFE_INTEGER = 2**53 - 1


class CanonicalizationError(ValueError):
    """A value cannot be represented in RFC 8785 canonical JSON."""


def _jcs_number(value: float | int) -> str:
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise CanonicalizationError(
                f"integer {value} is outside the IEEE 754 safe range"
            )
        return str(value)
    if not math.isfinite(value):
        raise CanonicalizationError("NaN and Infinity are not valid JSON")
    if value == 0:
        return "0"
    from decimal import Decimal

    sign = "-" if value < 0 else ""
    # repr() yields the shortest round-tripping digits, as ECMAScript requires.
    tup = Decimal(repr(abs(value))).as_tuple()
    digits = "".join(map(str, tup.digits)).rstrip("0") or "0"
    stripped = len("".join(map(str, tup.digits))) - len(digits)
    k = len(digits)
    n = k + tup.exponent + stripped  # value = 0.digits * 10^n
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        exp = n - 1
        mantissa = digits if k == 1 else digits[0] + "." + digits[1:]
        out = f"{mantissa}e{'+' if exp >= 0 else '-'}{abs(exp)}"
    return sign + out


_JCS_ESCAPES = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def _jcs_string(value: str) -> str:
    out = []
    for ch in value:
        if ch in _JCS_ESCAPES:
            out.append(_JCS_ESCAPES[ch])
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _utf16_key(key: str) -> list[int]:
    return list(key.encode("utf-16-be"))


def jcs(value: Any) -> bytes:
    """RFC 8785 JSON Canonicalization Scheme, UTF-8 encoded."""

    def enc(node: Any) -> str:
        if node is None:
            return "null"
        if node is True:
            return "true"
        if node is False:
            return "false"
        if isinstance(node, (int, float)):
            return _jcs_number(node)
        if isinstance(node, str):
            return _jcs_string(node)
        if isinstance(node, (list, tuple)):
            return "[" + ",".join(enc(v) for v in node) + "]"
        if isinstance(node, dict):
            for key in node:
                if not isinstance(key, str):
                    raise CanonicalizationError(f"object key {key!r} is not a string")
            keys = sorted(node, key=_utf16_key)
            return "{" + ",".join(_jcs_string(k) + ":" + enc(node[k]) for k in keys) + "}"
        raise CanonicalizationError(f"{type(node).__name__} is not a JSON value")

    return enc(value).encode("utf-8")
