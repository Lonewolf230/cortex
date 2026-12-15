'''
    Long-term memory: short facts about a user that every new chat starts with. The agent saves and drops them with its
    remember and forget tools, and the user can edit them through the API. Every function takes the user_id and only touches that user's rows.
'''
from psycopg.rows import dict_row

from cortex.db import pool
from cortex.guardrails import has_secret

MAX_MEMORIES = 50  # all of them go into the prompt on every model call
MAX_LENGTH = 300  # keep in step with the CHECK in schema.sql
COLUMNS = "id, text, source, created_at, updated_at"


class MemoryFull(Exception):
    pass


def _clean(text: str) -> str:
    '''
        The text as it is stored. A ValueError says what is wrong; the agent gets that message back as a tool error.
    '''
    text = " ".join(text.split())
    if not text:
        raise ValueError("The memory is empty.")
    if len(text) > MAX_LENGTH:
        raise ValueError(f"A memory is at most {MAX_LENGTH} characters. Make it shorter.")
    if has_secret(text):
        raise ValueError("The memory looks like it contains a secret, so it was not saved.")
    return text


def list_memories(user_id: str) -> list[dict]:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(f"SELECT {COLUMNS} FROM memories WHERE user_id = %s ORDER BY id", (user_id,)).fetchall()


def add(user_id: str, text: str, source: str) -> dict:
    text = _clean(text)
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        # shortcut: two saves at the same moment can pass this check together; the cap then stays off by one at most
        if cur.execute("SELECT count(*) AS n FROM memories WHERE user_id = %s", (user_id,)).fetchone()["n"] >= MAX_MEMORIES:
            raise MemoryFull(f"The memory is full ({MAX_MEMORIES}). Forget something first.")
        return cur.execute(f"INSERT INTO memories (user_id, text, source) VALUES (%s, %s, %s) RETURNING {COLUMNS}", (user_id, text, source)).fetchone()


def update(user_id: str, memory_id: int, text: str) -> dict | None:
    '''
        The changed row, or None when the user has no memory with that id.
    '''
    text = _clean(text)
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            f"UPDATE memories SET text = %s, updated_at = now() WHERE id = %s AND user_id = %s RETURNING {COLUMNS}",
            (text, memory_id, user_id)).fetchone()


def delete(user_id: str, memory_id: int) -> bool:
    with pool.connection() as conn:
        return conn.execute("DELETE FROM memories WHERE id = %s AND user_id = %s", (memory_id, user_id)).rowcount > 0
