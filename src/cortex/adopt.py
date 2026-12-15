'''
    One-off: gives the data made before accounts existed (everything under the dev user "test_user") to a real account.
    Run once after registering: uv run python -m cortex.adopt you@example.com
    Then set VAULT_OWNER_EMAIL to the same address in .env, so that account owns the Obsidian vault too.
'''
import sys

from cortex import users
from cortex.config import DEV_USER
from cortex.db import pool
from cortex.settings import settings
from cortex.utils.store import store

TABLES = ("conversations", "documents", "memories", "decks", "cards")


def main(email: str) -> None:
    if (user := users.by_email(email.strip().lower())) is None:
        sys.exit(f"No account for {email}. Register it in the app first.")
    new_id = str(user["id"])
    with pool.connection() as conn:
        for table in TABLES:
            print(f"{table}: {conn.execute(f'UPDATE {table} SET user_id = %s WHERE user_id = %s', (new_id, DEV_USER)).rowcount} rows")
    moved = 0
    for chunk in store.collection.iterator():  # the chunks in Weaviate carry the user_id too
        if chunk.properties.get("user_id") == DEV_USER:
            store.collection.data.update(uuid=chunk.uuid, properties={"user_id": new_id})
            moved += 1
    print(f"{settings.COLLECTION} chunks: {moved}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m cortex.adopt EMAIL")
    main(sys.argv[1])
