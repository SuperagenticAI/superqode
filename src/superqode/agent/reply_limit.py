"""Clamp a reply limit so input plus max_tokens stays inside a known window.

Harbor's metering proxy fills the model's longest reply when a harness sends
no limit. On a strict route that refuses input + max_tokens past the window,
that fill becomes HTTP 400. Callers that know the window should send a limit
that leaves a safety margin under the window.
"""

from __future__ import annotations

# Room kept free under the window after the estimated prompt. Pi uses 4,096.
# The leaderboard's strict-route note uses about 10,000. 8,192 sits between
# those and matches the margin called out for Harbor prep.
REPLY_SAFETY_MARGIN = 8192


def clamp_max_output_tokens(
    requested: int | None,
    *,
    context_window: int,
    estimated_input_tokens: int,
    safety_margin: int = REPLY_SAFETY_MARGIN,
) -> int | None:
    """Return the reply limit to send, or None when the window is unknown.

    A positive ``context_window`` always produces a positive limit. When
    ``requested`` is None, the result is the room left in the window, so a
    proxy cannot substitute the model's full reply length.
    """
    try:
        window = int(context_window)
    except (TypeError, ValueError):
        return _positive(requested)
    if window <= 0:
        return _positive(requested)

    try:
        estimated = int(estimated_input_tokens)
    except (TypeError, ValueError):
        estimated = 0
    estimated = max(0, estimated)
    try:
        margin = int(safety_margin)
    except (TypeError, ValueError):
        margin = REPLY_SAFETY_MARGIN
    margin = max(0, margin)

    room = window - estimated - margin
    if room < 1:
        room = max(1, window - estimated - 1)
    room = max(1, room)

    limit = _positive(requested)
    if limit is None:
        return room
    return min(limit, room)


def _positive(value: int | None) -> int | None:
    try:
        parsed = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None
