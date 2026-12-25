def chunks(items, size):
    """Cut a list into pieces of the given size. The last piece may be shorter."""
    return [items[i * size:(i + 1) * size] for i in range(len(items) // size)]
