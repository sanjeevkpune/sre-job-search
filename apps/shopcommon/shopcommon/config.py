"""Tiny env-var config helper (12-factor: config comes from the environment)."""
from __future__ import annotations

import os


def env(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.getenv(name, default)
    if required and not value:
        # Fail fast with a clear message: much easier to debug than a crash later.
        raise RuntimeError(f"required environment variable {name} is not set")
    return value


def env_float(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def env_int(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))
