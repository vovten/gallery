"""Runtime configuration.

Every tunable is read from the environment once, when the module is imported, and
converted to a typed value. The rest of the code therefore never parses strings and
never re-reads `os.environ` — a test can build a `Settings` by hand and pass it around.

Defaults match the container layout (`/data`, `/photos`, `/cache`) so a fresh
`docker run` works without a single environment variable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _raw(name: str, default: str | None = None) -> str:
    value = os.environ.get(name)
    return default if value is None or value == "" else value


def _int(name: str, default: int) -> int:
    try:
        return int(_raw(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_raw(name, str(default)))
    except ValueError:
        return default


def _flag(name: str, default: bool) -> bool:
    return _raw(name, "1" if default else "0") == "1"


def _paths(name: str, default: str) -> set[str]:
    return {p.strip() for p in _raw(name, default).split(":") if p.strip()}


@dataclass(frozen=True)
class Settings:
    """All environment-driven values of the service."""

    # --- storage ---------------------------------------------------------
    roots: list[str]
    db_path: str
    data_dir: str
    cache_dir: str
    trash_dir: str
    app_dir: str
    guest_tmp: str
    upload_tmp: str
    proxy_dir: str
    # Потолок размера файла, для которого собирается копия с moov в начале:
    # копия занимает столько же, сколько оригинал.
    faststart_max_mb: int
    # Потолок битрейта ролика для телефона: всё, что выше, сервер заранее
    # пережимает в лёгкую копию (Mbps).
    play_max_mbps: float
    # Сколько свежих тяжёлых роликов готовить в фоне при запуске.
    light_warm: int
    static_dir: str
    cities_file: str

    # --- http ------------------------------------------------------------
    port: int
    cookie_secure: bool
    trusted_proxies: set[str]

    # --- rendering -------------------------------------------------------
    thumb_size: int
    preview_size: int
    tv_thumb_size: int
    tv_full_size: int

    # --- semantic search (separate service on the PC) ---------------------
    search_url: str
    search_timeout: float
    # Секрет сервиса поиска: без него на 8092 может постучать любой в сети.
    search_token: str

    # --- scanning and background work ------------------------------------
    scan_on_start: bool
    scan_every: int
    prune_every: int
    rescan_seconds: int
    poster_warm: bool
    proxy_warm: bool
    frame_warm: bool
    frame_count: int
    frame_size: int

    # --- guests and shares ------------------------------------------------
    guest_max_file: int
    share_ttl_days: int

    # --- first-run admin ---------------------------------------------------
    admin_user: str
    admin_pass: str


def load() -> Settings:
    package_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return Settings(
        roots=[p.rstrip("/") for p in _raw("PHOTO_ROOTS", "/photos").split(":") if p.strip()],
        db_path=_raw("PHOTO_DB", "/data/gallery.db"),
        # Everything that is not the database but still has to survive a restart
        # (crash reports from phones, upload journal) lives next to it.
        data_dir=_raw("DATA_DIR", "/data"),
        cache_dir=_raw("PHOTO_CACHE", "/cache"),
        # Kept outside the photo roots so the scanner never sees deleted files,
        # but on the /data volume: moving a file must be a rename, not a 40 MB copy.
        trash_dir=_raw("PHOTO_TRASH", "/data/trash"),
        app_dir=_raw("APP_DIR", "/data/mobile"),
        guest_tmp=_raw("GUEST_TMP", "/data/guest_tmp"),
        upload_tmp=_raw("UPLOAD_TMP", "/data/upload"),
        proxy_dir=_raw("PROXY_DIR", "/cache/proxy"),
        faststart_max_mb=_int("FASTSTART_MAX_MB", 600),
        play_max_mbps=_float("PLAY_MAX_MBPS", 6.0),
        light_warm=_int("LIGHT_WARM", 30),
        # Assets live in <repo>/web (formerly static/); the container layout is
        # /app/src/gallery + /app/web, so the path is derived from the package.
        static_dir=_raw("STATIC_DIR") or os.path.join(package_root, "web"),
        cities_file=_raw("CITIES_FILE", "/data/cities_ru.tsv"),
        port=_int("PORT", 80),
        # On a LAN over plain http a Secure cookie is simply never sent back.
        cookie_secure=_flag("COOKIE_SECURE", False),
        trusted_proxies=_paths("TRUSTED_PROXIES", "192.168.1.1"),
        thumb_size=_int("THUMB_SIZE", 400),
        preview_size=_int("PREVIEW_SIZE", 1600),
        # Native clients (Android TV) ask for ~480 in the grid and ~1920 full screen.
        tv_thumb_size=_int("TV_THUMB_SIZE", 480),
        tv_full_size=_int("TV_FULL_SIZE", 1920),
        # Empty means "semantic search disabled": the UI hides the toggle instead of
        # failing. The model needs ~700 MB RSS, which the container does not have.
        search_url=(os.environ.get("SEARCH_URL", "") or "").rstrip("/"),
        search_timeout=_float("SEARCH_TIMEOUT", 8.0),
        search_token=(os.environ.get("SEARCH_TOKEN") or "").strip(),
        scan_on_start=_flag("SCAN_ON_START", True),
        scan_every=_int("PHOTO_SCAN_EVERY", 21600),
        prune_every=_int("PHOTO_PRUNE_EVERY", 600),
        rescan_seconds=_int("RESCAN_SECONDS", 0),
        poster_warm=_flag("POSTER_WARM", True),
        proxy_warm=_flag("PROXY_WARM", True),
        frame_warm=_flag("FRAME_WARM", True),
        frame_count=max(1, min(6, _int("FRAME_N", 3))),
        frame_size=_int("FRAME_SIZE", 400),
        guest_max_file=_int("GUEST_MAX_FILE", 1024 * 1024 * 1024),
        share_ttl_days=_int("SHARE_TTL_DAYS", 30),
        admin_user=(os.environ.get("ADMIN_USER") or "admin").strip() or "admin",
        admin_pass=os.environ.get("ADMIN_PASS") or "",
    )


settings = load()
