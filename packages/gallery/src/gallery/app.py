#!/usr/bin/env python3
"""Photo gallery: indexes image trees, serves thumbnails and originals."""
import hashlib
import json
import os
import re
import shutil
import threading
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import auth, runtime as rt, uploads
from .runtime import (  # noqa: F401 — это общий «пульт» процесса
    ALBUMS_CACHE,
    APP_APK,
    APP_DIR,
    APP_META,
    ASK_MONTHS,
    ASK_NOISE,
    ASK_PLACES,
    ASK_PLACES_TTL,
    ASK_SEASONS,
    ASK_YEAR_RE,
    CACHE_DIR,
    COOKIE_SECURE,
    CTYPES,
    DB_PATH,
    DUP_CACHE,
    DUP_TTL,
    EV_BATCH_GAP,
    EV_BATCH_RUN,
    EV_BD_MIN,
    EV_CACHE,
    EV_HOLIDAYS,
    EV_HOL_MIN,
    EV_HOL_YEAR_MIN,
    EV_HOME_MIN,
    EV_MERGE_KM,
    EV_MIN_DUR_S,
    EV_MIN_PHOTOS,
    EV_MONTHS,
    EV_PAUSE_S,
    EV_PERSON_MIN,
    EV_PLACE_MIN,
    EV_STEP_S,
    EV_THEMES,
    EV_TINY_PX,
    EV_TRIP_GAP_S,
    EV_TRIP_KM,
    EV_TRIP_SPAN_S,
    EV_TTL,
    FOLDER_CACHE,
    GUEST_MAX_FILE,
    GUEST_TMP,
    ID_MAX,
    IMG_EXTS,
    LOGIN_FAILS,
    LOGIN_LOCK,
    LOGIN_MAX_FAILS,
    LOGIN_WINDOW,
    MEDIA_EXTS,
    PORT,
    POSTER_SEM,
    PREVIEW_SIZE,
    RENDER_SEM,
    RESCAN_SECONDS,
    ROOTS,
    SCAN,
    SCAN_LOCK,
    SCAN_ON_START,
    SEARCH_HEALTH,
    SEARCH_HEALTH_TTL,
    SEARCH_MAX_K,
    SEARCH_TIMEOUT,
    SEARCH_URL,
    SHARE_TTL_DAYS,
    SKIP_DIRS,
    SKIP_FILE_NAMES,
    SKIP_FILE_PREFIXES,
    STATIC_DIR,
    THUMB_SIZE,
    TH_BANK_MAX,
    TH_CACHE,
    TH_CHIPS,
    TH_DAYS,
    TH_K,
    TH_MAX,
    TH_MIN,
    TH_PICK,
    TH_SAMPLE,
    TH_TIMEOUT,
    TH_TTL,
    TRASH_DIR,
    TRUSTED_PROXIES,
    TV_FULL_SIZE,
    TV_THUMB_SIZE,
    VID_EXTS,
    HAVE_HEIF,
    HAVE_PIL,
    drop_caches,
)
from urllib.parse import parse_qs, quote as urlquote, unquote, urlparse

from .settings_store import (  # noqa: F401 — константы
    DEFAULT_SEARCH_DELAY_MS,
    DOCS_FLAG,
    DOCS_THR,
    DOC_THRESHOLD,
    DOC_THRESHOLD_DEFAULT,
    DOC_THRESHOLD_MAX,
    DOC_THRESHOLD_MIN,
    FUNNEL_CODES,
    JUNK_FLAG,
    SEARCH_DELAY_MAX,
    SEARCH_DELAY_MIN,
    TRASH_FLAG,
)
from .media import (  # noqa: F401 — константы
    FIX,
    FIX_LOCK,
    FIX_SEM,
    FRAMES,
    FRAME_DIR,
    FRAME_N,
    FRAME_SEM,
    FRAME_SIZE,
    FRAME_WARM,
    NICE,
    POSTER_WARM,
    PROXY,
    PROXY_CODECS,
    PROXY_DIR,
    PROXY_WARM,
    WARM,
    _PLACEHOLDER,
)
from .runtime import (  # noqa: F401 — константы расписания
    PRUNE_EVERY,
    SCAN_AT_DEFAULT,
    SCAN_EVERY,
    SCAN_EVERY_DEFAULT,
    SCAN_EVERY_MIN,
    SCAN_MODES,
    SCAN_TICK,
    SCAN_TZ_DEFAULT,
)
from .maintenance import (  # noqa: F401 — константы
    TRASH_AT_DEFAULT,
    TRASH_DAYS_DEFAULT,
    TRASH_DAYS_MAX,
    TRASH_EVERY_DEFAULT,
    TRASH_EVERY_MIN,
    TRASH_MODES,
    TRASH_ST,
)
from .geo import (  # noqa: F401 — константы
    CITIES_FILE,
    CITY_BIG,
    CITY_BIG_BONUS,
    CITY_MAX_KM,
    CITY_MID_KM,
    CITY_SPRAWL_KM,
    _CITIES,
    _CITY_POP,
)
from .names import (  # noqa: F401 — константы
    BIRTH_WORDS,
    FORM_STOP,
    KIN_GROUPS,
    KIN_INDEX,
    NAME_GROUPS,
    QUERY_NOISE,
)
from .db import (  # noqa: F401 — сборка фасада для тестов и обработчика
    db,
    init_db,
)
from .settings_store import (  # noqa: F401 — сборка фасада для тестов и обработчика
    doc_sql,
    doc_threshold,
    docs_hidden,
    docs_threshold,
    funnel_kinds,
    get_setting,
    hide_cond,
    junk_hidden,
    search_delay_ms,
    set_setting,
)
from .rights import (  # noqa: F401 — сборка фасада для тестов и обработчика
    access_sql,
    album_path_visible,
    allowed_path,
    can_delete,
    can_hide,
    delete_one,
    denied_path,
    doc_hidden_path,
    folder_roots,
    hidden_photo_path,
    hide_one,
    in_personal,
    media_allowed,
    media_rights,
    own_upload_base,
    parse_ids,
    personal_dir,
    scan_pct,
    shared_album_ids,
    user_deny,
    user_roots,
    valbum_can_edit,
    valbum_can_view,
    valid_root_path,
    visible_sql,
)
from .scanner import (  # noqa: F401 — сборка фасада для тестов и обработчика
    ffprobe_json,
    forget_ids,
    forget_paths,
    geo_loop,
    is_video,
    probe_video,
    read_meta,
    run_timeout,
    scan,
    scan_config,
    scan_due,
    upsert_photo,
    walk_images,
)
from .maintenance import (  # noqa: F401 — сборка фасада для тестов и обработчика
    prune_loop,
    prune_missing,
    purge_trash,
    scan_async,
    scan_config_public,
    scan_loop,
    trash_config,
    trash_due,
    trash_loop,
)
from .media import (  # noqa: F401 — сборка фасада для тестов и обработчика
    _rm,
    frame_file,
    frame_marker,
    frame_times,
    grab_frame,
    make_frames,
    make_proxy,
    needs_proxy,
    placeholder,
    poster_cache,
    proxy_file,
    proxy_ready,
    render,
    render_crop,
    render_poster,
    video_fix_start,
    video_fix_state,
    warm_frames,
    warm_light,
    warm_posters,
    warm_proxies,
)

from .geo import _exif_gps, cities, city_population, nearest_city  # noqa: F401
from .names import is_birthday_query, name_forms, rebuild_name_forms  # noqa: F401
from .textutil import (  # noqa: F401 — реэкспорт для тестов и обработчика
    dir_size,
    fold,
    fold2,
    human_size,
    like_prefix,
    notes_match_sql,
    parse_birth,
    safe_path,
)

try:  # картинки нужны рендеру; без PIL сервер живёт на заглушках
    from PIL import Image, ImageOps
    from PIL import ImageFile  # noqa: F401 — настройки ниже
    ImageFile.LOAD_TRUNCATED_IMAGES = True
except ImportError:  # pragma: no cover
    Image = ImageOps = None


from .pages import GUEST_PAGE  # noqa: F401 — шаблон гостевой страницы
from .web.albums import AlbumsMixin
from .web.auth import AuthMixin
from .web.events import EventsMixin
from .web.feed import FeedMixin
from .web.filters import FiltersMixin
from .web.guest import GuestMixin
from .web.media import MediaMixin
from .web.notes import NotesMixin
from .web.people import PeopleMixin
from .web.search import SearchMixin
from .web.settings import SettingsMixin
from .web.share import ShareMixin
from .web.trash import TrashMixin
from .web.valbums import ValbumsMixin


class Handler(AuthMixin, FiltersMixin, SettingsMixin, TrashMixin, PeopleMixin, FeedMixin, AlbumsMixin, ValbumsMixin, SearchMixin, EventsMixin, MediaMixin, ShareMixin, GuestMixin, NotesMixin, BaseHTTPRequestHandler):
    server_version = "Gallery/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        # Клиент в журнале: без него не отличить приложение от браузера,
        # а жалобы «кнопка не работает» приходят ровно с двух клиентов.
        ua = (self.headers.get("User-Agent") or "-") if self.headers else "-"
        app = (self.headers.get("X-Client") or "") if self.headers else ""
        tail = (" " + app) if app else ""
        print("%s - %s [%s%s]" % (self.address_string(), fmt % args, ua[:80], tail),
              flush=True)

    # ---- plumbing
    def _client_ip(self):
        """Реальный IP клиента с учётом доверенного обратного прокси."""
        peer = self.client_address[0]
        if peer not in rt.TRUSTED_PROXIES:
            return peer
        for header in ("X-Real-IP", "X-Forwarded-For"):
            value = self.headers.get(header)
            if not value:
                continue
            candidate = value.split(",")[0].strip()
            if candidate:
                return candidate
        return peer

    def _cookie(self, name):
        raw = self.headers.get("Cookie", "")
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == name:
                return v
        return ""

    def _current_user(self):
        """Пользователь по куке сессии или по токену в заголовке.

        Нативному клиенту (Android TV) возиться с куками неудобно, поэтому тот же
        токен сессии принимаем как `Authorization: Bearer <token>` или `?token=`.
        """
        token = self._cookie(auth.SESSION_COOKIE)
        from_url = False
        if not token:
            hdr = self.headers.get("Authorization", "")
            if hdr.lower().startswith("bearer "):
                token = hdr[7:].strip()
        if not token:
            q = parse_qs(urlparse(self.path).query)
            token = (q.get("token", [""])[0] or "").strip()
            from_url = bool(token)
        if not token:
            return None
        # Токен в адресе — только для данных: страницу с ним не открываем
        # (адрес попадёт в историю и в чужие логи). Кука и Bearer — можно везде.
        if from_url and not self._token_url_ok():
            return None
        with db() as conn:
            row = auth.resolve_session(conn, token)
            if not row:
                return None
            # живая сессия = человек «на связи»; админка показывает это точкой
            auth.touch_session(conn, row)
            user = auth.get_user(conn, row["user_id"])
            if not user or user["disabled"]:
                return None
            return user

    def _token_url_ok(self):
        """Токен в адресе допустим только для данных, не для страниц.

        Мобилке так проще (картинки грузятся голым URL), но страница с токеном
        в адресе светит им в истории браузера и в чужих логах при переходах.
        Поэтому `?token=` принимаем только на /api/ и /img/, а вход в вебе — по куке.
        """
        path = urlparse(self.path).path
        return path.startswith("/api/") or path.startswith("/img/")

    def _is_https(self):
        """Пришёл ли запрос по TLS — свой или через доверенный прокси."""
        if self.headers.get("X-Forwarded-Proto", "").lower() == "https":
            return self.client_address[0] in rt.TRUSTED_PROXIES
        return False

    def _auth_ok(self):
        return self._current_user() is not None

    def _deny(self, code=401):
        body = json.dumps({"error": "auth required"}).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _set_cookie(self, token, ttl, remember):
        parts = ["%s=%s" % (auth.SESSION_COOKIE, token), "Path=/",
                 "HttpOnly", "SameSite=Lax"]
        if remember:
            parts.append("Max-Age=%d" % ttl)
        if rt.COOKIE_SECURE or self._is_https():
            parts.append("Secure")
        return "; ".join(parts)

    def _read_json(self, limit=65536):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if length <= 0 or length > limit:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    # Заголовки, которые обязаны быть на каждом ответе. CSP строгий: весь JS
    # лежит отдельными файлами в web/, инлайновых обработчиков в разметке нет.
    # Инлайновые style="…" ещё остались, поэтому стилям нужен 'unsafe-inline'.
    # Referrer-Policy no-referrer — из-за токена в адресе (нужен мобилке):
    # иначе он уезжает в чужой Referer при переходе по ссылке.
    SECURITY_HEADERS = (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "SAMEORIGIN"),
        ("Referrer-Policy", "no-referrer"),
        ("Content-Security-Policy",
         "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
         "style-src 'self' 'unsafe-inline'; script-src 'self'; "
         "connect-src 'self'; font-src 'self' data:; object-src 'none'; "
         "base-uri 'self'; form-action 'self'; frame-ancestors 'self'"),
    )

    def end_headers(self):
        # Одна точка на все ответы: и _send, и ручные send_response в web/*.
        if not getattr(self, "_sec_headers_done", False):
            self._sec_headers_done = True
            for name, value in self.SECURITY_HEADERS:
                self.send_header(name, value)
            # HSTS имеет смысл только поверх TLS; по голому http его игнорируют.
            if self._is_https():
                self.send_header("Strict-Transport-Security",
                                 "max-age=31536000; includeSubDomains")
        super().end_headers()

    def _send(self, code, body, ctype="application/json; charset=utf-8", cache=False):
        if isinstance(body, str):
            body = body.encode("utf-8")
        etag = None
        if cache and body and len(body) <= 8 * 1024 * 1024:
            etag = '"%s"' % hashlib.sha1(body).hexdigest()[:32]
            if (self.headers.get("If-None-Match", "") or "").strip() == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                return
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400" if cache else "no-store")
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code, payload):
        self._send(code, json.dumps(payload, ensure_ascii=False))

    # ---- представление фото для внешних клиентов (Android TV и т.п.)
    @staticmethod
    def _thumb_url(real_path):
        """Относительный URL превью для сетки (длинная сторона TV_THUMB_SIZE)."""
        return "/img/tv/thumb/?p=" + urlquote(real_path)

    @staticmethod
    def _full_url(real_path):
        """Относительный URL картинки на весь экран (длинная сторона TV_FULL_SIZE).

        Для видео — это сам файл, а не отрендеренный кадр: клиент играет его
        потоком (Range-запросы), обложку берёт из thumb.
        """
        if is_video(real_path):
            return "/img/full/?p=" + urlquote(real_path)
        return "/img/tv/full/?p=" + urlquote(real_path)

    @staticmethod
    def _iso(ts):
        """Unix-время -> ISO 8601 с локальным смещением, либо None."""
        if not ts:
            return None
        try:
            return datetime.fromtimestamp(float(ts)).astimezone().isoformat()
        except (ValueError, OSError, OverflowError):
            return None

    def _fav_ids(self, user):
        """Все id избранного текущего пользователя — одним запросом на запрос.

        Список маленький (закладки, а не весь архив), поэтому держим его set'ом
        и переиспользуем в пределах одного HTTP-запроса: иначе на страницу из
        120 фото уходило бы 120 отдельных COUNT'ов.
        """
        if not user:
            return set()
        cache = getattr(self, "_fav_cache", None)
        if cache is not None and cache[0] == user["id"]:
            return cache[1]
        with db() as conn:
            ids = {r[0] for r in conn.execute(
                "SELECT photo_id FROM favorites WHERE user_id = ?", (user["id"],))}
        self._fav_cache = (user["id"], ids)
        return ids

    def _photo_out(self, row, faces=None, user=None, note=None):
        """Объект Photo: id/thumb/full — обязательные, остальное по возможности.

        Старые поля (name/size/w/h/ts/path) остаются на месте: на них держится
        веб-интерфейс. Новые добавляются рядом, ничего не переименовывая.
        """
        real = row["path"]
        kind = row["kind"] if "kind" in row.keys() else "photo"
        can_hide_file, can_delete_file = media_rights(user, real)
        return {
            "id": row["id"],
            "name": row["name"],
            "size": row["size"],
            "w": row["w"],
            "h": row["h"],
            "ts": row["ts"],
            "path": real,
            "kind": kind or "photo",
            "duration": (row["dur"] if "dur" in row.keys() else None),
            # --- то, чего ждёт нативный клиент ---
            "title": row["name"],
            "width": row["w"],
            "height": row["h"],
            "date": self._iso(row["ts"]),
            "thumb": self._thumb_url(real),
            "full": self._full_url(real),
            "faces": faces,
            # сердечко в сетке и в просмотре рисуется по этому полю
            "fav": row["id"] in self._fav_ids(user),
            # скрытый файл видит только админ — у него и глазик зачёркнут
            "hidden": bool(row["hidden"]) if "hidden" in row.keys() else False,
            # место съёмки: город из справочника (может быть пусто) и координаты.
            # Поля добавляются, а не заменяют что-то: старые клиенты их игнорируют.
            "place": (row["place"] if "place" in row.keys() else None),
            "lat": (row["lat"] if "lat" in row.keys() else None),
            "lon": (row["lon"] if "lon" in row.keys() else None),
            # что можно с этим файлом именно этому человеку: клиент рисует
            # глазик и корзину, не спрашивая отдельно про каждый id
            "can_hide": can_hide_file,
            "can_delete": can_delete_file,
            # заметка: has_notes — «есть хоть одна», note_hit — короткий
            # фрагмент (в поиске он ещё и подсвечивается). Поля аддитивные:
            # клиенты, которые их не знают, просто не рисуют значок.
            "has_notes": note is not None,
            "note_hit": note,
        }

    # ---- routes
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        # обработчики вроде перекодировки по запросу читают id прямо отсюда
        self.query = query

        # Публичные маршруты
        if path == "/health":
            self._json(200, {"status": "ok", "pil": rt.HAVE_PIL, "heif": rt.HAVE_HEIF})
            return
        # Клиент проверяет «сервер жив» до входа — без счётчиков и без прав.
        if path == "/api/health":
            self._json(200, {"ok": True})
            return
        # Приложение для телефона — публично: скачать можно до входа.
        if path == "/app.apk":
            self._app_apk()
            return
        if path == "/api/app/version":
            self._json(200, self._app_version())
            return
        if path == "/favicon.ico":
            # Пустой значок: иначе браузер пишет 404 в консоль на каждой странице.
            self._send(204, b"", "image/x-icon", cache=True)
            return
        if path in ("/login", "/login.html"):
            self._static_file("login.html", "text/html; charset=utf-8")
            return
        # Публичная страница расшаренного фото — без входа, только по токену.
        if path.startswith("/g/"):
            # Гостевая ссылка на альбом: страница и картинки без входа.
            rest = path[len("/g/"):]
            token, _, sub = rest.partition("/")
            token = unquote(token)
            if not sub:
                self._guest_page(token)
            elif sub.startswith("t/"):
                self._guest_image(token, sub[2:], False)
            elif sub.startswith("f/"):
                self._guest_image(token, sub[2:], True)
            elif sub.startswith("p/"):
                self._guest_poster(token, sub[2:])
            else:
                self._json(404, {"error": "not found"})
            return
        # Список фотографий по гостевой ссылке — тоже без входа.
        if path.startswith("/api/guest/"):
            rest = path[len("/api/guest/"):]
            token, _, tail = rest.partition("/")
            token = unquote(token)
            if tail == "list":
                self._guest_list(token, parse_qs(parsed.query))
            else:
                self._json(404, {"error": "not found"})
            return
        if path.startswith("/share/"):
            rest = path[len("/share/"):].strip("/")
            token, _, sub = rest.partition("/")
            if sub == "raw":
                self._share_image(token)
            elif sub == "poster":
                self._share_poster(token)
            elif sub == "download":
                self._share_image(token, download=True)
            elif sub == "":
                self._share_page(token)
            else:
                self._json(404, {"error": "not found"})
            return

        user = self._current_user()
        if self._must_change_block(path, user):
            return
        if user is None:
            if path.startswith("/api/"):
                self._deny(401)
            elif path in ("/", "/index.html", "/admin", "/admin.html"):
                self.send_response(302)
                self.send_header("Location", "/login?next=" +
                                 urlquote(path))
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._static(path)
            return

        if path == "/api/me":
            with db() as conn:
                delay = search_delay_ms(conn)
                funnel = funnel_kinds(conn)
            # all_roots — карта дерева сервера; обычному человеку она ни к чему
            # (в мобилке её читает только админский экран), поэтому пусто.
            self._json(200, {"user": user, "roots": user_roots(user),
                             "all_roots": rt.ROOTS if user["is_admin"] else [],
                             "can_scan": user["is_admin"],
                             "can_hide": can_hide(user),
                             "can_delete": can_delete(user),
                             "must_change": bool(user.get("must_change")),
                             "search": self._search_alive(),
                             "search_mode": user.get("search_mode", "auto"),
                             "search_delay_ms": delay,
                             "funnel_kinds": funnel,
                             "hide_documents": docs_hidden()})
        elif path == "/api/scan":
            # Процент скана нужен и обычному человеку, а список всех корней
            # сервера — только админу: это карта чужого дерева папок.
            extra = {"all_roots": rt.ROOTS} if user["is_admin"] else {}
            self._json(200, dict(rt.SCAN, total=self._total(user),
                                 roots=user_roots(user), pct=scan_pct(), **extra))
        elif path == "/api/upload/state":
            with db() as conn:
                self._json(200, uploads.state(conn, user))
        elif path == "/api/admin/upload/state":
            # Сколько занято у конкретного человека — для карточки в админке.
            if not user["is_admin"]:
                return self._deny(403)
            q = parse_qs(urlparse(self.path).query)
            try:
                uid = int((q.get("user_id") or ["0"])[0])
            except ValueError:
                uid = 0
            with db() as conn:
                target = auth.get_user(conn, uid)
                if not target:
                    return self._json(404, {"error": "Нет такого пользователя"})
                self._json(200, uploads.state(conn, target))
        elif path == "/api/stats":
            self._json(200, self._stats(user))
        elif path == "/api/folders":
            q = (query.get("q", [""])[0] or "").strip()
            # ?q= — рекурсивный поиск по именам папок: в дереве из сотен
            # каталогов листать вглубь руками бессмысленно
            if q:
                self._json(200, self._folders_find(q, user))
            else:
                self._json(200, self._folders(query.get("parent", [""])[0], user))
        elif path == "/api/kind_counts":
            self._json(200, self._kind_counts(query, user))
        elif path == "/api/ids":
            self._json(200, self._ids(query, user))
        elif path == "/api/timeline":
            self._json(200, self._timeline(query, user))
        elif path == "/api/similar":
            self._json(200, self._similar(query, user))
        elif path == "/api/memories":
            self._json(200, self._memories(query, user))
        elif path == "/api/events/suggest":
            self._json(200, self._events_suggest(query, user))
        elif path == "/api/duplicates":
            if not self._admin_guard(user):
                return
            self._json(200, self._duplicates(query, user))
        elif path == "/api/photos":
            self._json(200, self._photos(query, user))
        elif path.startswith("/api/photos/"):
            tail = path[len("/api/photos/"):].strip("/")
            if not tail.isdigit():
                self._json(400, {"error": "bad id"})
                return
            self._photo_one(int(tail), user)
        elif path == "/api/valbums":
            self._json(200, self._valbums(user))
        elif path == "/api/albums":
            self._json(200, self._albums(user))
        elif path.startswith("/api/albums/"):
            tail = path[len("/api/albums/"):]
            if tail.endswith("/photos"):
                tail = tail[:-len("/photos")]
            tail = urllib.parse.unquote(tail).strip("/")
            if not tail:
                self._json(400, {"error": "bad album id"})
                return
            q2 = {k: list(v) for k, v in query.items()}
            q2["dir"] = ["/" + tail if not tail.startswith("/") else tail]
            self._json(200, self._photos(q2, user))
        elif path == "/api/search":
            # один маршрут для любого запроса: сервер сам решает, это имя
            # человека или описание кадра. Ручной режим больше не нужен.
            self._json(200, self._adaptive_search(query, user))
        elif path == "/api/admin/album/link":
            self._guest_link_list(user, query)
        elif path == "/api/admin/settings":
            if not self._admin_guard(user):
                return
            self._admin_settings(user)
        elif path == "/api/admin/scan_config":
            if not self._admin_guard(user):
                return
            if self.command == "POST":
                self._admin_scan_config(user)
            else:
                with db() as conn:
                    self._json(200, scan_config_public(scan_config(conn)))
        elif path == "/api/admin/faces":
            if not self._admin_guard(user):
                return
            self._json(200, self._admin_faces(query, user))
        elif path == "/api/admin/trash":
            if not self._admin_guard(user):
                return
            self._json(200, self._admin_trash(query, user))
        elif path == "/api/video/fix":
            self._video_fix_state(user)
        elif path.startswith("/api/face/cover/"):
            self._face_cover(path, user)
        elif path == "/api/admin/users":
            if not self._admin_guard(user):
                return
            with db() as conn:
                # kin — роли родни: без них редактор учётки открывается с пустыми полями,
                # хотя в базе они есть (нашёл баг 27.12)
                self._json(200, {"users": self._users_out(conn), "all_roots": rt.ROOTS})
        elif path == "/api/admin/tree":
            if not self._admin_guard(user):
                return
            self._json(200, self._tree(query.get("parent", [""])[0]))
        elif path == "/api/admin/dates/suspect":
            if not self._admin_guard(user):
                return
            self._admin_dates_suspect(user)
        elif path == "/api/admin/client_log":
            # Телефон не у меня: без чтения журнала «у меня крутилка большая»
            # не проверить — и не понять, какая версия у человека стоит.
            if not self._admin_guard(user):
                return
            self._client_log_read(query)
        elif path.startswith("/img/"):
            self._image(path, query, user)
        elif path == "/api/notes":
            self._notes_list(user)
        elif path == "/api/share":
            self._share_info(query.get("p", [""])[0], user)
        else:
            self._static(path)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        self.query = parse_qs(parsed.query)
        if not self._csrf_ok():
            return

        if path == "/api/login":
            self._login()
            return
        if path == "/api/logout":
            with db() as conn:
                auth.delete_session(conn, self._cookie(auth.SESSION_COOKIE))
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Set-Cookie",
                             "%s=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"
                             % auth.SESSION_COOKIE)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return

        if path.startswith("/api/guest/"):
            # Гость: загрузка и разблокировка по паролю. Сессии у него нет,
            # поэтому маршрут стоит до проверки входа.
            rest = path[len("/api/guest/"):]
            token, _, tail = rest.partition("/")
            token = unquote(token)
            if tail == "upload":
                self._guest_upload(token)
            elif tail == "unlock":
                self._guest_unlock(token)
            else:
                self._json(404, {"error": "not found"})
            return

        user = self._current_user()
        if self._must_change_block(path, user):
            return
        if user is None:
            self._deny(401)
            return

        if path == "/api/scan":
            if not user["is_admin"]:
                self._json(403, {"error": "только для администратора"})
                return
            started = scan_async()
            self._json(200 if started else 409, {"started": started, "scan": dict(rt.SCAN)})
        elif path == "/api/password":
            self._change_password(user)
        elif path == "/api/client-log":
            # Сюда приложение сливает свой последний краш: у меня нет устройства,
            # и без этого «внутренняя ошибка» остаётся гаданием.
            self._client_log(user)
        elif path == "/api/prefs":
            self._save_prefs(user)
        elif path == "/api/share":
            self._share_create(user)
        elif path == "/api/favorite":
            self._favorite_toggle(user)
        elif path == "/api/notes":
            self._notes_save(user)
        elif path == "/api/video/fix":
            self._video_fix_start(user)
        elif path.startswith("/api/upload/"):
            with db() as conn:
                uploads.handle(self, conn, user, path)
            # новая папка/фото — дерево и «недавние» не должны жить в старом кэше
            rt.drop_caches()
        elif path.startswith("/api/admin/users"):
            if not self._admin_guard(user):
                return
            self._admin_users(path, user)
        elif path == "/api/admin/roots":
            if not self._admin_guard(user):
                return
            self._admin_roots(user)
        elif path == "/api/admin/settings":
            if not self._admin_guard(user):
                return
            self._admin_settings(user)
        elif path == "/api/admin/scan_config":
            if not self._admin_guard(user):
                return
            self._admin_scan_config(user)
        elif path == "/api/admin/faces/name":
            if not self._admin_guard(user):
                return
            self._admin_face_name(user)
        elif path == "/api/admin/trash":
            if not self._admin_guard(user):
                return
            self._admin_trash_label(user)
        elif path == "/api/admin/trash/train":
            if not self._admin_guard(user):
                return
            self._admin_trash_train(user)
        elif path == "/api/admin/app":
            if not self._admin_guard(user):
                return
            self._admin_app_upload(user)
        elif path == "/api/admin/faces/birth":
            if not self._admin_guard(user):
                return
            self._admin_face_birth(user)
        elif path == "/api/admin/faces/merge":
            if not self._admin_guard(user):
                return
            self._admin_face_merge(user)
        elif path == "/api/admin/photo/delete":
            if not self._media_guard(user, "delete"):
                return
            self._admin_photo_delete(user)
        elif path == "/api/admin/photo/hide":
            if not self._media_guard(user, "hide"):
                return
            self._admin_photo_hide(user)
        elif path == "/api/admin/photo/date":
            if not self._admin_guard(user):
                return
            self._admin_photo_date(user)
        elif path == "/api/admin/dates/suspect":
            if not self._admin_guard(user):
                return
            self._admin_dates_suspect(user)
        elif path == "/api/admin/dates/apply":
            if not self._admin_guard(user):
                return
            self._admin_dates_apply(user)
        elif path == "/api/admin/photos/delete":
            if not self._media_guard(user, "delete"):
                return
            self._admin_photos_delete(user)
        elif path == "/api/admin/album/link":
            self._guest_link_create(user)
        elif path == "/api/admin/album/link/revoke":
            self._guest_link_revoke(user)
        elif path == "/api/events/accept":
            self._events_accept(user)
        elif path == "/api/events/skip":
            self._events_skip(user)
        elif path == "/api/valbums/create":
            self._valbums_create(user)
        elif path == "/api/valbums/add":
            self._valbums_add(user)
        elif path == "/api/valbums/remove":
            self._valbums_remove(user)
        elif path == "/api/valbums/delete":
            self._valbums_delete(user)
        elif path == "/api/valbums/share":
            self._valbums_share(user)
        elif path == "/api/valbums/rename":
            self._valbums_rename(user)
        elif path == "/api/valbums/hide":
            self._valbums_hide(user)
        elif path == "/api/valbums/access":
            if not self._admin_guard(user):
                return
            self._valbums_access(user)
        elif path == "/api/admin/photos/hide":
            if not self._media_guard(user, "hide"):
                return
            self._admin_photos_hide(user)
        else:
            self._json(404, {"error": "not found"})

    # ---- auth handlers
    def _media_guard(self, user, need):
        """Скрывать и удалять может админ, а также тот, кому это разрешено
        галочкой в карточке учётки. Админские настройки при этом остаются
        админскими: человек получает только две пиктограммы в просмотре."""
        if need == "hide" and can_hide(user):
            return True
        if need == "delete" and can_delete(user):
            return True
        # Личный каталог есть у каждой учётки: там человек распоряжается своими
        # файлами без галочек. Что именно ему можно — решает `media_allowed`
        # на каждом id, здесь только «этот человек вообще вправе пробовать».
        if personal_dir(user):
            return True
        self._json(403, {"error": "нет прав"})
        return False

    def _admin_guard(self, user):
        if not user["is_admin"]:
            self._json(403, {"error": "только для администратора"})
            return False
        return True

    # Первый вход с временным паролем: из API доступно только «своё» — посмотреть
    # себя и сменить пароль. Всё остальное — 403, чтобы человек не гулял по чужой
    # галерее на пароле, который выдан при создании.
    MUST_CHANGE_ALLOWED = (
        "/api/me", "/api/password", "/api/logout", "/api/health",
        "/api/app/version", "/login", "/login.html", "/login.js",
        "/", "/index.html", "/app.js", "/newyear.js", "/styles.css",
        "/auth.css", "/favicon.ico", "/app.apk", "/guest.js", "/share.js",
    )

    def _must_change_block(self, path, user):
        """Пока пароль временный — только смена пароля и оболочка страницы.

        Раньше проверка смотрела только на /api/*, и человек с временным паролем
        мог тянуть файлы через /img/full/?p=… (если путь известен) и открывать
        страницы админки. Теперь наоборот: перечислено то, что можно.
        """
        if not user or not user.get("must_change"):
            return False
        if path in self.MUST_CHANGE_ALLOWED:
            return False
        self._json(403, {"error": "Сначала смените пароль",
                         "must_change": True})
        return True

    # ------------------------------------------------------------- CSRF ---
    def _csrf_ok(self):
        """Своя ли это страница. Без этого чужой сайт мог дёргать админку.

        Кука стоит SameSite=Lax и одна уже закрывает кросс-сайтовый POST, но это
        единственный слой и он браузерный: старые браузеры, поддомены и
        расширения его обходят. Своих запросов без Origin (curl, мобилка,
        серверные скрипты) не трогаем — браузер Origin присылает всегда.
        """
        host = (self.headers.get("Host") or "").strip().lower()
        origin = (self.headers.get("Origin") or "").strip()
        if origin and origin.lower() not in ("null",):
            if urlparse(origin).netloc.lower() != host:
                self._json(403, {"error": "чужой origin"})
                return False
        elif origin == "null":
            # Песочница/локальный файл: браузер не смог подтвердить источник.
            self._json(403, {"error": "чужой origin"})
            return False
        site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if site in ("cross-site", "same-site"):
            self._json(403, {"error": "чужой origin"})
            return False
        return True









    # --------------------------------------------------- мусор/документы ---






    # ---------------------------------------------------------- даты пачками
    # В старых папках EXIF часто потерян, и сканер ставит дату файла. В итоге
    # летний снимок оказывается 1 января, а «Новый год» собирается из чужих
    # кадров. Править по одному фото — вечер работы, поэтому папками.
    DATE_RANGE_RX = None



















    # ---- implementations

















        # ------------------------------------------------------- семантика ---




























    # ---------------------------------------------------------------- дубликаты




    # ------------------------------------------------------------- события ---
    # «Собрать альбом из этого дня?» Событие считается на лету: нарезка по
    # паузам, склейка соседних кусков по месту, отсев мусора. В базе живут
    # только отклонения (event_skip) и связь «альбом ↔ событие» (album_events),
    # чтобы отклонённое не всплывало заново, а собранное не предлагалось дважды.



    # год в пути: «Мои старые фотки/Баня 2006», «2012/Нов год»
    _EV_PATH_YEAR = re.compile(r"(19\d\d|20\d\d)")

















    # ---- публичные ссылки на фото (без входа)



    # ------------------------------------------------------------------ заметки
    #
    # Заметка — короткий текст к конкретному фото или видео («дачные каникулы,
    # 2019, бабушкин дом»). Заметки общие: архив семейный, и подпись одного
    # нужна остальным. Автора показываем, иначе непонятно, чья это версия.

    NOTE_MAX = 2000








    # ---- гостевые ссылки на альбом ----------------------------------------
    # Замысел: админ (или владелец альбома) делает ссылку вида /g/<токен>.
    # Человек без учётной записи открывает её, смотрит альбом и может дослать
    # свои снимки — они падают в папку «Гости» владельца и сразу в альбом.
    # Токен — единственный ключ: отозвали строку в базе, ссылка мертва.


























    # ---- мобильное приложение
    @staticmethod
    def _app_path():
        return os.path.join(rt.APP_DIR, rt.APP_APK)

    def _app_version(self):
        """Паспорт APK: версия, размер, дата. Врать не умеем — нет файла, нет и версии."""
        full = self._app_path()
        if not os.path.isfile(full):
            return {"ok": False, "version": "", "size": 0, "url": "/app.apk"}
        meta = {}
        mpath = os.path.join(rt.APP_DIR, rt.APP_META)
        if os.path.isfile(mpath):
            try:
                with open(mpath, "r", encoding="utf-8") as fh:
                    meta = json.load(fh)
            except Exception:
                meta = {}
        st = os.stat(full)
        return {
            "ok": True,
            "version": meta.get("version", ""),
            "versionCode": meta.get("versionCode", 0),
            "size": st.st_size,
            "mtime": int(st.st_mtime),
            "url": "/app.apk",
        }


    def _app_apk(self):
        """Отдаём APK потоком: он десятки мегабайт, в память целиком не лезем."""
        full = self._app_path()
        if not os.path.isfile(full):
            self._json(404, {"error": "приложение ещё не выложено"})
            return
        ver = self._app_version().get("version") or "latest"
        name = "gallery-mobile-%s.apk" % ver
        size = os.path.getsize(full)
        self.send_response(200)
        self.send_header("Content-Type", "application/vnd.android.package-archive")
        self.send_header("Content-Disposition", 'attachment; filename="%s"' % name)
        self.send_header("Content-Length", str(size))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(full, "rb") as fh:
            shutil.copyfileobj(fh, self.wfile, 64 * 1024)

    def _static_file(self, name, ctype):
        full = os.path.join(rt.STATIC_DIR, name)
        if not os.path.isfile(full):
            self._json(404, {"error": "not found"})
            return
        with open(full, "rb") as fh:
            self._send(200, fh.read(), ctype)

    def _static(self, path):
        mapping = {"/": "index.html", "/index.html": "index.html",
                   "/styles.css": "styles.css", "/app.js": "app.js",
                   "/newyear.js": "newyear.js",
                   "/auth.css": "auth.css",
                   "/admin": "admin.html", "/admin.html": "admin.html",
                   "/admin.js": "admin.js",
                   "/login": "login.html", "/login.html": "login.html",
                   "/login.js": "login.js", "/guest.js": "guest.js",
                   "/share.js": "share.js"}
        name = mapping.get(path)
        if not name:
            self._json(404, {"error": "not found"})
            return
        full = os.path.join(rt.STATIC_DIR, name)
        if not os.path.isfile(full):
            self._json(404, {"error": "not found"})
            return
        ctype = {"html": "text/html; charset=utf-8",
                 "css": "text/css; charset=utf-8",
                 "js": "application/javascript; charset=utf-8"}[name.rsplit(".", 1)[1]]
        with open(full, "rb") as fh:
            self._send(200, fh.read(), ctype)


def main():
    init_db()
    os.makedirs(rt.CACHE_DIR, exist_ok=True)
    with db() as conn:
        auth.ensure_admin(conn, log=lambda m: print(m, flush=True))
    threading.Thread(target=scan_loop, daemon=True).start()
    if FRAME_WARM:
        threading.Thread(target=warm_frames, daemon=True).start()
    if POSTER_WARM:
        threading.Thread(target=warm_posters, daemon=True).start()
    if PROXY_WARM:
        threading.Thread(target=warm_proxies, daemon=True).start()
    threading.Thread(target=warm_light, daemon=True).start()
    if rt.PRUNE_EVERY > 0:
        threading.Thread(target=prune_loop, daemon=True).start()
    threading.Thread(target=geo_loop, daemon=True).start()
    threading.Thread(target=trash_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", rt.PORT), Handler)
    print("gallery listening on :%d, roots=%s" % (rt.PORT, rt.ROOTS), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
