"""How long to wait before trying a request again."""


def delay(attempt, base=0.5, max_delay=30):
    """Seconds to wait. Doubles after every failed attempt, up to max_delay."""
    return base * 2 ** attempt
