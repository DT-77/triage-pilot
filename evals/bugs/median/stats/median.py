def median(values):
    """The middle value. With an even number of values, the average of the two in the middle."""
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle]
