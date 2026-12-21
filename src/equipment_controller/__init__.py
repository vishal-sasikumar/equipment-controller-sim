"""Simulated semiconductor-style equipment controller (no hardware)."""

import logging

__version__ = "0.1.0"

# Stay silent unless the program using this package sets up logging.
logging.getLogger(__name__).addHandler(logging.NullHandler())
