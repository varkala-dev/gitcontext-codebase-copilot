"""Pure billing decisions for the synthetic Parcelbook codebase."""

REFUND_WINDOW_DAYS = 30
SETTLEMENT_RETRY_LIMIT = 3


def refund_window_open(days_since_delivery: int) -> bool:
    """A delivered item stays eligible through day 30, inclusive."""
    return 0 <= days_since_delivery <= REFUND_WINDOW_DAYS


def refund_amount_cents(paid_cents: int, shipping_cents: int, broken: bool) -> int:
    """Include shipping only when the item arrived broken."""
    if paid_cents < 0 or not 0 <= shipping_cents <= paid_cents:
        raise ValueError("Expected non-negative and consistent cents")
    return paid_cents if broken else paid_cents - shipping_cents


def settlement_retry_delay_seconds(attempt: int) -> int | None:
    """Back off 5, 10, and 20 seconds, then stop after three retries."""
    if not 1 <= attempt <= SETTLEMENT_RETRY_LIMIT:
        return None
    return 5 * (2 ** (attempt - 1))
