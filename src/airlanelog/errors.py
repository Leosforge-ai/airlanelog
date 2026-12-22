"""Errors whose message is safe to show on a terminal.

Everything else is reported by type only, so no provider payload, path or row ever reaches
a log through an exception string.
"""


class SafeError(ValueError):
    """A refusal written by this project: its text contains no external data."""
