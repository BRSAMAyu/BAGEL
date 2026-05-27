from bagel.schemas.base import utc_ms


def now_ms() -> int:
    return utc_ms()
