"""Database access. One connection string, one place."""

from __future__ import annotations

import os

import psycopg

DEFAULT_URL = "postgresql://docqa:docqa@localhost:5432/docqa"


def connect() -> psycopg.Connection:
    # Fail fast: without a timeout a dead database hangs the CLI for minutes
    # before the error path in __main__ can print anything.
    return psycopg.connect(
        os.environ.get("DATABASE_URL", DEFAULT_URL), autocommit=True, connect_timeout=5
    )
