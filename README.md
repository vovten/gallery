# Gallery

Self-hosted photo and video archive: a NAS-side web service plus two helpers that run
on a PC, because the model work does not fit into the container.

This repository is a **uv workspace**: several packages, one lock file, one virtual
environment, but each package can be built, tested and deployed on its own — the same
idea as a multi-module Maven project.

## Modules

| Package | What it is | Runs on | Deps |
|---|---|---|---|
| [`packages/gallery`](packages/gallery/README.md) | The service: scanning, thumbnails, events, permissions, guest links, REST API for the web and Android clients | NAS, one container | Pillow, pillow-heif |
| [`packages/search`](packages/search/README.md) | Text tower of SigLIP 2: query → vector, cosine ranking of photos and video frames | PC, systemd `gallery-search` | numpy |
| [`packages/semantic`](packages/semantic/README.md) | Indexers: photo embeddings, video frames, face clustering, proxies | PC, systemd timers | torch, transformers, insightface |
| [`packages/index`](packages/index/README.md) | Dead experiment (indexing on the NAS itself), kept for history | — | — |

Why the split: the server must stay under ~550 MB RSS in a small container, while the
indexers need torch and ~1.5 GB of models. They are not one program; they are two
programs that agree on a database and on HTTP. `semantic` is not a workspace member on
purpose — its torch pin would make every CI run install gigabytes.

## How the parts talk

```
NAS container  gallery ──(HTTP /api/*)── web UI, Android app
                   │
                   ├── SQLite /data/gallery.db  (photos, albums, faces, events)
                   │        ▲            ▲
                   │        │            │ reads ids, writes vectors
PC  systemd        │   semantic.db ◄── packages/semantic (torch, SigLIP, insightface)
                   │        ▲
                   └── HTTP :8092 ◄── packages/search (query text → vector)
```

`gallery` never imports the PC packages. If the PC is off, the catalogue still works:
semantic search, smart themes, duplicates and new faces simply turn off.

## Quick start

```bash
uv sync                       # workspace members, editable
cd packages/gallery
pytest -q                     # integration tests boot the real server on a temp DB
ruff check .                  # run from the repository root
```

Deployment of the server to the NAS, including the container flags that must not be
changed, is described in [`packages/gallery/DEPLOY.md`](packages/gallery/DEPLOY.md).

## Conventions

Code, docstrings, comments, READMEs and commits are in English; chat with the owner is
in Russian. Branches, coverage and layout rules: [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).
Step-by-step refactor plan: [docs/PLAN.md](docs/PLAN.md).
