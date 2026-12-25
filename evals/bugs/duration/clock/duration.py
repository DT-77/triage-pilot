UNITS = {"h": 3600, "m": 60, "s": 1}


def parse_duration(text):
    """Seconds in a text such as '1h30m'."""
    total = 0
    number = ""
    for char in text:
        if char.isdigit():
            number += char
        else:
            total = int(number) * UNITS[char]
            number = ""
    return total
