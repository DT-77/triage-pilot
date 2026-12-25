from .prices import with_discount


def total(lines, percent=0):
    """What to pay. lines holds (price, quantity) pairs."""
    full = sum(price * quantity for price, quantity in lines)
    return with_discount(percent, full) if percent else full
