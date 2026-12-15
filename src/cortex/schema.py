'''
    Creates the app's tables when they are missing. The API and the worker both call it at startup, whichever comes first.
'''
from pathlib import Path

from psycopg import ClientCursor

from cortex.db import pool, schema_lock

SCHEMA = Path(__file__).with_name("schema.sql")


def init() -> None:
    with schema_lock(), pool.connection() as conn:
        # a plain cursor: the script holds several statements, which a prepared query does not allow
        ClientCursor(conn).execute(SCHEMA.read_text())
