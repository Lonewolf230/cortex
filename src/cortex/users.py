'''
    The users table: who can sign in. A user's id, as text, is the user_id every other table stores.
'''
import uuid

from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from cortex.config import DEV_USER
from cortex.db import pool
from cortex.settings import settings

COLUMNS = "id, email, password_hash, created_at"


def create(email: str, password_hash: str) -> dict | None:
    '''
        The new row, or None when the email already has an account.
    '''
    try:
        with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            return cur.execute(f"INSERT INTO users (email, password_hash) VALUES (%s, %s) RETURNING {COLUMNS}", (email, password_hash)).fetchone()
    except UniqueViolation:
        return None


def by_email(email: str) -> dict | None:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(f"SELECT {COLUMNS} FROM users WHERE email = %s", (email,)).fetchone()


def get(user_id: str) -> dict | None:
    try:
        uuid.UUID(user_id)  # older data uses the text id "test_user", which is not an account
    except ValueError:
        return None
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(f"SELECT {COLUMNS} FROM users WHERE id = %s", (user_id,)).fetchone()


def vault_owner() -> str:
    '''
        The user_id that owns the Obsidian vault: only that account can use the note tools, and its chunks carry that id.
        Until VAULT_OWNER_EMAIL names a registered account, the vault stays with the dev user.
    '''
    email = settings.VAULT_OWNER_EMAIL.strip().lower()
    return str(user["id"]) if email and (user := by_email(email)) else DEV_USER
