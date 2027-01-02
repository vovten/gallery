# Photo Gallery

Self-hosted photo gallery: scans a directory tree on a NAS/server, builds a SQLite
index, and serves a fast web UI with folders, a year → month timeline, lightbox,
per-user folder permissions and public share links.

Written with the Python 3.12 standard library plus Pillow — no web framework,
no ORM, no build step. The frontend is vanilla JS + CSS.

## Features

- **Incremental scanning** — unchanged files are skipped (keyed on path + mtime + size),
  removed files are purged from the index. Progress is exposed over the API.
- **Year/month timeline** — photos grouped by EXIF `DateTimeOriginal`, falling back to
  file mtime. Twelve months always rendered so the grid never jumps.
- **Thumbnails on demand** — 400 px for the grid, 1600 px for the lightbox, JPEG q82,
  EXIF orientation applied. Cache key includes mtime, so editing a file invalidates it.
- **HEIC/HEIF** support via `pillow-heif`.
- **Authentication** — scrypt password hashing, session cookies (HttpOnly, SameSite=Lax),
  per-user access limited to path prefixes, brute-force rate limiting.
- **Smart search** — one box for names and descriptions. Name forms (cases,
  diminutives, possessives) are precomputed into `name_form`, so «Вовик», «Вовы»
  and «Вовин» all resolve to the same person. Per-user kin roles (`user_kin`) make
  «мама», «тёща», «тесть» mean different people for different accounts. Compound
  queries split into person + description: «день рождения Вовы» searches the
  description among that person's photos only.
- **Admin panel** — create users, grant/revoke folder access with a tree picker.
- **Share links** — a public `/share/<token>` page that opens without login, with
  OpenGraph tags so messengers render a preview. TTL configurable, revocable, view counter.
- **Progressive rendering** — bounded semaphore + `Image.draft()` keep memory flat
  when the grid requests many large photos at once.
- **Phone app download** — the web header carries a discreet download button when
  an APK is published. `GET /app.apk` streams it (public, no login) and
  `/api/app/version` reports the version, so the button shows «1.2.0 · 13.5 МБ».
  Publish with `tools/publish-app.sh app-debug.apk 1.2.0 87` — one HTTP POST,
  no SSH and no restart.

## Quick start

```bash
docker build -t gallery:latest .
docker run -d --name gallery \
  -p 8091:80 \
  -e ADMIN_USER=admin -e ADMIN_PASS='change-me' \
  -e PHOTO_ROOTS=/photos \
  -e SCAN_ON_START=0 \
  -v /path/to/photos:/photos:ro \
  -v ./data:/data \
  -v ./cache:/cache \
  gallery:latest
```

Open <http://localhost:8091> and log in. Press ↻ in the UI to run the first scan
(or set `SCAN_ON_START=1` — see the memory note below).

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PHOTO_ROOTS` | `/photos` | Colon-separated list of roots to index |
| `PHOTO_DB` | `/data/gallery.db` | SQLite index path |
| `PHOTO_CACHE` | `/cache` | Thumbnail cache directory |
| `PORT` | `80` | Listen port |
| `THUMB_SIZE` | `400` | Grid thumbnail size |
| `PREVIEW_SIZE` | `1600` | Lightbox preview size |
| `SCAN_ON_START` | `1` | Run a scan at startup |
| `RESCAN_SECONDS` | `0` | Periodic rescan interval (0 = off) |
| `SHARE_TTL_DAYS` | `30` | Share link lifetime (0 = unlimited) |
| `ADMIN_USER` / `ADMIN_PASS` | `admin` / generated | Bootstrap admin account |
| `COOKIE_SECURE` | `0` | Set the session cookie `Secure` flag |
| `TRUSTED_PROXIES` | `192.168.1.1` | Proxies whose `X-Real-IP` / `X-Forwarded-For` is trusted |
| `SEARCH_URL` | _(empty)_ | Base URL of the semantic search service; empty disables it |
| `SEARCH_TIMEOUT` | `8` | Timeout in seconds for calls to the search service |
| `SEARCH_TOKEN` | _(empty)_ | Shared secret sent as `X-Search-Token`; the search service refuses requests without it |

> **Behind a reverse proxy**, the app sees every client as the proxy address. Set
> `TRUSTED_PROXIES` to the proxy IP so the login rate limiter keys on the real client
> IP instead of becoming a single global counter.

> **`SCAN_ON_START=0` on small hosts.** Walking a large library (tens of thousands of
> files, tens of GB) at boot can exceed available RAM on a low-memory NAS. Trigger the
> scan manually from the UI instead.

> **Semantic search is optional.** It needs a separate service holding a text encoder
> (~640 MB RSS). The gallery container only proxies to it and re-filters results against
> the caller's roots, so the service never needs to know about users or permissions.
> Leave `SEARCH_URL` empty and the search toggle stays hidden.

## API

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness + Pillow/HEIF availability (public, used by healthcheck) |
| `GET /api/scan` | Scan progress |
| `POST /api/scan` | Start a rescan |
| `GET /api/stats` | Count, size, per-root breakdown |
| `GET /api/timeline?dir&q` | Year → 12 months tree with counts |
| `GET /api/folders?parent=` | Subfolders with photo counts |
| `GET /api/photos?offset&limit&dir&q&sort&year&month` | Photo list |
| `GET /api/search?q&limit&offset&dir` | Semantic search, ranked by meaning (needs `SEARCH_URL`) |
| `GET /img/thumb/?p=` | 400 px thumbnail |
| `GET /img/preview/?p=` | 1600 px preview |
| `GET /img/full/?p=` | Original file, supports `Range` |
| `GET /app.apk` | Latest mobile build (public, streamed) |
| `GET /api/app/version` | Version/size of the published build (public) |
| `POST /api/admin/app` | Upload a new build: body = APK, headers `X-App-Version`, `X-App-Code` |
| `POST /api/share` | Create (or reuse) a public link for a photo |
| `GET /share/<token>` | Public page, no login required |

Sort orders: `taken_desc`, `taken_asc`, `name_asc`, `size_desc`.

`/api/search` returns the same photo shape plus `score` (0–100, relative: top hit =
100, p99 = 0) and the raw cosine under a separate key in the search service's own
response. Rank order is decided by the encoder, never by SQL; the gallery only
filters the ranked IDs down to what the caller may see.

## Design notes

- **Path safety** — `safe_path()` requires the resolved real path to sit under one of
  the configured roots, so `/img/full/?p=/etc/passwd` returns 404. Permissions are
  checked as path *prefixes*, not exact matches.
- **Sessions** — only a SHA-256 hash of the token is stored in SQLite, never the token.
- **Index** — a single `photos` table (`path` unique) plus `users`, `sessions`,
  `user_roots`, `shares`. WAL mode, `check_same_thread=False` with a per-request connection.
- **Corrupt files** — files that fail to decode render a placeholder with the filename
  rather than breaking the grid.

## License

MIT

## Модули

Один репозиторий — весь софт галереи. Код лежит рядом, данные и модели — вне гита.

| Каталог | Что это | Где работает |
|---|---|---|
| `.` | сервер галереи (`app.py`, `auth.py`, `static/`) | контейнер `gallery` на NAS |
| `semantic/` | индексация SigLIP, лица (InsightFace), кадры видео | PC, systemd-таймеры |
| `search/` | сервис смыслового поиска (`server.py`, порт 8092) | PC, юнит `gallery-search` |
| `index/` | образ NAS-индексатора (`nas-build/`) | NAS |

Старые пути `~/projects/gallery-semantic`, `gallery-search`, `gallery-index`
оставлены симлинками на эти каталоги: юниты systemd и абсолютные пути внутри
скриптов продолжают работать без правок.

В репозиторий не попадают: `models/`, `renders/`, `tmp/`, `*.db`, индексы
(`*_index.json`), логи и `.venv` — это гигабайты, они восстанавливаются запуском
скриптов, а не из гита.

## Структура

```
src/gallery/    код сервиса (app.py, auth.py, uploads.py) — запуск `python -m gallery`
web/            статика: главная, админка, вход
tests/          unit/ и integration/ (pytest, живой сервер на временной базе)
tools/          бэкапы базы и публикация APK
semantic/       PC: индексация SigLIP, лица, кадры видео
search/         PC: сервис смыслового поиска, порт 8092
docs/           план рефакторинга и правила разработки
```

Модули и правила — в `docs/CONTRIBUTING.md`, поэтапный план — в `docs/PLAN.md`.

## Тесты

```bash
uv sync --extra dev          # или: pip install -e ".[dev]"
pytest -q
```

С покрытием (сервер гасится по SIGINT, иначе coverage не пишет данные):

```bash
GALLERY_COVERAGE=1 pytest -q
coverage combine && coverage report --include="src/*"
```

## Тесты

```bash
~/projects/gallery-semantic/.venv/bin/python -m pytest tests -q
```

`tests/conftest.py` поднимает **настоящий** `app.py` на свободном порту с временной
базой, временным деревом фото и выключенной семантикой. Боевые данные не
затрагиваются, каталог стирается после прогона.

Проверяем то, что нельзя увидеть глазами: права (пользователь не видит чужой
корень), счётчики год-дерева против ленты, выдачу превью, фильтры, смену пароля
со сбросом сессии, админские ручки для обычного пользователя.

Вёрстку тестами не ловим — для неё отдельные CDP-прогоны.
