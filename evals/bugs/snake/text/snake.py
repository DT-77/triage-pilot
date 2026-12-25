import re


def snake(name):
    """'userName' becomes 'user_name', and 'HTTPServer' becomes 'http_server'."""
    return re.sub(r"(?<!^)([A-Z])", r"_\1", name).lower()
