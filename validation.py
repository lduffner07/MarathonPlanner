"""Shared input checks for runner profiles and training calculations."""

import math


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _validate_integer(value, name, minimum):
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be a whole number.")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")


def _validate_positive_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number.")
    if value <= 0 or not math.isfinite(value):
        raise ValueError(f"{name} must be finite and greater than zero.")


def _validate_choice(value, name, choices):
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string.")
    if value not in choices:
        raise ValueError(f"Invalid {name}: {value!r}.")
