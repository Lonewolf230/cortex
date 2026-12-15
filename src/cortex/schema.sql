-- The tables the app owns. Safe to run again: every statement checks first. The LangGraph checkpoint tables are made by PostgresSaver.setup().

-- one row per chat; the messages are the readable history, the checkpoint tables hold the agent's state
CREATE TABLE IF NOT EXISTS conversations (
    thread_id  text PRIMARY KEY,
    user_id    text NOT NULL,
    title      text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
-- the chat list: one user's chats, newest first, paged
CREATE INDEX IF NOT EXISTS conversations_user_idx ON conversations (user_id, updated_at DESC, thread_id DESC);

CREATE TABLE IF NOT EXISTS messages (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    thread_id  text NOT NULL REFERENCES conversations (thread_id) ON DELETE CASCADE,
    role       text NOT NULL CHECK (role IN ('user', 'assistant')),
    content    text NOT NULL,
    meta       jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_thread_idx ON messages (thread_id, id);

-- one row per uploaded file: pending_upload -> uploaded -> processing -> ready | failed
CREATE TABLE IF NOT EXISTS documents (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      text NOT NULL,
    filename     text NOT NULL,
    content_type text,
    size_bytes   bigint,
    s3_key       text NOT NULL UNIQUE,
    status       text NOT NULL DEFAULT 'pending_upload' CHECK (status IN ('pending_upload', 'uploaded', 'processing', 'ready', 'failed')),
    error        text,
    chunk_count  integer,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_user_idx ON documents (user_id, created_at DESC, id DESC);
-- for cleaning up uploads that never arrived
CREATE INDEX IF NOT EXISTS documents_stale_idx ON documents (created_at) WHERE status = 'pending_upload';

-- what the agent knows about a user across chats: short facts, all loaded into the prompt, so the count per user is capped in code
CREATE TABLE IF NOT EXISTS memories (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    text NOT NULL,
    text       text NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
    source     text NOT NULL DEFAULT 'agent' CHECK (source IN ('agent', 'user')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS memories_user_idx ON memories (user_id, id);

-- accounts: the id is what every other table stores as user_id
CREATE TABLE IF NOT EXISTS users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email         text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now()
);
