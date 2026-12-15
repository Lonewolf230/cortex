'''
    The one Postgres connection pool, shared by the checkpointer, the history, documents and memory tables.
'''
import atexit
import time
from contextlib import contextmanager

from psycopg_pool import ConnectionPool

from cortex.settings import settings

pool = ConnectionPool(settings.POSTGRES_DB_URI.get_secret_value(), kwargs={
    "autocommit": True,
    "prepare_threshold": 0,
}, open=True)

atexit.register(pool.close)


@contextmanager
def schema_lock():
    '''
        Processes starting on an empty database take turns creating tables. A session lock, not a transaction one:
        the checkpointer runs CREATE INDEX CONCURRENTLY, which waits for every open transaction, including ours. For the same reason
        a waiter polls with try_lock: a blocked lock statement is an open transaction too, and the holder would wait for it.
    '''
    with pool.connection() as conn:  # autocommit, so no transaction is open while the lock is held
        while not conn.execute("SELECT pg_try_advisory_lock(%s)", (7_260_001,)).fetchone()[0]:  # any number every process uses
            time.sleep(0.2)
        try:
            yield
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (7_260_001,))
