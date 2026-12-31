# gallery-search

The text half of semantic search. The gallery sends a query string, this service turns
it into a SigLIP 2 embedding, compares it with the photo vectors and the video frame
vectors in `semantic.db`, and returns ranked ids with scores.

## Why a separate process

The SigLIP text tower needs ~350 MB RSS, the gallery container is capped at 550 MB and
also renders thumbnails. Keeping the model outside the container means the catalogue
survives a container restart and the model is loaded once, not per request.

## Run

```bash
# systemd user unit: gallery-search.service
~/projects/gallery-search/venv/bin/python server.py --port 8092
```

`/health` returns counters — vectors, frames, model name, uptime, queries, cache hits.
The gallery polls it and hides the ✨ toggle when `ok` is false.

## API

| Request | Meaning |
|---|---|
| `GET /health` | liveness plus index counters |
| `GET /search?q=...&limit=N` | text → ranked photo ids with cosine scores |

Ranking for a clip is the **maximum** cosine over its three frames: a video matches if
any part of it matches, not the average.

## Dependencies

`numpy` only. The model weights come from `~/.cache/huggingface`; the database is
`../semantic/semantic.db` (frames and photo vectors share one file, `vec0` tables).
