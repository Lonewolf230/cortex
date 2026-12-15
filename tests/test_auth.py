'''
    Sign-in, session revocation and per-user isolation. These are integration tests: they need the compose services (Postgres, Redis,
    Weaviate, LocalStack) running, and they create and delete their own accounts.
    Run: uv run pytest tests/test_auth.py
'''
import time
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

from cortex import auth, memory
from cortex.api import api
from cortex.db import pool
from cortex.settings import settings
from cortex.tools import obsidian

PASSWORD = "Correct-horse-battery"  # meets the rules for a new password
HEADERS = {"X-Requested-With": "cortex"}  # the marker the API asks of every write


@pytest.fixture(scope="module")
def made():
    '''
        Emails of the accounts a test made, so they are removed with their data afterwards.
    '''
    emails = []
    with TestClient(api):  # runs the lifespan, which creates the tables
        yield emails
    with pool.connection() as conn:
        for email in emails:
            if row := conn.execute("SELECT id FROM users WHERE email = %s", (email,)).fetchone():
                for table in ("memories", "documents", "conversations"):
                    conn.execute(f"DELETE FROM {table} WHERE user_id = %s", (str(row[0]),))
                conn.execute("DELETE FROM users WHERE id = %s", (row[0],))


def signed_up(made) -> tuple[TestClient, str]:
    client = TestClient(api, headers=HEADERS)
    email = f"t-{uuid.uuid4().hex[:10]}@example.com"
    made.append(email)
    assert client.post("/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
    return client, email


def test_register_sets_httponly_cookies_and_me_works(made):
    client, email = signed_up(made)
    set_cookie = " ".join(h for h in client.post("/auth/login", json={"email": email, "password": PASSWORD}).headers.get_list("set-cookie"))
    assert "cortex_access=" in set_cookie and "cortex_refresh=" in set_cookie
    assert set_cookie.lower().count("httponly") == 2
    assert client.get("/auth/me").json()["email"] == email


def test_protected_routes_need_the_cookie(made):
    assert TestClient(api).get("/documents").status_code == 401
    client, _ = signed_up(made)
    assert client.get("/documents").status_code == 200


def test_writes_need_the_marker_header(made):
    client, _ = signed_up(made)
    assert client.post("/memories", json={"text": "x"}, headers={"X-Requested-With": ""}).status_code == 403


def test_wrong_password_is_refused_the_same_way_as_an_unknown_email_and_then_rate_limited(made):
    _, email = signed_up(made)
    anon = TestClient(api, headers=HEADERS)
    wrong = anon.post("/auth/login", json={"email": email, "password": "not the password"})
    unknown = anon.post("/auth/login", json={"email": "nobody-here@example.com", "password": "not the password"})
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    for _ in range(auth.MAX_FAILS):
        anon.post("/auth/login", json={"email": email, "password": "still wrong"})
    assert anon.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 429  # even the right one waits


def test_tampered_and_expired_tokens_are_refused(made):
    client, _ = signed_up(made)
    claims = jwt.decode(client.cookies["cortex_access"], settings.JWT_SECRET.get_secret_value(), algorithms=["HS256"])
    forged = jwt.encode(claims, "another secret", algorithm="HS256")
    expired = jwt.encode({**claims, "exp": int(time.time()) - 5}, settings.JWT_SECRET.get_secret_value(), algorithm="HS256")
    for token in (forged, expired):
        other = TestClient(api, headers=HEADERS, cookies={"cortex_access": token})
        assert other.get("/auth/me").status_code == 401


def test_refresh_rotates_and_a_replayed_token_ends_the_session(made, monkeypatch):
    client, _ = signed_up(made)
    first = client.cookies["cortex_refresh"]
    assert client.post("/auth/refresh").status_code == 200
    second = client.cookies["cortex_refresh"]
    assert first != second
    monkeypatch.setattr(auth, "GRACE", 0)  # a replay now counts as theft, not as two tabs
    thief = TestClient(api, headers=HEADERS, cookies={"cortex_refresh": first})
    time.sleep(0.05)
    assert thief.post("/auth/refresh").status_code == 401
    assert client.get("/auth/me").status_code == 401  # the whole family is revoked, including the access token
    assert client.post("/auth/refresh").status_code == 401  # and the rotated refresh token


def test_two_tabs_refreshing_at_once_are_not_treated_as_theft(made):
    client, _ = signed_up(made)
    old = client.cookies["cortex_refresh"]
    assert client.post("/auth/refresh").status_code == 200
    late = TestClient(api, headers=HEADERS, cookies={"cortex_refresh": old})
    assert late.post("/auth/refresh").status_code == 401  # refused, but inside the grace period...
    assert client.get("/auth/me").status_code == 200  # ...so the session lives


def test_logout_stops_the_access_token_that_is_still_valid(made):
    client, _ = signed_up(made)
    access, refresh = client.cookies["cortex_access"], client.cookies["cortex_refresh"]
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401
    copy = TestClient(api, headers=HEADERS, cookies={"cortex_access": access, "cortex_refresh": refresh})
    assert copy.get("/auth/me").status_code == 401
    assert copy.post("/auth/refresh").status_code == 401


def test_logout_still_revokes_through_the_access_token_when_the_refresh_path_fails(made, monkeypatch):
    from redis.exceptions import RedisError
    client, _ = signed_up(made)
    access = client.cookies["cortex_access"]

    def broken(*a, **k):
        raise RedisError("boom")

    monkeypatch.setattr(auth.r, "getdel", broken)  # only the refresh-token path uses GETDEL
    assert client.post("/auth/logout").status_code == 204
    monkeypatch.undo()
    copy = TestClient(api, headers=HEADERS, cookies={"cortex_access": access})
    assert copy.get("/auth/me").status_code == 401  # the family was revoked by the second path


def test_users_cannot_see_or_change_each_others_data(made):
    a, _ = signed_up(made)
    b, _ = signed_up(made)
    mine = a.post("/memories", json={"text": "A's private fact"}).json()["id"]
    assert b.get("/memories").json()["items"] == []
    assert b.patch(f"/memories/{mine}", json={"text": "hijacked"}).status_code == 404
    assert b.delete(f"/memories/{mine}").status_code == 404
    thread = a.post("/documents", json={"filename": "a.txt", "size_bytes": 5, "content_type": "text/plain"}).json()["document_id"]
    assert b.get("/documents").json()["total"] == 0
    assert b.get(f"/documents/{thread}").status_code == 404
    assert b.get(f"/documents/{thread}/download").status_code == 404


def test_only_the_vault_owner_can_use_the_note_tools():
    stranger = {"configurable": {"user_id": uuid.uuid4().hex}}
    for call in (lambda: obsidian.list_notes(stranger), lambda: obsidian.read_note("x.md", stranger)):
        with pytest.raises(ValueError, match="owns the vault"):
            call()


def test_the_vault_owner_can_use_the_note_tools(made, monkeypatch):
    client, email = signed_up(made)
    monkeypatch.setattr(settings, "VAULT_OWNER_EMAIL", email)
    owner = {"configurable": {"user_id": client.get("/auth/me").json()["id"]}}
    assert isinstance(obsidian.list_notes(owner), list)
    with pytest.raises(ValueError, match="owns the vault"):
        obsidian.list_notes({"configurable": {"user_id": "someone-else"}})


@pytest.mark.parametrize("email, password, fragment", [
    ("not-an-email", PASSWORD, "valid email"),
    ("a@b", PASSWORD, "valid email"),
    ("fine@example.com", "short!A", "at least 8"),
    ("fine@example.com", "no-uppercase-here", "uppercase"),
    ("fine@example.com", "NoSpecialChars", "special character"),
    ("fine@example.com", "!OnlyFirstIsSpecial", "special character"),
    ("fine@example.com", "Accentsé", "special character"),
    ("fine@example.com", "1Starts-with-number", "start with a number"),
])
def test_registration_validators_say_what_is_wrong(email, password, fragment):
    r = TestClient(api, headers=HEADERS).post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 422 and fragment in str(r.json()["detail"])


def test_login_does_not_judge_the_password_only_checks_it(made):
    _, email = signed_up(made)
    # a password that breaks today's rules gets the same answer as any wrong one, not a hint about the rules
    r = TestClient(api, headers=HEADERS).post("/auth/login", json={"email": email, "password": "all lowercase, no rules"})
    assert r.status_code == 401 and r.json()["detail"] == "Wrong email or password."


def test_email_is_trimmed_and_lowercased_on_login(made):
    _, email = signed_up(made)
    r = TestClient(api, headers=HEADERS).post("/auth/login", json={"email": f"  {email.upper()} ", "password": PASSWORD})
    assert r.status_code == 200


def test_registration_rules(made):
    anon = TestClient(api, headers=HEADERS)
    assert anon.post("/auth/register", json={"email": "not-an-email", "password": PASSWORD}).status_code == 422
    assert anon.post("/auth/register", json={"email": "short@example.com", "password": "short"}).status_code == 422
    _, email = signed_up(made)
    assert anon.post("/auth/register", json={"email": email.upper(), "password": PASSWORD}).status_code == 409  # emails are not case-sensitive
