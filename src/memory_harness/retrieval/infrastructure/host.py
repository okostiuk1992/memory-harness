"""Describe the Python, SQLite, and host that run a screen."""

import platform
import sqlite3
from typing import Any


def host_facts() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "host": [platform.system(), platform.machine()],
    }
