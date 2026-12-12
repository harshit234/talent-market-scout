"""Classify wrapped SDK failures without copying messages, URLs or payloads."""

import time

LABELS = {
    400: "invalid_request",
    401: "authentication",
    403: "permission",
    404: "not_found",
    408: "timeout",
    429: "rate_limit",
    500: "internal",
    502: "gateway",
    503: "unavailable",
    504: "timeout",
}
CATEGORIES = frozenset(LABELS.values()) | {"connection", "unknown", "quota", "schema"}


def classify(exc: BaseException) -> str:
    current: BaseException | None = exc
    for _ in range(5):
        if current is None:
            break
        code = getattr(current, "code", None) or getattr(current, "status_code", None)
        if isinstance(code, int) and code in LABELS:
            if code == 429 and "perday" in str(current).casefold():
                return "quota"
            if code == 400 and "schema" in str(current).casefold():
                return "schema"
            return LABELS[code]
        if isinstance(current, TimeoutError) or type(current).__name__ in {
            "ReadTimeout",
            "ConnectTimeout",
            "GoogleTimeoutError",
        }:
            return "timeout"
        if isinstance(current, ConnectionError) or type(current).__name__ in {
            "ConnectError",
            "GoogleConnectionError",
        }:
            return "connection"
        current = current.__cause__ or current.__context__
    return "unknown"


def retry_transient(category: str, attempt: int) -> bool:
    if attempt != 1 or category not in {
        "unavailable",
        "gateway",
        "internal",
        "timeout",
        "connection",
    }:
        return False
    time.sleep(2)
    return True
