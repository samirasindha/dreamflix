-- DreamFlix schema, step 1.
-- A "title" is anything that shows up as a tile. It is either ready (has a
-- video) or a concept (has a prompt, no video yet). Generation jobs turn a
-- concept into a ready title.

CREATE TYPE title_status AS ENUM ('concept', 'generating', 'ready', 'failed');
CREATE TYPE job_status AS ENUM ('queued', 'running', 'succeeded', 'failed', 'canceled');

CREATE TABLE users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email         text NOT NULL CHECK (position('@' IN email) > 1),
    password_hash text NOT NULL,
    display_name  text,
    created_at    timestamptz NOT NULL DEFAULT now()
);
-- Case-insensitive unique email: Sam@x.com and sam@x.com are the same person.
CREATE UNIQUE INDEX users_email_lower_key ON users (lower(email));

CREATE TABLE titles (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug             text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
    name             text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
    logline          text NOT NULL CHECK (length(logline) BETWEEN 1 AND 300),
    prompt           text,
    tags             text[] NOT NULL DEFAULT '{}',
    duration_seconds int NOT NULL CHECK (duration_seconds BETWEEN 2 AND 20),
    status           title_status NOT NULL,
    created_by       uuid REFERENCES users (id) ON DELETE SET NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    search           tsvector GENERATED ALWAYS AS (
                         setweight(to_tsvector('english', name), 'A') ||
                         setweight(to_tsvector('english', logline), 'B')
                     ) STORED,
    -- Something that isn't a video yet must say what to generate.
    CONSTRAINT concept_needs_prompt CHECK (status = 'ready' OR prompt IS NOT NULL)
);
CREATE INDEX titles_search_idx ON titles USING gin (search);
CREATE INDEX titles_tags_idx ON titles USING gin (tags);
CREATE INDEX titles_status_idx ON titles (status);

CREATE TABLE generation_jobs (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title_id            uuid NOT NULL REFERENCES titles (id) ON DELETE CASCADE,
    requested_by        uuid REFERENCES users (id) ON DELETE SET NULL,
    -- Sent by the client with each click; a repeated key returns the same job.
    idempotency_key     text NOT NULL UNIQUE,
    status              job_status NOT NULL DEFAULT 'queued',
    attempts            int NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts        int NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    next_attempt_at     timestamptz NOT NULL DEFAULT now(),
    provider            text NOT NULL DEFAULT 'fal',
    provider_request_id text,
    cost_usd            numeric(8, 4) CHECK (cost_usd >= 0),
    error               text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    started_at          timestamptz,
    finished_at         timestamptz,
    CONSTRAINT attempts_within_max CHECK (attempts <= max_attempts)
);
-- The rule that stops one click (or two people clicking) from paying for two
-- videos: at most one queued-or-running job per title, enforced by Postgres.
CREATE UNIQUE INDEX one_active_job_per_title
    ON generation_jobs (title_id)
    WHERE status IN ('queued', 'running');
-- Worker picks the next due job: WHERE status = 'queued' AND next_attempt_at <= now().
CREATE INDEX generation_jobs_due_idx
    ON generation_jobs (next_attempt_at)
    WHERE status = 'queued';
-- Quotas: count a user's jobs in the last 24 hours.
CREATE INDEX generation_jobs_user_time_idx ON generation_jobs (requested_by, created_at);

CREATE TABLE videos (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    title_id         uuid NOT NULL UNIQUE REFERENCES titles (id) ON DELETE CASCADE,
    storage_key      text NOT NULL,          -- e.g. clips/into-the-spiral.mp4
    poster_key       text,                   -- e.g. posters/into-the-spiral.jpg
    duration_seconds numeric(6, 2) CHECK (duration_seconds > 0),
    width            int CHECK (width > 0),
    height           int CHECK (height > 0),
    source           text NOT NULL CHECK (source IN ('seed', 'generated')),
    job_id           uuid REFERENCES generation_jobs (id) ON DELETE SET NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT generated_has_job CHECK (source = 'seed' OR job_id IS NOT NULL)
);

CREATE TABLE watchlist_items (
    user_id  uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title_id uuid NOT NULL REFERENCES titles (id) ON DELETE CASCADE,
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, title_id)
);
CREATE INDEX watchlist_user_added_idx ON watchlist_items (user_id, added_at DESC);

CREATE FUNCTION touch_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER titles_touch_updated_at
    BEFORE UPDATE ON titles
    FOR EACH ROW EXECUTE FUNCTION touch_updated_at();
