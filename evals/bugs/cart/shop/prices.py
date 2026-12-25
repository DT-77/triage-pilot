def with_discount(price, percent):
    """The price after taking off some percent."""
    return round(price * (100 - percent) / 100, 2)
