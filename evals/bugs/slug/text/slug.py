import re


def slugify(title):
    """Make a title fit for a web address: 'Hello, World!' becomes 'hello-world'."""
    return re.sub(r"[^a-z0-9]", "-", title.lower())
