'''
    HTTP API around the agent graph. Run: uv run uvicorn cortex.api:api
    POST /chat streams server-sent events, each `event: <name>` + `data: <json>`:
      start {thread_id}            first event, so a new chat learns its id (also in the X-Thread-Id header)
      thinking {}                  the model is working on its next step
      status {...}                 context compaction is running or finished
      tool_call {id, name, args}   a tool is about to run: show "Searching the web..." until its tool_result arrives
      tool_result {id, name, ...}  results + sources, or a preview; error: true when the tool failed or was denied
      answer {text}                the reply to show
      interrupt {action, args}     an approval is needed: answer with POST /resume
      done {thread_id, waiting_for_approval} / error {detail}
    POST /resume answers an interrupt and streams the rest. GET /conversations/{id}/pending says whether it waits for one.
    Start: uv run python -m cortex.api  (or: uv run uvicorn cortex.api:api --reload)
    The endpoints are plain `def`: FastAPI runs them in a thread pool, which is what the sync graph and Postgres pool expect.
'''
import json
import queue
import re
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import Iterator

from fastapi import FastAPI, HTTPException, Path, Depends, Query
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from langgraph.errors import GraphRecursionError
from redis.exceptions import RedisError
from langgraph.types import Command
from pydantic import BaseModel, Field

from cortex import auth, documents, flashcards, history, locks, memory, schema, storage
from langchain.messages import ToolMessage
from cortex.agent_lg import DECLINED, app as graph
from cortex.auth import current_user
from cortex.config import MODE_LIST, MODEL, MODEL_CONTEXT
from cortex.guardrails import check_input
from cortex.logger import setup_logger
from cortex.settings import settings
from cortex.utils.store import store

logger = setup_logger('api')


@asynccontextmanager
async def lifespan(_: FastAPI):
    schema.init()  # no try: without its tables the API cannot work, so it should not start
    try:
        storage.ensure_queue()  # the bucket first, then the queue its upload events go to
    except Exception:  # chat does not need S3, so the API still starts; uploads fail until the bucket is reachable
        logger.exception("Could not prepare the S3 bucket and queue")
    yield


api = FastAPI(title="Cortex", lifespan=lifespan)

api.include_router(auth.router)


@api.middleware("http")
async def require_marker(request, call_next):
    '''
        The cookies go out with every request to this site, including one a page on another site makes. A browser cannot add a custom header
        to such a request without the CORS check above allowing it, so asking for one shuts that out.
    '''
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "cortex":
        return JSONResponse({"detail": "missing X-Requested-With header"}, status_code=403)
    return await call_next(request)


api.add_middleware(  # added after the check above, so it wraps it: even a 403 carries the CORS headers
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,  # the sign-in cookies; the origins are listed, never "*"
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Requested-With"],
)

MAX_TURNS = 20
THREAD_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


class ChatRequest(BaseModel):
    question: str
    thread_id: str = Field(default_factory=lambda: uuid.uuid4().hex, pattern=THREAD_PATTERN)
    mode: str = "safe"
    model: str = MODEL


class ResumeRequest(BaseModel):
    thread_id: str = Field(pattern=THREAD_PATTERN)
    approve: bool
    mode: str = "safe"  # send the same mode as the chat call: the approval node runs again with it
    model: str = MODEL

class MemoryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=memory.MAX_LENGTH)


class ReviewRequest(BaseModel):
    rating: int = Field(ge=1, le=4)  # 1 Again, 2 Hard, 3 Good, 4 Easy


class CardRequest(BaseModel):
    front: str = Field(min_length=1, max_length=flashcards.LIMITS["front"])
    back: str = Field(min_length=1, max_length=flashcards.LIMITS["back"])


class DocumentRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(gt=0)
    content_type: str = Field(default="application/octet-stream", max_length=100)


def _config(thread_id: str, user_id: str, mode: str, model: str) -> dict:
    if mode not in MODE_LIST:
        raise HTTPException(422, f"mode must be one of {MODE_LIST}")
    if model not in MODEL_CONTEXT:
        raise HTTPException(422, f"model must be one of {list(MODEL_CONTEXT)}")
    return {"recursion_limit": 2 * MAX_TURNS + 1, "configurable": {"thread_id": thread_id, "user_id": user_id, "mode": mode, "model": model}}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


RESULT_TAG = re.compile(r"<(document|web_result|note)\b([^>]*)>")
ATTRIBUTE = re.compile(r'(\w+)="([^"]*)"')
UPLOAD = re.compile(r"documents/([0-9a-f-]{36})/")


def _sources(text: str) -> list[dict]:
    '''
        Where a tool result came from, as what the UI needs to build a link: an upload (opened through /documents/{id}/download),
        a vault note (opened in Obsidian) or a web page. One entry per file; an upload lists the pdf pages that matched.
    '''
    found = {}
    for tag, raw in RESULT_TAG.findall(text):
        a = dict(ATTRIBUTE.findall(raw))
        if tag == "web_result" and a.get("url"):
            found[a["url"]] = {"kind": "web", "label": a.get("title") or a["url"], "url": a["url"]}
        elif (path := a.get("file_id") or a.get("path")) and (upload := UPLOAD.match(path)):
            entry = found.setdefault(path, {"kind": "upload", "label": FilePath(path).name, "document_id": upload.group(1), "pages": []})
            if a.get("page_no", "").isdigit() and (page := int(a["page_no"])) not in entry["pages"]:
                entry["pages"] = sorted([*entry["pages"], page])
        elif path and path != "error":  # a vault note; the older "uploads/..." ids have no file to open
            found[path] = {"kind": "note" if not path.startswith("uploads/") else "file", "label": path.removeprefix("uploads/"), "path": path}
    return list(found.values())


def _events(m) -> list[tuple[str, dict]]:
    '''
        The client events for one message a node produced. Tool results are summarized: the sources and a count, or a short
        preview. The full text stays in the checkpointer; it would make the stream large and expose the raw <document> tags.
    '''
    if m.type == "ai":
        if m.tool_calls:
            return [("tool_call", {"id": c["id"], "name": c["name"], "args": c["args"]}) for c in m.tool_calls]
        return [("answer", {"text": m.text})] if m.text else []  # .text drops the model's reasoning blocks
    if m.type == "tool":
        sources = _sources(m.text)
        summary = {"results": len(RESULT_TAG.findall(m.text)), "sources": sources} if sources else {"preview": m.text[:150]}
        return [("tool_result", {"id": m.tool_call_id, "name": m.name, **summary, **({"error": True} if m.status == "error" else {})})]
    return []


LOCK_TTL = 90  # seconds; every event of the stream pushes it back, so only a step that sends nothing for this long loses the lock


def _lock(thread_id: str) -> str:
    '''
        Takes the thread's lock, or answers 409. One run at a time per chat, even across servers: two at once would both read the same
        saved messages and each write its own reply on top of the other's. Returns the token that releases it.
    '''
    try:
        token = locks.acquire(f"lock:thread:{thread_id}", LOCK_TTL)
    except RedisError:
        logger.exception("Redis is unreachable")
        raise HTTPException(503, "The chat service is unavailable right now.")  # fail closed, like the sign-in check
    if token is None:
        raise HTTPException(409, "This chat is busy: another request on it is still running.")
    return token


def _unlock(thread_id: str, token: str) -> None:
    try:
        locks.release(f"lock:thread:{thread_id}", token)
    except RedisError:
        logger.exception("Could not release the lock of thread %s; it expires on its own", thread_id)


def _stream(payload, config: dict, token: str) -> Iterator[str]:
    '''
        The run happens in its own thread and the response only passes its events on. A client that leaves (a closed tab) stops the
        passing, not the run: the run finishes, saves its answer, and only then gives the lock back. Releasing the lock when the
        connection closes would let a second run start while the first is still writing to the same chat.
    '''
    thread_id = config["configurable"]["thread_id"]
    events: queue.Queue = queue.Queue()

    def work() -> None:
        try:
            for event in _run(payload, config, token):
                events.put(event)
        finally:
            _unlock(thread_id, token)
            events.put(None)

    threading.Thread(target=work, daemon=True, name=f"run-{thread_id}").start()
    while (event := events.get()) is not None:
        yield event


def _run(payload, config: dict, token: str) -> Iterator[str]:
    thread_id = config["configurable"]["thread_id"]
    waiting = False
    answer = None  # the last reply without tool calls: what the user reads as the answer
    started = time.perf_counter()
    outcome = "cancelled"  # what is logged if the client leaves before the end
    llm_calls = 0
    pending = {}  # tool call id -> (name, when it was requested)
    tools = []  # "name 1.2s" per finished call; calls of one step run together, so they show the same time
    renewed = time.monotonic()
    try:
        yield _sse("start", {"thread_id": thread_id})
        # shortcut: "updates" gives whole messages per node, not tokens; upgrade with stream_mode "messages" for a typing effect
        for kind, chunk in graph.stream(payload, config, stream_mode=["updates", "custom", "tasks"]):
            if time.monotonic() - renewed > LOCK_TTL / 3:  # a long run keeps its lock
                renewed = time.monotonic()
                try:
                    if not locks.extend(f"lock:thread:{thread_id}", token, LOCK_TTL):
                        logger.warning("Lost the lock of thread %s while it was running", thread_id)
                except RedisError:
                    logger.exception("Could not renew the lock of thread %s", thread_id)
            if kind == "tasks":  # a task event with "input" is a node starting, one with "result" is it ending
                if chunk["name"] == "agent" and "input" in chunk:
                    llm_calls += 1
                    yield _sse("thinking", {})
            elif kind == "custom":  # written by the compact node
                yield _sse("status", chunk)
            elif "__interrupt__" in chunk:
                waiting = True
                yield _sse("interrupt", chunk["__interrupt__"][0].value)
            else:
                for node, update in chunk.items():
                    if node != "compact":  # its messages are clipped or removed old ones, not news
                        for m in (update or {}).get("messages", []):
                            for name, data in _events(m):
                                answer = data["text"] if name == "answer" else answer
                                if name == "tool_call":
                                    pending[data["id"]] = (data["name"], time.perf_counter())
                                elif name == "tool_result" and data["id"] in pending:
                                    tool, t = pending.pop(data["id"])
                                    tools.append(f"{tool} {time.perf_counter() - t:.1f}s" + (" error" if data.get("error") else ""))
                                yield _sse(name, data)
        if answer and not waiting:
            try:  # the answer was already streamed, so a failed save must not turn the response into an error
                cfg = config["configurable"]
                history.add_message(thread_id, "assistant", answer, {"model": cfg["model"], "mode": cfg["mode"]})
            except Exception:
                logger.exception("Could not save the answer for thread %s", thread_id)
        outcome = "waiting_for_approval" if waiting else "answered" if answer else "no_answer"
        yield _sse("done", {"thread_id": thread_id, "waiting_for_approval": waiting})
    except GraphRecursionError:
        outcome = "too_many_tool_calls"
        yield _sse("error", {"detail": "Stopped: too many tool calls."})
    except Exception:
        outcome = "error"
        logger.exception("Stream failed for thread %s", thread_id)
        yield _sse("error", {"detail": "internal error"})  # the details stay in the log
    finally:  # one line per request; tool names and times only, never the question, the arguments or the results
        cfg = config["configurable"]
        logger.info(f"thread={thread_id} user={cfg['user_id']} model={cfg['model']} mode={cfg['mode']} outcome={outcome} "
                    f"llm_calls={llm_calls} tool_calls={len(tools)} tools=[{', '.join(tools)}] time={time.perf_counter() - started:.1f}s")


def _response(payload, config: dict, token: str) -> StreamingResponse:
    return StreamingResponse(_stream(payload, config, token), media_type="text/event-stream", headers={"X-Thread-Id": config["configurable"]["thread_id"]})


@api.get("/config")
def config() -> dict:
    '''
        What the UI needs to build its controls and to check a file before uploading it.
    '''
    return {"modes": MODE_LIST, "models": list(MODEL_CONTEXT), "default_model": MODEL,
            "allowed_file_types": settings.ALLOWED_FILE_TYPES, "max_upload_bytes": settings.MAX_UPLOAD_BYTES,
            "vault_name": settings.VAULT_NAME, "memory_limit": memory.MAX_MEMORIES, "allow_registration": settings.ALLOW_REGISTRATION}


@api.get("/health")
def health() -> dict:
    return {"ok": True}


@api.post("/chat")
def chat(req: ChatRequest, user_id: str = Depends(current_user)) -> StreamingResponse:
    config = _config(req.thread_id, user_id, req.mode, req.model)
    if blocked := check_input(req.question):  # the same gate the CLI uses: a blocked message never reaches the model
        raise HTTPException(400, blocked)
    if not history.claim(req.thread_id, user_id, req.question):
        raise HTTPException(404, "thread not found")  # 404, not 403: another user's thread id must not be confirmed
    token = _lock(req.thread_id)  # after the ownership check, so nobody can lock a thread that is not theirs; before the save, so a refused request leaves nothing behind
    try:
        _decline_pending(config)
        history.add_message(req.thread_id, "user", req.question, {"model": req.model, "mode": req.mode})
    except Exception:
        _unlock(req.thread_id, token)
        raise
    return _response({"messages": [("user", req.question)]}, config, token)


@api.post("/resume")
def resume(req: ResumeRequest, user_id: str = Depends(current_user)) -> StreamingResponse:
    config = _config(req.thread_id, user_id, req.mode, req.model)
    if not history.owns(req.thread_id, user_id):
        raise HTTPException(404, "thread not found")
    token = _lock(req.thread_id)
    try:
        if _pending(config) is None:
            raise HTTPException(409, "this thread is not waiting for an approval")
    except BaseException:
        _unlock(req.thread_id, token)
        raise
    return _response(Command(resume="yes" if req.approve else "no"), config, token)


def _decline_pending(config: dict) -> None:
    '''
        A user who ignores an approval and types a new message has declined it. Its tool calls get the same "declined" answer a click on No
        gives; without one the saved history ends in a tool call with no result and the model API rejects every later message on the chat.
    '''
    state = graph.get_state(config)
    if next((i for t in state.tasks for i in t.interrupts), None) is None:
        return
    calls = state.values["messages"][-1].tool_calls
    graph.update_state(config, {"messages": [ToolMessage(content=DECLINED, tool_call_id=c["id"], name=c["name"]) for c in calls]}, as_node="approve")


def _pending(config: dict) -> dict | None:
    '''
        The tool call the thread is paused on ({"action", "args"}), or None. Only one call is paused at a time.
    '''
    return next((i.value for t in graph.get_state(config).tasks for i in t.interrupts), None)


@api.get("/conversations/{thread_id}/pending")
def pending(thread_id: str = Path(pattern=THREAD_PATTERN), user_id: str = Depends(current_user)) -> dict:
    '''
        Is this thread waiting for an approval? A client that reloads while the agent is paused calls this to bring back the
        Approve / Deny buttons, then answers with POST /resume. The chat history is in /conversations/{id}/messages.
    '''
    if not history.owns(thread_id, user_id):
        raise HTTPException(404, "thread not found")
    return {"pending": _pending({"configurable": {"thread_id": thread_id}})}


def _page(fetch, *args, page: int, page_size: int) -> dict:
    items, total = fetch(*args, page, page_size)
    # a page past the end is an empty list, not an error; `pages` tells the client where the end is
    return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": -(-total // page_size)}


@api.get("/conversations")
def conversations(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), user_id: str = Depends(current_user)) -> dict:
    return _page(history.list_conversations, user_id, page=page, page_size=page_size)


@api.get("/conversations/{thread_id}/messages")
def conversation_messages(thread_id: str = Path(pattern=THREAD_PATTERN), page: int = Query(1, ge=1), page_size: int = Query(30, ge=1, le=100),
                          user_id: str = Depends(current_user)) -> dict:
    '''
        Oldest first: page 1 is the start of the chat, and `pages` is the last page, where the newest messages are.
    '''
    if not history.owns(thread_id, user_id):
        raise HTTPException(404, "thread not found")
    return _page(history.list_messages, thread_id, page=page, page_size=page_size)


@api.post("/documents", status_code=201)
def create_document(req: DocumentRequest, user_id: str = Depends(current_user)) -> dict:
    '''
        Step 1 of an upload: checks the file's name and size, creates the row and returns a presigned POST. The client then
        sends the file to upload.url as multipart form data: every field in upload.fields first, the file last, in a field named "file".
    '''
    extension = FilePath(req.filename).suffix.lower().lstrip(".")
    if extension not in settings.ALLOWED_FILE_TYPES:
        raise HTTPException(422, f"file type must be one of {settings.ALLOWED_FILE_TYPES}")
    if req.size_bytes > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"file is over the {settings.MAX_UPLOAD_BYTES} byte limit")
    doc = documents.create(user_id, req.filename, req.content_type, req.size_bytes)
    # the size is only checked here for a fast error; S3 enforces the limit on the upload itself
    upload_url = storage.presigned_post(doc["s3_key"], req.content_type)
    logger.info(f"Created document {doc['id']} for user {user_id}")
    return {"document_id": str(doc["id"]), "status": doc["status"], "upload": upload_url,
            "expires_in": storage.UPLOAD_EXPIRES}


@api.get("/documents")
def list_documents(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), user_id: str = Depends(current_user)) -> dict:
    return _page(documents.list_documents, user_id, page=page, page_size=page_size)


def _owned(document_id: uuid.UUID, user_id: str) -> dict:
    if (doc := documents.get(document_id, user_id)) is None:
        raise HTTPException(404, "document not found")  # also for another user's id
    return doc


@api.get("/documents/{document_id}")
def get_document(document_id: uuid.UUID, user_id: str = Depends(current_user)) -> dict:
    '''
        The status the UI polls: pending_upload, uploaded, processing, ready, or failed (with `error`).
    '''
    doc = _owned(document_id, user_id)
    doc.pop("s3_key")
    return doc


def _memory(call, *args) -> dict:
    '''
        Runs a memory function and turns its refusals into HTTP errors: 422 for a bad text, 409 when the memory is full.
    '''
    try:
        return call(*args)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except memory.MemoryFull as e:
        raise HTTPException(409, str(e))


@api.get("/memories")
def list_memories(user_id: str = Depends(current_user)) -> dict:
    return {"items": memory.list_memories(user_id), "limit": memory.MAX_MEMORIES}


@api.post("/memories", status_code=201)
def add_memory(req: MemoryRequest, user_id: str = Depends(current_user)) -> dict:
    return _memory(memory.add, user_id, req.text, "user")


@api.patch("/memories/{memory_id}")
def edit_memory(req: MemoryRequest, memory_id: int = Path(ge=1), user_id: str = Depends(current_user)) -> dict:
    if (row := _memory(memory.update, user_id, memory_id, req.text)) is None:
        raise HTTPException(404, "memory not found")  # also for another user's id
    return row


@api.delete("/memories/{memory_id}", status_code=204)
def delete_memory(memory_id: int = Path(ge=1), user_id: str = Depends(current_user)) -> None:
    if not memory.delete(user_id, memory_id):
        raise HTTPException(404, "memory not found")


def _card(call, *args):
    '''
        Runs a flashcard function and turns its refusals into HTTP errors: 404 for an id that is not the user's, 422 for a bad text.
    '''
    try:
        return call(*args)
    except flashcards.NotFound as e:
        raise HTTPException(404, str(e))  # also for another user's id
    except ValueError as e:
        raise HTTPException(422, str(e))


@api.get("/decks")
def list_decks(user_id: str = Depends(current_user)) -> dict:
    return {"items": flashcards.list_decks(user_id)}


@api.delete("/decks/{deck_id}", status_code=204)
def delete_deck(deck_id: uuid.UUID, user_id: str = Depends(current_user)) -> None:
    if not flashcards.delete_deck(user_id, str(deck_id)):
        raise HTTPException(404, "There is no deck with that id.")


@api.get("/decks/{deck_id}/cards")
def list_cards(deck_id: uuid.UUID, user_id: str = Depends(current_user)) -> dict:
    return {"items": _card(flashcards.list_cards, user_id, str(deck_id))}


@api.get("/decks/{deck_id}/review")
def due_cards(deck_id: uuid.UUID, user_id: str = Depends(current_user)) -> dict:
    '''
        The cards of the deck that are due now, oldest due first, up to 20.
    '''
    return {"items": _card(flashcards.due_cards, user_id, str(deck_id))}


@api.post("/cards/{card_id}/review")
def review_card(req: ReviewRequest, card_id: uuid.UUID, user_id: str = Depends(current_user)) -> dict:
    return _card(flashcards.review, user_id, str(card_id), req.rating)


@api.patch("/cards/{card_id}")
def edit_card(req: CardRequest, card_id: uuid.UUID, user_id: str = Depends(current_user)) -> dict:
    return _card(flashcards.update_card, user_id, str(card_id), req.front, req.back)


@api.delete("/cards/{card_id}", status_code=204)
def delete_card(card_id: uuid.UUID, user_id: str = Depends(current_user)) -> None:
    if not flashcards.delete_card(user_id, str(card_id)):
        raise HTTPException(404, "There is no card with that id.")


@api.get("/documents/{document_id}/download")
def download_document(document_id: uuid.UUID, user_id: str = Depends(current_user)) -> dict:
    '''
        A link that opens the file for a few minutes. The UI asks for it when the user clicks a source.
    '''
    doc = _owned(document_id, user_id)
    if doc["status"] != "ready":
        raise HTTPException(409, "the document is not ready yet")
    return {"url": storage.presigned_get(doc["s3_key"], doc["filename"]), "expires_in": storage.DOWNLOAD_EXPIRES}


@api.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: uuid.UUID, user_id: str = Depends(current_user)) -> None:
    doc = _owned(document_id, user_id)
    try:  # chunks first, then the file, then the row: a failure leaves the row, so the delete can be retried
        store.delete_file(documents.file_id(doc))
        storage.delete_object(doc["s3_key"])
    except Exception:
        logger.exception("Could not delete document %s", document_id)
        raise HTTPException(502, "could not delete the document, try again")
    documents.delete(document_id, user_id)


if __name__ == "__main__":
    import uvicorn

    # localhost only: there is no auth yet, so nothing outside this machine should reach it. No reload, because the graph and Postgres pool are built at import.
    uvicorn.run(api, host="127.0.0.1", port=8000)
