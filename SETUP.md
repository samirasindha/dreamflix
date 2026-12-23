# DreamFlix: local setup (step 1)

Step 1 is the database plus six playable seed clips. No frontend or API yet.

## First time

```
cd ~/Code/dreamflix
chmod +x setup.sh scripts/make_clips.sh
./setup.sh
```

It starts Postgres in Docker (`dreamflix-db`, port 5434, so it doesn't clash
with `pagewise-db` on 5433), makes the clips, applies migrations, seeds 6
ready titles and 6 concepts, and runs 19 schema checks. Expect
`19/19 checks passed.` at the end.

## Every session

```
cd ~/Code/dreamflix
docker start dreamflix-db
```

Look inside: `docker exec -it dreamflix-db psql -U dreamflix`

## Layout

- `db/migrations/` numbered SQL files, applied once each by `scripts/migrate.py`
- `seed/titles.json` the starter catalog (ready titles and concepts)
- `scripts/make_clips.sh` generates clips with ffmpeg's built-in fractal and
  Game of Life sources (original, nothing to license)
- `scripts/seed.py` loads the catalog; safe to run again
- `scripts/check_db.py` proves the schema rules hold, including two
  simultaneous clicks on one concept creating exactly one job
- `media/` clips and posters (not committed; regenerate with the script)

## Schema rules worth knowing

- A title is `ready` (has a video) or a `concept` (must have a prompt).
- `one_active_job_per_title`: Postgres allows only one queued or running
  generation job per title. This is what stops double charges.
- `idempotency_key` is unique: a retried click returns the original job.
- Workers will claim jobs with `FOR UPDATE SKIP LOCKED`, so two workers never
  take the same job.
