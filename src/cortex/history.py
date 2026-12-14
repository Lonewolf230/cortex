'''
    Chat history for the UI: the conversations and messages tables. The agent never reads these. It reads the checkpointer,
    which compaction shortens; this keeps what the user saw: their messages and the final answers.
'''
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from cortex.agent_lg import pool


def claim(thread_id: str, user_id: str, title: str) -> bool:
    '''
        Creates the conversation for this user, or confirms it is already theirs. False when another user owns the thread.
    '''
    with pool.connection() as conn:
        row = conn.execute(
            """INSERT INTO conversations (thread_id, user_id, title) VALUES (%s, %s, %s)
               ON CONFLICT (thread_id) DO UPDATE SET updated_at = now() WHERE conversations.user_id = EXCLUDED.user_id
               RETURNING thread_id""",
            (thread_id, user_id, " ".join(title.split())[:60])).fetchone()
    return row is not None


def owns(thread_id: str, user_id: str) -> bool:
    with pool.connection() as conn:
        return conn.execute("SELECT 1 FROM conversations WHERE thread_id = %s AND user_id = %s", (thread_id, user_id)).fetchone() is not None


def add_message(thread_id: str, role: str, content: str, meta: dict | None = None) -> None:
    with pool.connection() as conn, conn.transaction():
        conn.execute("INSERT INTO messages (thread_id, role, content, meta) VALUES (%s, %s, %s, %s)", (thread_id, role, content, Jsonb(meta or {})))
        conn.execute("UPDATE conversations SET updated_at = now() WHERE thread_id = %s", (thread_id,))


def list_conversations(user_id: str, page: int, page_size: int) -> tuple[list[dict], int]:
    '''
        One page of the user's conversations, newest first, and the total number of conversations.
    '''
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        total = cur.execute("SELECT count(*) AS n FROM conversations WHERE user_id = %s", (user_id,)).fetchone()["n"]
        rows = cur.execute(
            "SELECT thread_id, title, created_at, updated_at FROM conversations WHERE user_id = %s ORDER BY updated_at DESC, thread_id DESC LIMIT %s OFFSET %s",
            (user_id, page_size, (page - 1) * page_size)).fetchall()
    return rows, total


def list_messages(thread_id: str, page: int, page_size: int) -> tuple[list[dict], int]:
    '''
        One page of a conversation, oldest first (page 1 is the start of the chat), and the total number of messages.
    '''
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        total = cur.execute("SELECT count(*) AS n FROM messages WHERE thread_id = %s", (thread_id,)).fetchone()["n"]
        rows = cur.execute(
            "SELECT id, role, content, meta, created_at FROM messages WHERE thread_id = %s ORDER BY id LIMIT %s OFFSET %s",
            (thread_id, page_size, (page - 1) * page_size)).fetchall()
    return rows, total
