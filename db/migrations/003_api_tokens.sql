-- Personal access tokens, so an AI assistant (through the MCP server) can
-- act for a user without their password. Shown once when created; only the
-- SHA-256 is stored. Revoking a token stops it immediately.
CREATE TABLE api_tokens (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name          text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
    token_hash    text NOT NULL UNIQUE,
    prefix        text NOT NULL,            -- first characters, to tell tokens apart in the UI
    created_at    timestamptz NOT NULL DEFAULT now(),
    last_used_at  timestamptz,
    revoked_at    timestamptz
);
CREATE INDEX api_tokens_user_idx ON api_tokens (user_id);
