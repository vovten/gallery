# Refactor plan: from one 9.5k-line file to modules

Status: **P0 in progress** (branch `refactor/maven-layout`).

Baseline measured on 2026-12-31, before any change: `app.py` 24 %, `auth.py` 63 %,
`uploads.py` 16 %, total **25 %** with 16 integration tests.

## Target layout

```
api/       contracts: routes, DTOs, error codes, API version   (leaf, imports nothing)
service/   domain: db, scan, media, events, search, auth, guest, admin
server/    HTTP: route table, sessions, static files
web/       static assets (today: static/)
workers/   PC indexers (today: semantic/, search/)
tools/     backups, APK publishing
tests/     unit/ and integration/
docs/      deployment, diagrams, decision records
```

## P0 — foundation

* branch `refactor/maven-layout`, nothing in `main`
* `pyproject.toml`: dependencies, pytest markers, coverage config
* `pytest-cov` in the venv, honest coverage of the live server process
* `docs/CONTRIBUTING.md`: the rules that must hold for every future change

## P1 — coverage on the current code, no edits yet

Grow the suite until it reports 80 % **without touching `app.py`**. Order of attack:

1. pure functions: `fold`, `_parse_query`, `_ask_extract`, date helpers, `city_radius`
2. filters and funnels: `_filters`, `_year_month_filters`, hidden/notes/favourite branches
3. permissions: `media_allowed`, `can_hide`, `can_delete`, album scope, `denied_path`
4. events: `_events_compute`, `_ev_date_trusted`, theme picking
5. media: thumbnail and preview caching, video poster, HEIC and broken files
6. guest links: token issue, cookie check, upload path, quota
7. uploads: chunk assembly, sha256 dedup, root containment
8. admin: users, roots, bulk dates, hide/delete, trash

Parts that cannot be covered honestly (ffmpeg picking a codec on this particular
machine, OS-specific paths) get `# pragma: no cover` with a comment saying why — not a
silent exclusion.

## P2 — split under the safety net

One seam per commit, suite green and coverage not lower after each:

| step | module | what moves |
|---|---|---|
| 1 | `service/db.py` | schema, migrations, `init_db`, connection helpers |
| 2 | `service/scan.py` | filesystem scan, EXIF, place and date resolution |
| 3 | `service/media.py` | thumbnails, previews, video posters, transcoding |
| 4 | `service/events.py` | event detection, themes, birthday and trip albums |
| 5 | `service/search.py` | query parsing, "ask the archive", semantic bridge |
| 6 | `service/guest.py` | guest links, guest upload |
| 7 | `service/admin.py` | admin endpoints |
| 8 | `server/routes.py` | route table instead of two long `do_GET`/`do_POST` |
| 9 | `api/` | request/response contracts consumed by `service` and `server` |

## P3 — documentation

* per-module `README.md` (what, why, how to use, dependencies)
* root `README.md`: service overview, request flow, deployment, mobile app interaction
* Mermaid diagrams in `docs/`: components, request lifecycle, indexing pipeline

## P4 — gates

* `pytest --cov-fail-under=80` in `pyproject.toml`
* GitHub Actions workflow: lint + tests on every push
* rule recorded in `docs/CONTRIBUTING.md` (done in P0)

## P5 — merge

Deploy the branch build to the `gvtest` container, click through web and mobile, then
fast-forward `main` and deploy to the production container.
