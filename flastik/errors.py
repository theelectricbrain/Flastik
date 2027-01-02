"""Shared exceptions for Flastik."""


class FlastikError(Exception):
    """
    Raised for every error Flastik reports itself.

    Note: it derives from Exception, so code catching Exception -- as every
          Flastik release used to require -- keeps working unchanged.
    """
