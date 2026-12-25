def money(cents):
    """1234567 cents is '$12,345.67'."""
    return f"${cents // 100:,}.{cents % 100}"
