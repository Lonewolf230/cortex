'''
    Flashcards: the make_flashcards tool, the review scheduling, and per-user isolation. Integration tests: they need the compose services
    running, and they create and delete their own accounts.
    Run: uv run pytest tests/test_flashcards.py
'''
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from cortex import flashcards
from cortex.api import api
from cortex.db import pool
from cortex.tools.tools import make_flashcards

HEADERS = {"X-Requested-With": "cortex"}
CARDS = [{"front": "What does CoALA stand for?", "back": "Cognitive Architectures for Language Agents", "source": "coala.pdf"},
         {"front": "What are the three memory types?", "back": "Working, episodic, semantic"}]


@pytest.fixture(scope="module")
def two_users():
    with TestClient(api):  # lifespan: tables
        clients = []
        for _ in range(2):
            c = TestClient(api, headers=HEADERS)
            email = f"cards-{uuid.uuid4().hex[:8]}@example.com"
            assert c.post("/auth/register", json={"email": email, "password": "Correct-horse-battery"}).status_code == 201
            clients.append((c, c.get("/auth/me").json()))
        yield clients
    with pool.connection() as conn:
        for _, user in clients:
            conn.execute("DELETE FROM decks WHERE user_id = %s", (user["id"],))  # the cards go with their deck
            conn.execute("DELETE FROM users WHERE id = %s", (user["id"],))


def run_tool(user, **args) -> str:
    return make_flashcards(config={"configurable": {"user_id": user["id"]}}, **args)


def test_the_tool_saves_a_deck_the_user_can_review(two_users):
    (client, user), _ = two_users
    assert "Saved 2 cards" in run_tool(user, title="CoALA", cards=CARDS)
    deck = next(d for d in client.get("/decks").json()["items"] if d["title"] == "CoALA")
    assert deck["cards"] == 2 and deck["due"] == 2  # new cards are due at once
    due = client.get(f"/decks/{deck['id']}/review").json()["items"]
    assert {c["front"] for c in due} == {c["front"] for c in CARDS}
    assert "fsrs" not in due[0]  # the scheduler's state stays on the server


def test_rating_moves_the_due_date(two_users):
    (client, user), _ = two_users
    run_tool(user, title="Rating", cards=CARDS[:1])
    deck = next(d for d in client.get("/decks").json()["items"] if d["title"] == "Rating")
    card = client.get(f"/decks/{deck['id']}/review").json()["items"][0]
    good = client.post(f"/cards/{card['id']}/review", json={"rating": 3})
    assert good.status_code == 200 and datetime.fromisoformat(good.json()["due"]) > datetime.now(timezone.utc)
    assert client.get(f"/decks/{deck['id']}/review").json()["items"] == []  # not due any more
    assert client.post(f"/cards/{card['id']}/review", json={"rating": 5}).status_code == 422  # only 1 to 4


def test_easy_pushes_a_card_further_than_again(two_users):
    (client, user), _ = two_users
    run_tool(user, title="Spacing", cards=CARDS)
    deck = next(d for d in client.get("/decks").json()["items"] if d["title"] == "Spacing")
    a, b = client.get(f"/decks/{deck['id']}/review").json()["items"]
    again = datetime.fromisoformat(client.post(f"/cards/{a['id']}/review", json={"rating": 1}).json()["due"])
    easy = datetime.fromisoformat(client.post(f"/cards/{b['id']}/review", json={"rating": 4}).json()["due"])
    assert easy > again


def test_bad_cards_are_refused_and_nothing_is_saved(two_users):
    (client, user), _ = two_users
    before = len(client.get("/decks").json()["items"])
    for bad in ([], [{"front": "", "back": "x"}], [{"front": "q", "back": "a" * 1001}], [{"front": "q", "back": "key sk-" + "a" * 40}],
                [{"front": "q", "back": "a"}] * (flashcards.MAX_PER_CALL + 1)):
        with pytest.raises(ValueError):
            run_tool(user, title="Bad", cards=bad)
    assert len(client.get("/decks").json()["items"]) == before


def test_adding_to_a_deck_that_is_not_yours_fails(two_users):
    (_, owner), (intruder, _) = two_users
    run_tool(owner, title="Private", cards=CARDS)
    deck_id = flashcards.list_decks(owner["id"])[0]["id"]
    with pytest.raises(ValueError):
        run_tool(two_users[1][1], title="x", cards=CARDS, deck_id=str(deck_id))
    with pytest.raises(ValueError):
        run_tool(owner, title="x", cards=CARDS, deck_id="not-a-uuid")


def test_users_cannot_see_or_change_each_others_cards(two_users):
    (a, owner), (b, _) = two_users
    run_tool(owner, title="Mine", cards=CARDS[:1])
    deck = next(d for d in a.get("/decks").json()["items"] if d["title"] == "Mine")
    card = a.get(f"/decks/{deck['id']}/cards").json()["items"][0]
    assert all(d["title"] != "Mine" for d in b.get("/decks").json()["items"])
    assert b.get(f"/decks/{deck['id']}/cards").status_code == 404
    assert b.get(f"/decks/{deck['id']}/review").status_code == 404
    assert b.post(f"/cards/{card['id']}/review", json={"rating": 3}).status_code == 404
    assert b.patch(f"/cards/{card['id']}", json={"front": "hijacked", "back": "x"}).status_code == 404
    assert b.delete(f"/cards/{card['id']}").status_code == 404
    assert b.delete(f"/decks/{deck['id']}").status_code == 404
    assert a.get(f"/decks/{deck['id']}/cards").json()["items"][0]["front"] == CARDS[0]["front"]  # untouched


def test_edit_and_delete(two_users):
    (client, user), _ = two_users
    run_tool(user, title="Editable", cards=CARDS[:1])
    deck = next(d for d in client.get("/decks").json()["items"] if d["title"] == "Editable")
    card = client.get(f"/decks/{deck['id']}/cards").json()["items"][0]
    assert client.patch(f"/cards/{card['id']}", json={"front": "New question", "back": "New answer"}).json()["front"] == "New question"
    assert client.delete(f"/cards/{card['id']}").status_code == 204
    assert client.delete(f"/decks/{deck['id']}").status_code == 204
    assert all(d["title"] != "Editable" for d in client.get("/decks").json()["items"])


def test_the_model_facing_tool_accepts_the_arguments_a_model_sends(two_users):
    '''
        Through the same wrapper the agent uses: the model sends plain dicts, and the config is injected by the graph.
    '''
    from langchain.tools import tool
    (client, user), _ = two_users
    out = tool(make_flashcards).invoke({"title": "Wrapped", "cards": CARDS}, config={"configurable": {"user_id": user["id"]}})
    assert "Saved 2 cards" in out
    assert any(d["title"] == "Wrapped" for d in client.get("/decks").json()["items"])
