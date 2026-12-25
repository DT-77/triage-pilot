"""Refunds for orders that were paid with a discount. All amounts are in cents."""


def net_total(total, discount):
    """What the customer really paid."""
    return total - discount


def refund(total, discount, items, returned):
    """The refund for some of the items in an order."""
    return net_total(total, discount) * returned // items
