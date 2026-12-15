'''
    The Redis lock and the per-chat lock on /chat and /resume. Integration tests: they need the compose services running.
    Run: uv run pytest tests/test_locks.py
'''
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from cortex import history, locks
from cortex.api import api
from cortex.db import pool
from cortex.redis_client import r

HEADERS = {"X-Requested-With": "cortex"}


@pytest.fixture
def key():
    k = f"lock:test:{uuid.uuid4().hex}"
    yield k
    r.delete(k)


def test_only_one_holder_at_a_time(key):
    first = locks.acquire(key, 30)
    assert first and locks.acquire(key, 30) is None
    assert locks.release(key, first)
    assert locks.acquire(key, 30)  # free again


def test_only_the_holder_can_release_or_extend(key):
    token = locks.acquire(key, 30)
    assert not locks.release(key, "someone else's token") and not locks.extend(key, "someone else's token", 30)
    assert r.get(key) == token  # untouched


def test_an_expired_lock_is_not_released_by_its_old_holder(key):
    old = locks.acquire(key, 1)
    time.sleep(1.3)
    new = locks.acquire(key, 30)  # the old holder was too slow; someone else has it now
    assert new and not locks.release(key, old)
    assert r.get(key) == new


def test_extend_keeps_a_lock_alive(key):
    token = locks.acquire(key, 2)
    time.sleep(1)
    assert locks.extend(key, token, 2)
    time.sleep(1.5)  # past the first expiry
    assert locks.acquire(key, 30) is None


@pytest.fixture(scope="module")
def two_users():
    with TestClient(api):  # lifespan: tables
        clients = []
        for _ in range(2):
            c = TestClient(api, headers=HEADERS)
            email = f"lock-{uuid.uuid4().hex[:8]}@example.com"
            assert c.post("/auth/register", json={"email": email, "password": "Correct-horse-battery"}).status_code == 201
            clients.append((c, c.get("/auth/me").json()))
        yield clients
    with pool.connection() as conn:
        for _, user in clients:
            conn.execute("DELETE FROM conversations WHERE user_id = %s", (user["id"],))
            conn.execute("DELETE FROM users WHERE id = %s", (user["id"],))


def test_a_busy_chat_refuses_a_second_request_and_saves_nothing(two_users):
    (client, user), _ = two_users
    thread = uuid.uuid4().hex
    assert history.claim(thread, user["id"], "busy chat")
    token = locks.acquire(f"lock:thread:{thread}", 30)  # another request is running on it
    try:
        r1 = client.post("/chat", json={"question": "hello", "thread_id": thread, "mode": "read_only"})
        assert r1.status_code == 409 and "busy" in r1.json()["detail"]
        assert history.list_messages(thread, 1, 10)[1] == 0  # the refused question was not saved
        r2 = client.post("/resume", json={"thread_id": thread, "approve": True, "mode": "read_only"})
        assert r2.status_code == 409 and "busy" in r2.json()["detail"]
    finally:
        locks.release(f"lock:thread:{thread}", token)


def test_nobody_can_lock_a_thread_that_is_not_theirs(two_users):
    (_, owner), (intruder, _) = two_users
    thread = uuid.uuid4().hex
    assert history.claim(thread, owner["id"], "private chat")
    token = locks.acquire(f"lock:thread:{thread}", 30)
    try:
        # the ownership check comes first: a stranger gets the same 404 as for a thread that does not exist, not a "busy"
        assert intruder.post("/chat", json={"question": "hi", "thread_id": thread}).status_code == 404
        assert intruder.post("/resume", json={"thread_id": thread, "approve": True}).status_code == 404
    finally:
        locks.release(f"lock:thread:{thread}", token)


def test_a_refused_resume_does_not_leave_the_lock_held(two_users):
    (client, user), _ = two_users
    thread = uuid.uuid4().hex
    assert history.claim(thread, user["id"], "nothing pending")
    assert client.post("/resume", json={"thread_id": thread, "approve": True, "mode": "read_only"}).status_code == 409  # not waiting
    assert r.get(f"lock:thread:{thread}") is None



def test_ignoring_an_approval_and_asking_again_still_works(two_users, monkeypatch):
    '''
        A real paused chat (no model call needed to get there): the history ends in a write_note call waiting for approval.
        A new message must answer that call as declined first, or the model API rejects the history.
    '''
    from langchain.messages import AIMessage, HumanMessage, ToolMessage
    import cortex.api as api_module
    from cortex.agent_lg import DECLINED, _llms
    from cortex.config import MODEL

    (client, user), _ = two_users
    thread = uuid.uuid4().hex
    assert history.claim(thread, user["id"], "paused chat")
    config = api_module._config(thread, user["id"], "safe", MODEL)
    call = {"name": "write_note", "args": {"name": "x", "content": "y", "mode": "create"}, "id": "call_1"}
    api_module.graph.update_state(config, {"messages": [HumanMessage("save a note"), AIMessage("", tool_calls=[call])]}, as_node="agent")
    list(api_module.graph.stream(None, config))  # runs approve, which pauses
    assert api_module._pending(config) is not None

    seen = []

    class FakeLLM:  # stands in for the model API: refuses a history with an unanswered tool call, like the real one
        def invoke(self, messages):
            answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
            assert all(c["id"] in answered for m in messages if isinstance(m, AIMessage) for c in m.tool_calls), "No tool output found"
            seen.extend(messages)
            return AIMessage("ok")

    monkeypatch.setitem(_llms, MODEL, FakeLLM())
    res = client.post("/chat", json={"question": "never mind, what is 2+2?", "thread_id": thread, "mode": "safe", "model": MODEL})
    assert res.status_code == 200 and "event: error" not in res.text and '"text": "ok"' in res.text
    assert any(isinstance(m, ToolMessage) and m.content == DECLINED for m in seen)
    assert api_module._pending(config) is None
    assert r.get(f"lock:thread:{thread}") is None
