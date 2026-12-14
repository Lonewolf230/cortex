'''
    The documents table: one row per uploaded file and where it is in the pipeline
    (pending_upload -> uploaded -> processing -> ready | failed). The worker moves the status; the API creates and reads rows.
'''
import re
import uuid
from pathlib import Path

from psycopg.rows import dict_row

from cortex.agent_lg import pool

COLUMNS = "id, filename, content_type, size_bytes, status, error, chunk_count, created_at, updated_at"  # s3_key stays internal


def file_id(doc: dict) -> str:
    '''
        The id the document's chunks carry in Weaviate. The id part does not change when the file is renamed, and
        one delete_file call removes every chunk. It ends in the file name, so the parser sees the extension and a source reads as a name.
    '''
    return f"documents/{doc['id']}/{Path(doc['s3_key']).name}"


def _safe_name(filename: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name).lstrip(".")[-100:] or "file"


def create(user_id: str, filename: str, content_type: str, size_bytes: int) -> dict:
    '''
        Inserts the row before the upload exists: the id has to be known to build the S3 key. Returns the row with its s3_key.
    '''
    document_id = uuid.uuid4()
    key = f"{user_id}/{document_id}/{_safe_name(filename)}"  # built on the server; the client's filename is never a path
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            f"INSERT INTO documents (id, user_id, filename, content_type, size_bytes, s3_key) VALUES (%s, %s, %s, %s, %s, %s) RETURNING {COLUMNS}, s3_key",
            (document_id, user_id, filename, content_type, size_bytes, key)).fetchone()


def get(document_id: uuid.UUID, user_id: str) -> dict | None:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(f"SELECT {COLUMNS}, s3_key FROM documents WHERE id = %s AND user_id = %s", (document_id, user_id)).fetchone()


def list_documents(user_id: str, page: int, page_size: int) -> tuple[list[dict], int]:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        total = cur.execute("SELECT count(*) AS n FROM documents WHERE user_id = %s", (user_id,)).fetchone()["n"]
        rows = cur.execute(
            f"SELECT {COLUMNS} FROM documents WHERE user_id = %s ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
            (user_id, page_size, (page - 1) * page_size)).fetchall()
    return rows, total


def delete(document_id: uuid.UUID, user_id: str) -> None:
    with pool.connection() as conn:
        conn.execute("DELETE FROM documents WHERE id = %s AND user_id = %s", (document_id, user_id))


def start(s3_key: str) -> dict | None:
    '''
        The worker takes a document: it becomes `processing`. Returns its row, or None when there is nothing to do
        (the row was deleted, or it is already ready or failed). A redelivered message finds it `processing` and takes it again.
    '''
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            f"UPDATE documents SET status = 'processing', updated_at = now() WHERE s3_key = %s AND status IN ('pending_upload', 'uploaded', 'processing') RETURNING {COLUMNS}, s3_key, user_id",
            (s3_key,)).fetchone()


def finish(document_id: uuid.UUID, status: str, chunk_count: int | None = None, error: str | None = None) -> bool:
    '''
        Sets the final status. False when the row is gone: the user deleted the document while it was processing.
    '''
    with pool.connection() as conn:
        return conn.execute(
            "UPDATE documents SET status = %s, chunk_count = %s, error = %s, updated_at = now() WHERE id = %s",
            (status, chunk_count, error, document_id)).rowcount > 0
