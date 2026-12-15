'''
    Flashcards: decks of front/back cards that come back for review when the scheduler says they are due. The agent makes them with its
    make_flashcards tool; the user reviews and edits them through the API. Every function takes the user_id and only touches that user's rows.
    The scheduler is FSRS (the fsrs library): it runs when a card is rated, on that one card, and only writes the card's next due date.
'''
import uuid
from datetime import datetime, timezone

from fsrs import Card, Rating, Scheduler
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from cortex.db import pool
from cortex.guardrails import has_secret

MAX_CARDS = 2000  # per user
MAX_PER_CALL = 30  # per make_flashcards call: more is a sign of a runaway model, or of a document telling it to
LIMITS = {"title": 100, "front": 500, "back": 1000, "source": 300}  # keep in step with the CHECKs in schema.sql
CARD_COLUMNS = "id, deck_id, front, back, source, due, created_at"

scheduler = Scheduler()


class NotFound(Exception):
    pass


def _clean(text: str, field: str, required: bool = True) -> str:
    '''
        The text as it is stored. A ValueError says what is wrong; the agent gets that message back as a tool error.
    '''
    text = " ".join(str(text or "").split())
    if required and not text:
        raise ValueError(f"The {field} is empty.")
    if len(text) > LIMITS[field]:
        raise ValueError(f"The {field} is at most {LIMITS[field]} characters. Make it shorter.")
    if has_secret(text):
        raise ValueError(f"The {field} looks like it contains a secret, so nothing was saved.")
    return text


def _deck_owned(cur, user_id: str, deck_id: str) -> dict:
    row = cur.execute("SELECT id, title FROM decks WHERE id = %s AND user_id = %s", (deck_id, user_id)).fetchone()
    if row is None:
        raise NotFound("There is no deck with that id.")
    return row


def create(user_id: str, title: str, cards: list[dict], deck_id: str | None = None) -> dict:
    '''
        Saves the cards in a new deck, or in the user's deck deck_id. All or nothing: one bad card saves none.
        Returns {"deck_id", "title", "added"}.
    '''
    if not cards:
        raise ValueError("There are no cards.")
    if len(cards) > MAX_PER_CALL:
        raise ValueError(f"At most {MAX_PER_CALL} cards per call. Send fewer.")
    rows = [(_clean(c.get("front"), "front"), _clean(c.get("back"), "back"), _clean(c.get("source"), "source", required=False)) for c in cards]
    title = _clean(title, "title")
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        # shortcut: two saves at the same moment can pass this check together; the cap then stays off by a few cards at most
        if cur.execute("SELECT count(*) AS n FROM cards WHERE user_id = %s", (user_id,)).fetchone()["n"] + len(rows) > MAX_CARDS:
            raise ValueError(f"The limit is {MAX_CARDS} cards. Delete some first.")
        if deck_id is not None:
            try:
                deck = _deck_owned(cur, user_id, str(uuid.UUID(deck_id)))
            except (NotFound, ValueError) as e:  # a malformed id gets the same answer as an unknown one
                raise ValueError("There is no deck with that id.") from e
        else:
            deck = cur.execute("INSERT INTO decks (user_id, title) VALUES (%s, %s) RETURNING id, title", (user_id, title)).fetchone()
        for front, back, source in rows:
            card = Card()  # new: due now
            cur.execute("INSERT INTO cards (deck_id, user_id, front, back, source, fsrs, due) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (deck["id"], user_id, front, back, source, Jsonb(card.to_dict()), card.due))
    return {"deck_id": str(deck["id"]), "title": deck["title"], "added": len(rows)}


def list_decks(user_id: str) -> list[dict]:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(
            "SELECT d.id, d.title, d.created_at, count(c.id) AS cards, count(c.id) FILTER (WHERE c.due <= now()) AS due "
            "FROM decks d LEFT JOIN cards c ON c.deck_id = d.id WHERE d.user_id = %s GROUP BY d.id ORDER BY d.created_at DESC, d.id DESC",
            (user_id,)).fetchall()


def delete_deck(user_id: str, deck_id: str) -> bool:
    with pool.connection() as conn:
        return conn.execute("DELETE FROM decks WHERE id = %s AND user_id = %s", (deck_id, user_id)).rowcount > 0


def list_cards(user_id: str, deck_id: str) -> list[dict]:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        _deck_owned(cur, user_id, deck_id)
        return cur.execute(f"SELECT {CARD_COLUMNS} FROM cards WHERE deck_id = %s ORDER BY created_at, id", (deck_id,)).fetchall()


def due_cards(user_id: str, deck_id: str, limit: int = 20) -> list[dict]:
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        _deck_owned(cur, user_id, deck_id)
        return cur.execute(f"SELECT {CARD_COLUMNS} FROM cards WHERE deck_id = %s AND due <= now() ORDER BY due LIMIT %s", (deck_id, limit)).fetchall()


def review(user_id: str, card_id: str, rating: int) -> dict:
    '''
        Rates a card (1 Again, 2 Hard, 3 Good, 4 Easy) and returns it with its new due date.
    '''
    rating = Rating(rating)  # a ValueError for anything but 1 to 4
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(f"SELECT {CARD_COLUMNS}, fsrs FROM cards WHERE id = %s AND user_id = %s FOR UPDATE", (card_id, user_id)).fetchone()
        if row is None:
            raise NotFound("There is no card with that id.")
        card, _ = scheduler.review_card(Card.from_dict(row["fsrs"]), rating, datetime.now(timezone.utc))
        row["due"] = card.due
        cur.execute("UPDATE cards SET fsrs = %s, due = %s WHERE id = %s", (Jsonb(card.to_dict()), card.due, card_id))
    row.pop("fsrs")
    return row


def update_card(user_id: str, card_id: str, front: str, back: str) -> dict:
    front, back = _clean(front, "front"), _clean(back, "back")
    with pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(f"UPDATE cards SET front = %s, back = %s WHERE id = %s AND user_id = %s RETURNING {CARD_COLUMNS}", (front, back, card_id, user_id)).fetchone()
    if row is None:
        raise NotFound("There is no card with that id.")
    return row


def delete_card(user_id: str, card_id: str) -> bool:
    with pool.connection() as conn:
        return conn.execute("DELETE FROM cards WHERE id = %s AND user_id = %s", (card_id, user_id)).rowcount > 0
