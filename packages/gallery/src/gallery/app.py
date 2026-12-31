#!/usr/bin/env python3
"""Photo gallery: indexes image trees, serves thumbnails and originals."""
import calendar
import collections
import errno
import hashlib
import html as html_mod
import io
import json
import math
import os
import random
import re
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import auth, uploads
from .config import settings
from urllib.parse import parse_qs, quote as urlquote, unquote, urlparse

try:
    from PIL import Image, ImageFile, ImageOps

    ImageFile.LOAD_TRUNCATED_IMAGES = True
    Image.MAX_IMAGE_PIXELS = 400_000_000  # большие панорамы
    HAVE_PIL = True
except ImportError:  # pragma: no cover
    HAVE_PIL = False

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HAVE_HEIF = True
except Exception:  # pragma: no cover
    HAVE_HEIF = False

ROOTS = settings.roots
DB_PATH = settings.db_path
CACHE_DIR = settings.cache_dir
THUMB_SIZE = settings.thumb_size
PREVIEW_SIZE = settings.preview_size
# Sizes for native clients (Android TV): ~480 in the grid, ~1920 full screen.
TV_THUMB_SIZE = settings.tv_thumb_size
TV_FULL_SIZE = settings.tv_full_size
PORT = settings.port
# Корзина ручного удаления. Лежит вне фото-корней, чтобы сканер её не видел,
# но на том же томе, что и /data — тогда перенос это rename, а не копия 40 МБ.
TRASH_DIR = settings.trash_dir
# Мобильное приложение: файл и его паспорт лежат на том же томе, что и база.
# Отдаём с главной страницы — «скачать приложение» без всяких сторов.
APP_DIR = settings.app_dir
APP_APK = "gallery-mobile.apk"
APP_META = "gallery-mobile.json"
# Гостевая ссылка на альбом: предел одного файла и папка для недопринятых
# кусков. Куски лежат на томе /data — там же, где сама база.
GUEST_MAX_FILE = settings.guest_max_file
GUEST_TMP = settings.guest_tmp

# --- семантический поиск -----------------------------------------------------
# Отдельный сервис на хосте считает текстовый вектор (SigLIP 2). Здесь его
# держать нельзя: модели нужно ~700 МБ RSS, а контейнеру выделено 550 МБ.
# Пусто -> поиск выключен, интерфейс просто не показывает переключатель.
SEARCH_URL = settings.search_url

# Группы дубликатов считаются на PC ~3,5 с. Держим последний ответ в памяти:
# человек открывает экран, листает, удаляет — и не ждёт каждый раз заново.
# Ключ — порог; после удаления фото кэш сбрасывается (DUP_CACHE["stale"]).
DUP_CACHE = {"key": None, "ts": 0.0, "data": None, "stale": True}
DUP_TTL = 600.0

# --- события («собрать альбом из этого дня?») --------------------------------
# Событие = одна съёмочная сессия: режем архив по паузам, склеиваем соседние
# куски по месту и по смыслу. Отчёт на реальном архиве показал цифры: шаг
# 90 минут даёт медиану 16 фото и максимум 270 (при шаге 6 часов событие
# раздувается до целых суток). Семантическая склейка дала 5 слияний из 3 300
# разрезов — она есть, но решает не она, поэтому без сервиса поиска событие
# всё равно собирается (только по месту и паузе).
EV_STEP_S = 90 * 60          # пауза больше — новое событие
EV_MERGE_KM = 2.0            # два куска в пределах 2 км — одно место
EV_PAUSE_S = 2 * 3600        # дольше — не склеиваем даже на одном месте
EV_MIN_PHOTOS = 15           # меньше — не предлагаем чипсом
EV_MIN_DUR_S = 3 * 60
EV_TINY_PX = 200             # иконки и превью интерфейса — не событие
EV_BATCH_RUN = 20            # серия с шагом <1 с такой длины — закачка
EV_BATCH_GAP = 1.0
EV_CACHE = {"ts": 0.0, "user": None, "data": None, "stale": True}
EV_TTL = 300.0
# Праздники, на которые имеет смысл предлагать альбом. Только всероссийские
# нерабочие дни и Новогодье: «просто вторник» человеку ни о чём не говорит,
# и альбом из случайного дня съёмки — мусор в полке.
EV_HOLIDAYS = (
    ("ny", "Новый год", ("12-31", "01-01", "01-02")),
    ("xmas", "Рождество", ("01-07",)),
    ("feb23", "23 февраля", ("02-23",)),
    ("mar8", "8 марта", ("03-08",)),
    ("may1", "1 мая", ("05-01",)),
    ("may9", "9 мая", ("05-09",)),
    ("jun12", "День России", ("06-12",)),
    ("nov4", "4 ноября", ("11-04",)),
)
EV_HOL_MIN = 8
# раньше 1990 года цифровых камер не было: такая дата — дефолт устройства
EV_HOL_YEAR_MIN = 1990       # фото в праздник: меньше — похоже на случайный кадр
EV_BD_MIN = 5        # фото дня рождения, где есть сам именинник
EV_PLACE_MIN = 60    # «большое скопление» по месту: поездка, а не прогулка
EV_HOME_MIN = 300    # дома порог втрое выше: там «скопление» и в обычный день
# Сколько кадров события должно быть с лицом самого человека, чтобы событие
# считалось его. Поездка отца — не подсказка для учётки сестры.
EV_PERSON_MIN = 3
EV_TRIP_KM = 120.0   # города в пределах 120 км — одна поездка (Питер и пригороды)
EV_TRIP_GAP_S = 40 * 3600   # ночь без снимков поездку не разрывает
EV_TRIP_SPAN_S = 14 * 86400 # дольше двух недель — уже не поездка
# Тематические подборки: «осенняя прогулка», «рыбалка». Разметки в архиве нет,
# зато есть эмбеддинги SigLIP — тему ищем смысловым запросом. Запрос длиннее
# названия: модель плохо понимает одно слово («рыбалка» тянет и рыбу в реке,
# и рыбаков на картинке), а фразу — нормально.
EV_THEMES = (
    # --- природа и времена года
    ("autumn", "Золотая осень", "осенний парк, жёлтая листва на деревьях"),
    ("trail", "Лесные тропы", "лесная тропа среди деревьев"),
    ("winter", "Зима и снег", "зимний лес в снегу, сугробы"),
    ("snow", "Снежные забавы", "снеговик, санки, игра в снежки"),
    ("spring", "Весна", "первые цветы, ручьи, капель"),
    ("summer", "Лето", "летний луг, жара, зелень"),
    ("field", "Поле и травы", "поле, пшеница, высокая трава"),
    ("flowers", "Цветы", "цветы крупным планом"),
    ("mushroom", "Грибная охота", "грибы в траве в лесу"),
    ("mountains", "Горы", "горы, вершины, хребет"),
    ("lake", "Озеро", "озеро, вода, берег"),
    ("sea", "Море и пляж", "море, пляж, волны"),
    ("sunset", "Закаты", "закат солнца над горизонтом"),
    ("sunbeam", "Солнце в кадре", "солнце в кадре, контражур, блики"),
    ("water", "У воды", "река, озеро, дождь, лужи"),
    ("swim", "Купание", "купание в воде, плавание"),
    ("sky", "Небо и облака", "облака, небо, простор"),
    ("rain", "Дождь", "дождь, зонт, мокрая улица"),
    # --- праздники
    ("cake", "Торты и свечи", "праздничный торт со свечами"),
    ("birthday", "День рождения", "день рождения, гости, подарки"),
    ("ny", "Новый год", "новогодняя ёлка, гирлянды, подарки"),
    ("march8", "Букеты", "букет цветов в руках"),
    ("school", "Школа и выпускной", "школьная линейка, выпускной, букет учителю"),
    ("wedding", "Свадьбы", "свадьба, невеста в платье, застолье"),
    ("party", "Застолье", "большая семья за столом, тосты"),
    ("fireworks", "Фейерверк", "фейерверк, салют в небе"),
    ("costume", "Костюмы и утренники", "детский утренник, карнавальный костюм"),
    # --- дети
    ("baby", "Малыши", "младенец на руках, коляска"),
    ("play", "Игры и шалости", "песочница, качели, дети играют"),
    ("hobby", "Хобби и кружки", "спорт, танцы, музыкальная школа"),
    ("siblings", "Братья и сёстры", "дети обнимаются, играют вместе"),
    ("kids_pets", "Дети и животные", "ребёнок с кошкой или собакой"),
    ("sleep", "Сон и отдых", "спящий ребёнок, гамак, лежак"),
    # --- быт и традиции
    ("kitchen", "Кухня и чаепития", "кухня, чай у самовара, пироги"),
    ("dacha", "Дача и огород", "грядки, урожай, дачный участок"),
    ("harvest", "Урожай", "корзина овощей и фруктов"),
    ("food", "Еда семьи", "домашняя еда на столе, шашлык"),
    ("road", "Дорога", "чемоданы, поезд, машина в пути"),
    ("airport", "Аэропорт", "аэропорт, самолёт, ожидание рейса"),
    ("repair", "Ремонт", "ремонт, обои, коробки, стройка"),
    ("grandma", "Бабушки и дедушки", "пожилые родители с внуками"),
    ("pets", "Питомцы", "кот или собака дома"),
    ("picnic", "Пикник", "пикник на траве с едой"),
    ("bbq", "Шашлыки", "шашлык на мангале, мясо на шампурах"),
    ("fishing", "Рыбалка", "рыбалка с удочкой у воды"),
    ("camp", "Поход с палаткой", "палатка, костёр, поход"),
    ("city", "Город", "улица города, дома, прохожие"),
    ("night", "Ночной город", "ночной город, огни улиц"),
    ("museum", "Музеи и выставки", "музей, выставка, картины"),
    ("zoo", "Зоопарк", "зоопарк, животные в вольере"),
)

TH_TTL = 2 * 3600.0        # раз в два часа проверяем новую горсть тем
TH_CACHE = {}              # user_id → (ts, [(slug, title, ids)]) — банк тем
TH_SAMPLE = 8              # сколько тем проверяем за один проход
TH_BANK_MAX = 20           # сколько найденных тем держим в банке на человека
TH_K = 200                 # сколько кандидатов просим у сервиса поиска
TH_MIN = 12                # меньше — тема в архиве не читается, это шум
TH_MAX = 80                # больше — «подборка» превращается во всю библиотеку
TH_DAYS = 3                # и хотя бы три разных дня: иначе это одна прогулка
TH_CHIPS = 6               # сколько тем кладём в кэш событий
TH_PICK = 3                # сколько из них показываем в полке за раз
TH_TIMEOUT = 25.0
EV_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня",
             "июля", "августа", "сентября", "октября", "ноября", "декабря")
# «Спроси у архива»: обычная фраза разбирается на фильтры. Год, сезон и
# город — самое частое, что человек пишет словами, а не выбирает в воронке.
ASK_YEAR_RE = re.compile(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)")
ASK_SEASONS = {
    "зима": (12, 1, 2), "зимы": (12, 1, 2), "зиме": (12, 1, 2),
    "зиму": (12, 1, 2), "зимой": (12, 1, 2), "зимние": (12, 1, 2),
    "зимний": (12, 1, 2), "зимняя": (12, 1, 2), "зимнее": (12, 1, 2),
    "весна": (3, 4, 5), "весны": (3, 4, 5), "весне": (3, 4, 5),
    "весну": (3, 4, 5), "весной": (3, 4, 5),
    "лето": (6, 7, 8), "лета": (6, 7, 8), "лету": (6, 7, 8),
    "летом": (6, 7, 8), "летние": (6, 7, 8), "летний": (6, 7, 8),
    "осень": (9, 10, 11), "осени": (9, 10, 11), "осенью": (9, 10, 11),
    "осенние": (9, 10, 11), "осенний": (9, 10, 11),
}
ASK_MONTHS = {
    "январе": 1, "январь": 1, "января": 1, "феврале": 2, "февраль": 2,
    "февраля": 2, "марте": 3, "март": 3, "марта": 3, "апреле": 4,
    "апрель": 4, "апреля": 4, "мае": 5, "май": 5, "мая": 5, "июне": 6,
    "июнь": 6, "июня": 6, "июле": 7, "июль": 7, "июля": 7, "августе": 8,
    "август": 8, "августа": 8, "сентябре": 9, "сентябрь": 9, "сентября": 9,
    "октябре": 10, "октябрь": 10, "октября": 10, "ноябре": 11,
    "ноябрь": 11, "ноября": 11, "декабре": 12, "декабрь": 12, "декабря": 12,
}
# Слова, которые ничего не описывают: без них смысловой запрос чище.
ASK_NOISE = {
    "фото", "фотки", "фотка", "фотографии", "фотография", "фотографию",
    "снимки", "снимок", "снимка", "кадры", "кадр", "видео", "ролик",
    "покажи", "найди", "найти", "мне", "нам", "все", "всё", "где", "когда",
    "наш", "наши", "наше", "нашлись", "есть", "ли", "пожалуйста", "архив",
    "архиве", "за", "из", "на", "в", "с", "по", "и", "а", "у", "о", "об",
}
ASK_PLACES = {"ts": 0.0, "list": []}
ASK_PLACES_TTL = 600.0
SEARCH_TIMEOUT = settings.search_timeout
# Глубина пула смыслового поиска. Одна и та же с фильтром по дате и без него:
# иначе цифры не бьются — сумма «по годам» выходит больше общего числа.
#
# Почему не больше: за топ-1000 косинус упирается в дно распределения
# (0,074 против top1 0,142), и глубже идёт уже шум. С k=5000 «море» без
# фильтра показывало 4399 фото — враньё.
# Плата за честность: в узком месяце результатов мало (июль 2019 + «море» = 1).
# Это не баг, а настоящее пересечение: из тысячи лучших морских кадров только
# один снят в том июле.
SEARCH_MAX_K = 1000
# «Собрать альбом» из выборки: больше в один альбом не кладём
ID_MAX = 5000
SEARCH_HEALTH = {"ok": None, "ts": 0.0}
SEARCH_HEALTH_TTL = 30.0
SCAN_ON_START = settings.scan_on_start
# Срок жизни публичной ссылки на фото (дни). 0 = бессрочно.
SHARE_TTL_DAYS = settings.share_ttl_days
RESCAN_SECONDS = settings.rescan_seconds
# Кука сессии: на LAN по http без Secure, иначе браузер её не отдаст.
COOKIE_SECURE = settings.cookie_secure

# Грубая защита от перебора: 8 промахов с одного IP — пауза на 60 с.
LOGIN_FAILS = {}
LOGIN_LOCK = threading.Lock()
LOGIN_MAX_FAILS = 8
LOGIN_WINDOW = 60.0

# Адреса обратных прокси, которым можно верить в заголовках X-Real-IP /
# X-Forwarded-For. За прокси иначе все клиенты выглядят как один IP и лимит
# попыток входа становится общим на весь интернет.
TRUSTED_PROXIES = settings.trusted_proxies

# Рендер миниатюр ограничен 3 одновременно: иначе сетка из 120 плиток даёт
# 120 потоков, и каждый держит распакованный кадр (3456×4608 RGB ≈ 47 МБ).
RENDER_SEM = threading.BoundedSemaphore(3)
# Обложки видео — отдельная очередь в два слота: ffmpeg при разборе 4K-кадра
# ест сотни мегабайт, а на NAS всего 2 ГБ на контейнер. Фото рендерятся
# отдельным семафором и обложки им не мешают.
POSTER_SEM = threading.BoundedSemaphore(2)

IMG_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".heif",
            ".tif", ".tiff", ".avif", ".jfif"}
# Видео лежит в той же таблице, что и фото: сетка, годы, папки и ссылки
# работают одинаково, различает их только поле kind.
VID_EXTS = {".mp4", ".m4v", ".mov", ".3gp", ".3gpp", ".avi", ".mkv",
            ".webm", ".mts", ".m2ts", ".mpg", ".mpeg", ".wmv", ".flv",
            ".ogv", ".ts"}
MEDIA_EXTS = IMG_EXTS | VID_EXTS

# Content-Type по расширению: и для отдачи файла, и для скачивания по ссылке.
CTYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
    ".heic": "image/heic", ".heif": "image/heif", ".avif": "image/avif",
    ".tif": "image/tiff", ".tiff": "image/tiff", ".jfif": "image/jpeg",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".3gp": "video/3gpp", ".3gpp": "video/3gpp", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".avi": "video/x-msvideo",
    ".mts": "video/mp2t", ".m2ts": "video/mp2t", ".ts": "video/mp2t",
    ".mpg": "video/mpeg", ".mpeg": "video/mpeg", ".wmv": "video/x-ms-wmv",
    ".flv": "video/x-flv", ".ogv": "video/ogg",
}
SKIP_DIRS = {"@DockerData", "@apps", "@cache", "@system", "@thumbnail", "@videoframe",
             "@TerraSyncTrash", "@desktop", "@zlog", "lost+found", "@RecycleBox"}
SKIP_FILE_PREFIXES = (".trashed-", ".@__thumb", "@eaDir", "._")
SKIP_FILE_NAMES = {"Thumbs.db", "desktop.ini"}
# Assets live in <repo>/web (formerly static/). The path is resolved from the
# package location so the container layout (/app/src/gallery + /app/web) works
# without extra configuration; STATIC_DIR overrides it when needed.
STATIC_DIR = settings.static_dir

SCAN = {
    "running": False, "seen": 0, "added": 0, "updated": 0, "removed": 0,
    "errors": 0, "started": None, "finished": None, "current": "", "last_error": "",
    # Сколько файлов ожидаем найти: от этого считается процент у кнопки.
    "expect": 0,
}
SCAN_LOCK = threading.Lock()
FOLDER_CACHE = {"ts": 0.0, "data": {}}
# Список альбомов (папки + обложки) считается редко меняющимся: кэш на минуту,
# сбрасывается вместе с папками, как только меняется состав фото.
ALBUMS_CACHE = {"ts": 0.0, "data": {}}


def drop_caches():
    """Данные фото изменились — забыть и папки, и альбомы."""
    FOLDER_CACHE["ts"] = 0.0
    FOLDER_CACHE["data"].clear()
    ALBUMS_CACHE["ts"] = 0.0
    ALBUMS_CACHE["data"].clear()


# ---------------------------------------------------------------- database ---
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.create_function("fold", 1, fold, deterministic=True)
    return conn


def init_db():
    parent = os.path.dirname(DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with db() as conn:
        uploads.ensure_schema(conn)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS photos (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   path TEXT NOT NULL UNIQUE,
                   root TEXT NOT NULL,
                   rel TEXT NOT NULL,
                   name TEXT NOT NULL,
                   ext TEXT NOT NULL,
                   size INTEGER NOT NULL,
                   mtime REAL NOT NULL,
                   taken REAL,
                   w INTEGER,
                   h INTEGER,
                   err TEXT,
                   name_fold TEXT
               )"""
        )
        # Готовая свёрнутая форма имени: fold() — питоновская функция, и любой
        # запрос с fold(name) заставляет SQLite прогонять её по всем строкам
        # (24 806 → 250–500 мс). Колонка считается один раз при вставке.
        cols = [r[1] for r in conn.execute("PRAGMA table_info(photos)")]
        if "name_fold" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN name_fold TEXT")
            cols.append("name_fold")
        # kind: 'photo' или 'video'. dur — длительность видео в секундах.
        # Колонки добавляются миграцией: база уже живёт с 25 тысячами строк.
        if "kind" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN kind TEXT NOT NULL"
                         " DEFAULT 'photo'")
            cols.append("kind")
        if "dur" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN dur REAL")
            cols.append("dur")
        # hidden: файл скрыт от всех, кроме админа. Сам файл остаётся на месте —
        # это не корзина: снять галочку можно в любой момент, и ничего не пропадёт.
        if "hidden" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
            cols.append("hidden")
        # taken_fixed: дату правил человек (админка). Скан такую строку не перезаписывает:
        # EXIF в файле остаётся прежним, а показанная дата — та, что поставили руками.
        if "taken_fixed" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN taken_fixed INTEGER NOT NULL DEFAULT 0")
            cols.append("taken_fixed")
        # Место съёмки: координаты из EXIF и ближайший город из справочника
        # (data/cities_ru.tsv). place_fold — свёрнутое имя города, по нему ищет
        # строка поиска; lat/lon отдаём клиенту, он показывает их в просмотре.
        if "lat" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN lat REAL")
            cols.append("lat")
        if "lon" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN lon REAL")
            cols.append("lon")
        if "place" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN place TEXT")
            cols.append("place")
        if "place_fold" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN place_fold TEXT")
            cols.append("place_fold")
        # geo_tried: файл уже смотрели на предмет координат. Нужен, чтобы
        # досчёт после обновления не перечитывал 28 тысяч файлов при каждом
        # старте — у большинства снимков GPS нет вовсе.
        if "geo_tried" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN geo_tried INTEGER NOT NULL DEFAULT 0")
            cols.append("geo_tried")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_hidden ON photos(hidden)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_kind ON photos(kind)")
        # Кэш перекодированных копий: path → состояние (done/fail/skip/gone).
        # Отдельная таблица, потому что к сканированию она отношения не имеет.
        conn.execute("CREATE TABLE IF NOT EXISTS proxy ("
                     " path TEXT PRIMARY KEY, state TEXT NOT NULL,"
                     " ts REAL NOT NULL, codec TEXT)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_name_fold"
                     " ON photos(name_fold)")
        if conn.execute("SELECT COUNT(*) FROM photos WHERE name_fold IS NULL"
                        ).fetchone()[0]:
            conn.executemany(
                "UPDATE photos SET name_fold = ? WHERE id = ?",
                [(fold(r[1]), r[0]) for r in conn.execute(
                    "SELECT id, name FROM photos WHERE name_fold IS NULL")])
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_taken ON photos(taken)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_mtime ON photos(mtime)")
        # Галерея всегда листает по COALESCE(taken, mtime) DESC. Без индекса
        # на выражении SQLite сортирует все 24 806 строк на каждый лист:
        # 40 мс на первом, 103 мс на шестом тысяче. С индексом — 1 и 12 мс.
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_sort"
                     " ON photos(COALESCE(taken, mtime) DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_root ON photos(root)")
        # Публичные ссылки на отдельные фото: живут вне сессии, отдаются без входа.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS shares (
                   token TEXT PRIMARY KEY,
                   path TEXT NOT NULL,
                   name TEXT NOT NULL,
                   created REAL NOT NULL,
                   expires REAL NOT NULL,
                   created_by INTEGER,
                   views INTEGER NOT NULL DEFAULT 0
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_shares_path ON shares(path)")
        # Глобальные настройки (одна строка на ключ). Правит только админ.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS settings (
                   key TEXT PRIMARY KEY,
                   value TEXT NOT NULL
               )"""
        )
        # Оценки «это документ/скан/схема». Считаются офлайн (на хосте),
        # сюда только импортируются: в контейнере нет ни numpy, ни torch.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS doc_flags (
                   photo_id INTEGER PRIMARY KEY,
                   score REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_doc_flags_score ON doc_flags(score)")
        # Оценки обученного фильтра мусора. ОТДЕЛЬНАЯ таблица от doc_flags:
        # doc_flags — ручная офлайн-модель документов, trash_flags — центроид
        # на ручных отметках админа. Шкалы разные, смешивать нельзя.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS trash_flags (
                   photo_id INTEGER PRIMARY KEY,
                   score REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_trash_flags_score"
                     " ON trash_flags(score)")
        # Ручные отметки администратора: «это мусор» / «это не мусор».
        # label 1 = мусор, 0 = явно не мусор (защита от ложных срабатываний).
        # По этим отметкам на хосте обучается классификатор, результат едет
        # обратно в doc_flags. Здесь только хранилище, никаких вычислений.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS doc_label (
                   photo_id INTEGER PRIMARY KEY,
                   label INTEGER NOT NULL,
                   created REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_doc_label_label ON doc_label(label)")
        # Избранное: личные закладки. Ключ (пользователь, файл) — у каждого свой
        # список, поэтому user_id обязателен: «сердечко» Вовы не должно всплывать
        # у Ксюши. Отдельная таблица, а не колонка в photos: фото пересканируются
        # и строки перезаписываются, закладки при этом должны выжить.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS favorites (
                   user_id INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (user_id, photo_id)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id, ts DESC)")
        # Заметки к фото и видео: общие на всю семью, с автором. Отдельная
        # таблица, а не колонка в photos: строки фото перезаписывает скан,
        # а заметки должны выжить. Видны всем, кому видно само фото.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS photo_notes (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   photo_id INTEGER NOT NULL,
                   user_id INTEGER NOT NULL,
                   text TEXT NOT NULL,
                   created REAL NOT NULL,
                   updated REAL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photo_notes_photo"
                     " ON photo_notes(photo_id, created)")
        # Нормализованный текст заметки: по нему идёт поиск, иначе «Ёлка»
        # не находится запросом «елка», а «ПОЕЗДКА» — запросом «поездка».
        cols = [r[1] for r in conn.execute("PRAGMA table_info(photo_notes)")]
        if "text_fold" not in cols:
            conn.execute("ALTER TABLE photo_notes"
                         " ADD COLUMN text_fold TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photo_notes_fold"
                     " ON photo_notes(text_fold)")
        # Бэкфилл: заметки, написанные до появления колонки, иначе поиск их
        # не увидит. Один раз, по пустому text_fold.
        if conn.execute("SELECT COUNT(*) FROM photo_notes WHERE text_fold = ''"
                        ).fetchone()[0]:
            conn.executemany(
                "UPDATE photo_notes SET text_fold = ? WHERE id = ?",
                [(fold2(r[1]), r[0]) for r in conn.execute(
                    "SELECT id, text FROM photo_notes WHERE text_fold = ''")])
        # Виртуальные альбомы: не папки на диске, а списки фото в базе.
        # owner_id IS NULL — общий альбом (создаёт только админ), иначе личный.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS albums (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   title TEXT NOT NULL,
                   owner_id INTEGER,
                   created_ts REAL NOT NULL
               )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_photos (
                   album_id INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (album_id, photo_id)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_photos_photo ON album_photos(photo_id)")
        # visible_all: владелец сам открыл альбом всем. По умолчанию закрыт —
        # альбомы личные, пока человек не решил иначе.
        acols = [r[1] for r in conn.execute("PRAGMA table_info(albums)")]
        if "visible_all" not in acols:
            conn.execute("ALTER TABLE albums ADD COLUMN visible_all INTEGER NOT NULL DEFAULT 0")
        # Альбом, который человек спрятал у себя: чужой альбом открыли всем или
        # выдали доступ, а видеть его в своей полке он не хочет. Скрытие личное:
        # на других не влияет, вернуть можно в настройках → «Просмотр» (30.12).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_hidden (
                   user_id INTEGER NOT NULL,
                   album_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (user_id, album_id)
               )"""
        )
        # Кому выдан доступ к альбому (админ раздаёт вручную).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_access (
                   album_id INTEGER NOT NULL,
                   user_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (album_id, user_id)
               )"""
        )
        # Гостевые ссылки на альбом: /g/<токен> без входа. Пароль (если задан)
        # лежит хешем, expires = NULL — бессрочно, can_upload — можно ли досылать.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_links (
                   token TEXT PRIMARY KEY,
                   album_id INTEGER NOT NULL,
                   created REAL NOT NULL,
                   expires REAL,
                   password TEXT,
                   can_upload INTEGER NOT NULL DEFAULT 1,
                   created_by INTEGER,
                   views INTEGER NOT NULL DEFAULT 0,
                   uploads INTEGER NOT NULL DEFAULT 0
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_links_album"
                     " ON album_links(album_id)")
        # События: «собрать альбом из этого дня?» Событие считается на лету
        # из дат, мест и пауз; в базе живут только два следа — какие события
        # человек отклонил («Не надо») и какой альбом из какого события вырос.
        # Ключ события: ev:<начало в секундах>:<город>. Он не зависит от
        # порядка обхода, поэтому отклонение переживает пересчёт.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS event_skip (
                   key TEXT PRIMARY KEY,
                   created REAL NOT NULL
               )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_events (
                   album_id INTEGER PRIMARY KEY,
                   key TEXT NOT NULL,
                   start_ts REAL NOT NULL,
                   end_ts REAL NOT NULL,
                   place TEXT,
                   created REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_events_key"
                     " ON album_events(key)")
        # Кластеры лиц. Считаются офлайн на хосте (InsightFace + greedy centroid),
        # сюда импортируются. Имя кластера задаёт админ, оно же — метка человека.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS face_cluster (
                   id INTEGER PRIMARY KEY,
                   size INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL,
                   x1 REAL, y1 REAL, x2 REAL, y2 REAL,
                   name TEXT
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_cluster_size ON face_cluster(size DESC)")
        # Дата рождения человека: по ней ищется «день рождения мамы».
        # Храним ISO-дату; год может отсутствовать — тогда «--05-14».
        cols_fc = {r[1] for r in conn.execute("PRAGMA table_info(face_cluster)")}
        if "birth" not in cols_fc:
            conn.execute("ALTER TABLE face_cluster ADD COLUMN birth TEXT")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS face_member (
                   face_id INTEGER PRIMARY KEY,
                   cluster_id INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_member_cl ON face_member(cluster_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_member_photo ON face_member(photo_id)")
        # Псевдонимы: у одного человека может быть несколько имён («Вова»,
        # «Владимир», «Вовка»). Храним каждое отдельно, чтобы поиск не склеивал
        # соседние слова из строки «Вова, Владимир».
        conn.execute(
            """CREATE TABLE IF NOT EXISTS face_alias (
                   cluster_id INTEGER NOT NULL,
                   alias TEXT NOT NULL,
                   alias_fold TEXT NOT NULL,
                   PRIMARY KEY (cluster_id, alias_fold)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_alias_fold ON face_alias(alias_fold)")
        # Формы имён: падежи и «домашние» варианты. Нужны, чтобы «Вовы»
        # находило Вову точно, без нечёткого угадывания.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS name_form (
                   form_fold TEXT NOT NULL,
                   cluster_id INTEGER NOT NULL,
                   alias_fold TEXT NOT NULL,
                   PRIMARY KEY (form_fold, cluster_id)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_name_form_fold ON name_form(form_fold)")
        # Родня на пользователя: «мама» у Вовы — Галя, у Ксюши — Баба Ната.
        # Ключ — тройка (пользователь, термин, человек): одно и то же слово
        # бывает у двух людей сразу — два брата, две бабушки. С прежним ключом
        # (пользователь, термин) второй молча затирал первого, и в редакторе
        # это выглядело как «ввожу роль, а она исчезает».
        conn.execute(
            """CREATE TABLE IF NOT EXISTS user_kin (
                   user_id INTEGER NOT NULL,
                   term TEXT NOT NULL,
                   term_fold TEXT NOT NULL,
                   cluster_id INTEGER NOT NULL,
                   PRIMARY KEY (user_id, term_fold, cluster_id)
               )"""
        )
        # Старая база: ключ без cluster_id. Перекладываем и меняем схему.
        pk_cols = [r[1] for r in conn.execute("PRAGMA table_info(user_kin)")
                   if r[5]]
        if "cluster_id" not in pk_cols:
            conn.execute("ALTER TABLE user_kin RENAME TO user_kin_old")
            conn.execute(
                """CREATE TABLE user_kin (
                       user_id INTEGER NOT NULL,
                       term TEXT NOT NULL,
                       term_fold TEXT NOT NULL,
                       cluster_id INTEGER NOT NULL,
                       PRIMARY KEY (user_id, term_fold, cluster_id)
                   )"""
            )
            conn.execute(
                "INSERT OR IGNORE INTO user_kin(user_id, term, term_fold, cluster_id)"
                " SELECT user_id, term, term_fold, cluster_id FROM user_kin_old"
            )
            conn.execute("DROP TABLE user_kin_old")
        # Разовое заполнение для имён, заданных до появления псевдонимов.
        have = conn.execute("SELECT COUNT(*) FROM face_alias").fetchone()[0]
        if not have:
            for cid, name in conn.execute(
                    "SELECT id, name FROM face_cluster "
                    "WHERE name IS NOT NULL AND name <> ''").fetchall():
                conn.execute(
                    "INSERT OR IGNORE INTO face_alias VALUES (?, ?, ?)",
                    (cid, name, fold(name)))
        # Формы пересобираем при каждом старте: их десятки на кластер, зато
        # таблица не разъезжается с правилами после правки кода (было:
        # «тёщой» вместо «тёщей» до повторного сохранения имени).
        for (cid,) in conn.execute(
                "SELECT DISTINCT cluster_id FROM face_alias").fetchall():
            rebuild_name_forms(conn, cid)
        conn.commit()
    with db() as conn:
        auth.init_auth(conn)


# ------------------------------------------------------------ permissions ---
DEFAULT_SEARCH_DELAY_MS = 1200
SEARCH_DELAY_MIN = 300
SEARCH_DELAY_MAX = 5000

# Пункты воронки. "" (всё) в настройке зовётся "all": пустую строку в CSV не запишешь.
# "all" в списке = включено всé и поштучно менять нельзя (остальные галочки серые).
FUNNEL_CODES = ("all", "photo", "video", "fav", "notes", "hidden")


def get_setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else default


def set_setting(conn, key, value):
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value)))
    conn.commit()


def funnel_kinds(conn):
    """Какие пункты воронки (Всё / Фото / Видео / Избранное) видят обычные
    пользователи. Админ видит все всегда и отмечает галочками в самой воронке.
    Код "all" в списке = включено всё (это и значение по умолчанию): клиенты
    трактуют его как «все пункты разрешены». Пустое или битое значение =
    тоже всё включено: настройка никого не должна оставлять без единого фильтра.
    """
    try:
        raw = str(get_setting(conn, "funnel_kinds", "") or "").strip()
    except Exception:
        raw = ""
    if not raw:
        return ["all"]
    out = []
    for part in raw.split(","):
        code = part.strip()
        if code in FUNNEL_CODES and code not in out:
            out.append(code)
    return out or ["all"]


def search_delay_ms(conn):
    """Задержка авто-поиска после последней буквы, мс. Общая для всех."""
    try:
        val = int(get_setting(conn, "search_delay_ms", DEFAULT_SEARCH_DELAY_MS))
    except (TypeError, ValueError):
        return DEFAULT_SEARCH_DELAY_MS
    return max(SEARCH_DELAY_MIN, min(SEARCH_DELAY_MAX, val))


DOC_THRESHOLD = 0.90
DOC_THRESHOLD_MIN = -1.0
DOC_THRESHOLD_MAX = 1.0
DOC_THRESHOLD_DEFAULT = 0.85
TRASH_FLAG = {"val": None, "ts": 0.0}
DOCS_FLAG = {"on": None, "ts": 0.0}
# «Прятать похожий мусор» — отдельный флаг, чтобы переключатель документов
# не прятал всё подряд (см. junk_hidden()).
JUNK_FLAG = {"on": None, "ts": 0.0}


def doc_threshold():
    """Порог скрытия мусора для обученного фильтра (trash_flags).

    Хранится в settings: шкала после обучения другая (0 — типичное фото,
    1 — типичный мусор), поэтому порог обязан быть настраиваемым.
    """
    now = time.time()
    if TRASH_FLAG["val"] is not None and now - TRASH_FLAG["ts"] < 30:
        return TRASH_FLAG["val"]
    try:
        with db() as conn:
            raw = get_setting(conn, "doc_threshold", DOC_THRESHOLD_DEFAULT)
        val = float(raw)
    except (TypeError, ValueError, sqlite3.Error):
        val = DOC_THRESHOLD_DEFAULT
    val = max(DOC_THRESHOLD_MIN, min(DOC_THRESHOLD_MAX, val))
    TRASH_FLAG["val"] = val
    TRASH_FLAG["ts"] = now
    return val


DOCS_THR = {"val": None, "ts": 0.0}


def docs_threshold():
    """Порог распознавания документов (модель doc_flags), из настроек.

    Раньше это была константа DOC_THRESHOLD, а настройка doc_threshold
    управляла только мусором. Пороги — разные вещи: документы и «мусор»
    (обученный на метках админа фильтр) настраиваются отдельно, поэтому
    у документов теперь своя настройка docs_threshold.
    """
    now = time.time()
    if DOCS_THR["val"] is not None and now - DOCS_THR["ts"] < 30:
        return DOCS_THR["val"]
    try:
        with db() as conn:
            raw = get_setting(conn, "docs_threshold", DOC_THRESHOLD)
        val = float(raw)
    except (TypeError, ValueError, sqlite3.Error):
        val = DOC_THRESHOLD
    val = max(DOC_THRESHOLD_MIN, min(DOC_THRESHOLD_MAX, val))
    DOCS_THR["val"] = val
    DOCS_THR["ts"] = now
    return val


def junk_hidden():
    """Прятать ли «похожий мусор» (модель trash_flags).

    Отдельный флаг, а не тот же самый, что у документов: раньше один
    переключатель прятал и сканы бумаг, и просто мусор, хотя это разные вещи.
    По умолчанию включён — так было до разделения, поведение не меняется.
    """
    now = time.time()
    if JUNK_FLAG["on"] is not None and now - JUNK_FLAG["ts"] < 30:
        return JUNK_FLAG["on"]
    try:
        with db() as conn:
            raw = str(get_setting(conn, "hide_junk", "1")).strip().lower()
        on = raw in ("1", "true", "yes", "on")
    except sqlite3.Error:
        on = True
    JUNK_FLAG["on"] = on
    JUNK_FLAG["ts"] = now
    return on


def docs_hidden():
    """Включена ли настройка «скрывать документы» (кэш 30 с, чтобы не лезть в БД)."""
    now = time.time()
    if DOCS_FLAG["on"] is not None and now - DOCS_FLAG["ts"] < 30:
        return DOCS_FLAG["on"]
    try:
        with db() as conn:
            raw = str(get_setting(conn, "hide_documents", "0")).strip().lower()
        on = raw in ("1", "true", "yes", "on")
    except sqlite3.Error:
        on = False
    DOCS_FLAG["on"] = on
    DOCS_FLAG["ts"] = now
    return on


def hide_cond(prefix="id"):
    """SQL-условие «фото сейчас скрыто» + параметры.

    Ручная отметка админа сильнее автоматической оценки:
      label 1 — скрыто всегда, даже если настройка выключена;
      label 0 — не скрыто никогда, даже если оценка выше порога.
    """
    parts = ["%s IN (SELECT photo_id FROM doc_label WHERE label = 1)" % prefix]
    params = []
    no_keep = "%s NOT IN (SELECT photo_id FROM doc_label WHERE label = 0)" % prefix
    # Документы и мусор — две разные модели и две разные галочки: «документы»
    # отвечает только за сканы бумаг, за мусор — свой переключатель.
    if docs_hidden():
        parts.append(
            "(%s IN (SELECT photo_id FROM doc_flags WHERE score >= ?) AND %s)"
            % (prefix, no_keep))
        params.append(docs_threshold())
    if junk_hidden():
        parts.append(
            "(%s IN (SELECT photo_id FROM trash_flags WHERE score >= ?) AND %s)"
            % (prefix, no_keep))
        params.append(doc_threshold())
    return "(" + " OR ".join(parts) + ")", params


def doc_sql():
    """ФИЛЬТР-ИСКЛЮЧЕНИЕ: (clause, params) или (None, []) если скрывать нечего.

    Возвращает готовое «NOT (...)· — все вызывающие добавляют его через AND.
    """
    cond, params = hide_cond()
    if not cond or cond == "()":
        return None, []
    return "NOT " + cond, params


def access_sql(user):
    """Права + скрытие документов одним куском: (clause, params) или (None, []).

    None означает «нельзя показать ничего» (нет прав).
    """
    clause, params = visible_sql(user)
    if clause is None:
        return None, []
    doc, docparams = doc_sql()
    if doc:
        clause = "(" + clause + ") AND " + doc
        params = list(params) + docparams
    return clause, params


def hidden_photo_path(real):
    """Скрыт ли файл вручную (колонка hidden) — защита прямых ссылок на /img/."""
    try:
        with db() as conn:
            row = conn.execute(
                "SELECT 1 FROM photos WHERE path = ? AND hidden = 1 LIMIT 1",
                (real,)).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def doc_hidden_path(real):
    """Скрыт ли конкретный файл как документ/мусор (защита прямых ссылок на /img/)."""
    try:
        with db() as conn:
            row = conn.execute(
                "SELECT 1 FROM photos p JOIN doc_label d ON d.photo_id = p.id"
                " WHERE p.path = ? AND d.label = 1 LIMIT 1",
                (real,)).fetchone()
            if row is not None:
                return True
            # Документы и мусор — разные галочки, поэтому и проверяем по частям.
            checks = []
            if docs_hidden():
                checks.append("p.id IN (SELECT photo_id FROM doc_flags WHERE score >= ?)")
            if junk_hidden():
                checks.append("p.id IN (SELECT photo_id FROM trash_flags WHERE score >= ?)")
            if not checks:
                return False
            params = [real]
            if docs_hidden():
                params.append(docs_threshold())
            if junk_hidden():
                params.append(doc_threshold())
            row = conn.execute(
                "SELECT 1 FROM photos p where p.path = ? AND p.id NOT IN"
                " (SELECT photo_id FROM doc_label WHERE label = 0) AND ("
                + " OR ".join(checks) + ")"
                " LIMIT 1", params).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def scan_pct():
    """Прогресс полного скана в процентах — для подписи у кнопки.

    Скан идёт фоном и может занять минуты, поэтому клиенты не держат запрос,
    а опрашивают состояние: плашка «Сохранение…» тут была бы враньём.
    """
    if SCAN["running"]:
        exp = int(SCAN.get("expect") or 0)
        if exp <= 0:
            return 0
        return max(1, min(99, int(SCAN["seen"] * 100 / exp)))
    return 100 if SCAN.get("finished") else 0


def can_hide(user):
    """Может ли человек скрывать фото от всех.

    Админ — всегда. Обычному пользователю это право выдаётся галочкой в его
    карточке: полных админских прав при этом не появляется, только глазик
    в просмотре.
    """
    if not user:
        return False
    return bool(user.get("is_admin") or user.get("can_hide"))


def can_delete(user):
    """Может ли человек удалять фото (файл уезжает в корзину на сервере)."""
    if not user:
        return False
    return bool(user.get("is_admin") or user.get("can_delete"))


def personal_dir(user):
    """Личный каталог человека на диске.

    Загрузчик кладёт файлы в `<корень>/<логин>/phone`, значит личный каталог —
    это `<корень>/<логин>`: он создаётся вместе с учёткой, и в нём человек
    распоряжается своими файлами сам. Логика пути повторяет `uploads._base_dir`,
    чтобы «своё» в правах и «своё» в загрузке не разъезжались.
    """
    if not user:
        return ""
    try:
        base = uploads._base_dir(user) or ""
    except Exception:
        return ""
    if not base:
        return ""
    return os.path.dirname(base.rstrip("/")) or ""


def in_personal(path, user):
    """Лежит ли файл в личном каталоге этого человека."""
    d = personal_dir(user)
    if not d or not path:
        return False
    # Сравниваем нормализованные строки: realpath на каждый кадр — лишние
    # syscall'ы в ленте, а пути в базе и так абсолютные и без «..».
    d = os.path.normpath(d)
    p = os.path.normpath(path)
    return p == d or p.startswith(d + "/")


def media_rights(user, path):
    """Что человек может сделать именно с этим файлом: (скрыть, удалить).

    Право даётся галочками в карточке учётки, но в **своём личном каталоге**
    оно есть всегда: иначе человек не смог бы убрать собственный случайный
    снимок, а админ бегал бы за ним с галочкой.
    """
    if not user:
        return False, False
    if user.get("is_admin"):
        return True, True
    hide_ok = can_hide(user)
    del_ok = can_delete(user)
    if hide_ok and del_ok:
        return True, True
    if in_personal(path, user):
        return True, True
    return hide_ok, del_ok


def media_allowed(user, pid, need):
    """Разрешено ли скрыть/удалить фото с этим id (проверка по пути файла)."""
    if not user:
        return False
    if user.get("is_admin"):
        return True
    with db() as conn:
        row = conn.execute("SELECT path FROM photos WHERE id = ?",
                           (int(pid),)).fetchone()
    if row is None:
        return False
    hide_ok, del_ok = media_rights(user, row["path"])
    return hide_ok if need == "hide" else del_ok


def user_roots(user):
    """Корни, доступные пользователю. Админ видит всё.

    Всегда пересекаем с ROOTS: выданный путь вне корней — невалидный
    (защита от того, что админ по ошибке выдал /etc).
    """
    if user is None:
        return []
    if user["is_admin"]:
        return list(ROOTS)
    out = []
    for p in user["roots"]:
        for root in ROOTS:
            if p == root or p.startswith(root + "/"):
                out.append(p)
                break
    return out


def user_deny(user):
    """Пути, вычеркнутые из выданного корня (только для этого человека)."""
    if not user:
        return []
    return list(user.get("deny") or [])


def denied_path(real, user):
    """Лежит ли путь внутри вычеркнутой папки."""
    if not real:
        return False
    for d in user_deny(user):
        rd = os.path.realpath(d)
        if real == rd or real.startswith(rd + os.sep):
            return True
    return False


def own_upload_base(user):
    """Личная папка выгрузок с телефона — то, что человек точно должен видеть.

    Считается там же, где кладёт файлы загрузчик (`uploads._base_dir`), иначе
    получится «счётчик есть, а внутри пусто».
    """
    if not user:
        return ""
    try:
        # The module is imported once at the top of this file; a local
        # `import uploads` stopped resolving after the move to the `gallery`
        # package and silently disabled personal-folder rights.
        return uploads._base_dir(user) or ""
    except Exception:
        return ""


def folder_roots(user):
    """Корни для окна папок.

    У «только альбомы» корней нет, но если он включил выгрузку с телефона,
    у него есть своя папка — иначе кнопка 📁 открывала бы пустой список,
    хотя файлы на диске лежат.
    """
    roots = list(user_roots(user))
    if user and user.get("albums_only") and not user.get("is_admin") \
            and user.get("phone_upload"):
        base = own_upload_base(user)
        if base:
            real = os.path.realpath(base)
            if real not in [os.path.realpath(r) for r in roots]:
                roots.append(base)
    return roots


def allowed_path(real, user):
    """Лежит ли resolved-путь внутри доступных пользователю корней."""
    if not real:
        return False
    if user and user.get("albums_only") and not user.get("is_admin"):
        # Свои выгрузки с телефона доступны всегда: галочку он включил сам,
        # файлы лежат в его папке, и «только альбомы» их не отменяет.
        base = own_upload_base(user)
        if base:
            rb = os.path.realpath(base)
            if real == rb or real.startswith(rb + os.sep):
                return True
        # прямые ссылки /img/ и /share/ для такого пользователя — только из альбомов
        return album_path_visible(real, user)
    # Файл из альбома, который открыт всем или выдан этому человеку: альбом и есть
    # разрешение, чужие корни тут ни при чём. Без этого альбом в полке виден,
    # а внутри пусто — ровно то, на что наткнулся Вова 28.12.
    if user and not user.get("is_admin") and album_path_visible(real, user):
        return True
    if user and not user.get("is_admin") and denied_path(real, user):
        return False
    for root in user_roots(user):
        rroot = os.path.realpath(root)
        if real == rroot or real.startswith(rroot + os.sep):
            return True
    return False


def valbum_can_view(user, vid, conn):
    """Можно ли этому человеку смотреть альбом."""
    if user["is_admin"]:
        return True
    row = conn.execute("SELECT owner_id, visible_all FROM albums WHERE id = ?",
                       (vid,)).fetchone()
    if row is None:
        return False
    if row["owner_id"] is None or row["owner_id"] == user["id"]:
        return True
    # Владелец открыл альбом всем — смотреть может любой вошедший.
    if row["visible_all"]:
        return True
    return conn.execute(
        "SELECT 1 FROM album_access WHERE album_id = ? AND user_id = ?",
        (vid, user["id"])).fetchone() is not None


def valbum_can_edit(user, vid, conn):
    """Менять состав альбома: владелец или админ. Общий альбом правит только админ."""
    if user["is_admin"]:
        return True
    row = conn.execute("SELECT owner_id FROM albums WHERE id = ?", (vid,)).fetchone()
    return row is not None and row["owner_id"] == user["id"]


def hide_one(pid, on=None):
    """Скрыть или вернуть один файл. Возвращает (код ответа, тело)."""
    with db() as conn:
        row = conn.execute(
            "SELECT id, hidden FROM photos WHERE id = ?", (pid,)).fetchone()
        if row is None:
            return 404, {"error": "not found", "id": pid}
        want = (not bool(row["hidden"])) if on is None else bool(on)
        conn.execute("UPDATE photos SET hidden = ? WHERE id = ?",
                     (1 if want else 0, pid))
        auto_off = False
        if not want:
            # «Вернуть» из скрытых должно возвращать по-настоящему. Файл мог
            # быть спрятан не руками, а моделью документов/мусора — тогда без
            # метки «не мусор» он остался бы скрытым, и кнопка бы «не работала».
            has_auto = conn.execute(
                "SELECT 1 FROM doc_flags WHERE photo_id = ? AND score >= ?"
                " UNION ALL SELECT 1 FROM trash_flags WHERE photo_id = ? AND score >= ?"
                " LIMIT 1", (pid, docs_threshold(), pid, doc_threshold())).fetchone()
            if has_auto:
                conn.execute(
                    "INSERT OR REPLACE INTO doc_label (photo_id, label, created)"
                    " VALUES (?, 0, ?)", (pid, time.time()))
                conn.commit()
                auto_off = True
        conn.commit()
    return 200, {"id": pid, "hidden": want, "auto_off": auto_off}


def delete_one(pid):
    """Убрать один файл в корзину и вычистить его записи. (код, тело)."""
    with db() as conn:
        row = conn.execute("SELECT id, path, name, size FROM photos WHERE id = ?",
                           (pid,)).fetchone()
    if row is None:
        return 404, {"error": "фотография не найдена", "id": pid}
    src = row["path"]
    real = os.path.realpath(src)
    # Только внутри фото-корней и только обычный файл, не симлинк.
    if not valid_root_path(real) or os.path.islink(src):
        return 403, {"error": "файл вне разрешённых корней", "id": pid}
    moved, missing = None, not os.path.exists(real)
    if not missing:
        if not os.path.isfile(real):
            return 409, {"error": "это не обычный файл", "id": pid}
        dest_dir = os.path.join(TRASH_DIR, datetime.now().strftime("%Y-%m-%d"))
        dest = os.path.join(dest_dir, "%d_%s" % (pid, os.path.basename(real)))
        try:
            os.makedirs(dest_dir, exist_ok=True)
            stem, ext = os.path.splitext(dest)
            n = 1
            while os.path.exists(dest):
                dest = "%s-%d%s" % (stem, n, ext)
                n += 1
            try:
                os.replace(src, dest)
            except OSError as exc:
                if exc.errno != errno.EXDEV:
                    raise
                shutil.copy2(src, dest)
                os.unlink(src)
            moved = dest
        except PermissionError:
            return 500, {"error": "нет прав на запись: фото-корни смонтированы "
                                  "только для чтения", "id": pid}
        except OSError as exc:
            return 500, {"error": "не удалось удалить файл: %s" % str(exc)[:150],
                         "id": pid}
    with db() as conn:
        conn.execute("DELETE FROM photos WHERE id = ?", (pid,))
        for table in ("doc_flags", "trash_flags", "doc_label", "album_photos",
                      "photo_notes"):
            conn.execute("DELETE FROM %s WHERE photo_id = ?" % table, (pid,))
    drop_caches()
    return 200, {"ok": True, "id": pid, "name": row["name"],
                 "trashed": moved, "missing": missing}


def parse_ids(data):
    """Достать список id из тела запроса. (ids, ошибка) — ровно одно из двух."""
    if not isinstance(data, dict):
        return None, "нужен JSON"
    raw = data.get("ids")
    if raw is None and data.get("id") is not None:
        raw = [data.get("id")]
    if not isinstance(raw, list):
        return None, "нужен список ids"
    out = []
    for v in raw:
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            continue
    # Больше 500 за раз не берём: это сотни файлов и минуты работы на NAS.
    return out[:500], None


def valid_root_path(path):
    """Путь допускается, если это корень или его потомок (и реально существует)."""
    if not isinstance(path, str) or not path:
        return False
    for root in ROOTS:
        if path == root or path.startswith(root + "/"):
            return True
    return False


def album_path_visible(real, user):
    """Виден ли файл «гостю альбомов»: он должен лежать в доступном ему альбоме."""
    try:
        with db() as conn:
            row = conn.execute(
                "SELECT 1 FROM photos p"
                " JOIN album_photos ap ON ap.photo_id = p.id"
                " JOIN albums al ON al.id = ap.album_id"
                " LEFT JOIN album_access aa ON aa.album_id = al.id AND aa.user_id = ?"
                " WHERE p.path = ? AND (al.owner_id = ? OR al.visible_all = 1"
                " OR aa.user_id IS NOT NULL)"
                " LIMIT 1", (user["id"], real, user["id"])).fetchone()
        return row is not None
    except sqlite3.Error:
        return False


def shared_album_ids(user):
    """Альбомы, которые открыты человеку сверх его корней: всем или лично ему."""
    if not user or user.get("is_admin"):
        return []
    with db() as conn:
        rows = conn.execute(
            "SELECT id FROM albums WHERE visible_all = 1"
            " OR id IN (SELECT album_id FROM album_access WHERE user_id = ?)",
            (user["id"],)).fetchall()
    return [r[0] for r in rows]


def visible_sql(user):
    """SQL-фильтр по допустимым корням: (clause, params) или (None, None) если ничего."""
    if user and user.get("albums_only") and not user.get("is_admin"):
        # «Гость альбомов»: корней у него нет, вся лента закрыта. Видно только то,
        # что лежит в его собственных или выданных ему альбомах.
        clause = ("EXISTS (SELECT 1 FROM album_photos ap"
                  " JOIN albums al ON al.id = ap.album_id"
                  " LEFT JOIN album_access aa ON aa.album_id = al.id AND aa.user_id = ?"
                  " WHERE ap.photo_id = photos.id"
                  " AND (al.owner_id = ? OR al.visible_all = 1"
                  " OR aa.user_id IS NOT NULL))")
        params = [user["id"], user["id"]]
        # Своя папка выгрузок с телефона — исключение из «только альбомы».
        base = own_upload_base(user)
        if base:
            clause = "(" + clause + " OR path LIKE ? ESCAPE '\\')"
            params.append(like_prefix(os.path.realpath(base)) + "/%")
        return clause, params
    roots = user_roots(user)
    if not roots:
        # Корней нет, но альбомы ему всё же открыты — показываем хотя бы их.
        shared = shared_album_ids(user)
        if not shared:
            return None, None
        marks = ",".join("?" * len(shared))
        return ("EXISTS (SELECT 1 FROM album_photos ap WHERE ap.photo_id = photos.id"
                " AND ap.album_id IN (" + marks + "))", list(shared))
    parts, params = [], []
    for root in roots:
        parts.append("path LIKE ? ESCAPE '\\'")
        params.append(like_prefix(os.path.realpath(root)) + "/%")
        if root in ROOTS:
            parts.append("path = ?")
            params.append(os.path.realpath(root))
    clause = "(" + " OR ".join(parts) + ")"
    # Вычеркнутые папки: корень выдан целиком, но эти подпапки — нет.
    dparts, dparams = [], []
    for d in user_deny(user):
        real = os.path.realpath(d)
        dparts.append("path LIKE ? ESCAPE '\\'")
        dparams.append(like_prefix(real) + "/%")
        dparts.append("path = ?")
        dparams.append(real)
    if dparts:
        clause = clause + " AND NOT (" + " OR ".join(dparts) + ")"
        params = params + dparams
    # Альбомы, открытые этому человеку сверх его корней: открытые всем и выданные
    # вручную. Иначе в полке альбом есть, а файлов в нём не видно.
    shared = shared_album_ids(user)
    if shared:
        marks = ",".join("?" * len(shared))
        clause = ("(" + clause + ") OR EXISTS (SELECT 1 FROM album_photos ap"
                  " WHERE ap.photo_id = photos.id AND ap.album_id IN (" + marks + "))")
        params = params + shared
    return clause, params


# ----------------------------------------------------------------- scanner ---
def walk_images():
    for root in ROOTS:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
            for fn in filenames:
                if fn in SKIP_FILE_NAMES or fn.startswith(SKIP_FILE_PREFIXES):
                    continue
                if os.path.splitext(fn)[1].lower() in MEDIA_EXTS:
                    yield os.path.join(dirpath, fn)


def is_video(path):
    return os.path.splitext(path)[1].lower() in VID_EXTS


def run_timeout(cmd, timeout):
    """Запустить процесс и вернуть stdout, но НЕ ждать вечно.

    subprocess.run(timeout=…) не спасает, если ребёнок ушёл в D state на диске:
    kill() отправляет сигнал, а внутренний wait() висит вместе с ним. Здесь
    таймаут завершает попытку и бросает процесс: забирать его код будет
    отдельный демон-поток, а сканирование пойдёт дальше.
    """
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    try:
        out, _ = p.communicate(timeout=timeout)
        return out
    except subprocess.TimeoutExpired:
        try:
            p.kill()
        except OSError:
            pass
        threading.Thread(target=p.wait, daemon=True).start()
        return None


def ffprobe_json(path, args):
    """Запускает ffprobe и разбирает JSON. None, если ffprobe нет или он упал."""
    cmd = ["ffprobe", "-v", "error", "-print_format", "json"] + args + [path]
    out = run_timeout(cmd, 20)
    if out is None:
        # Отдельное сообщение: такой файл не перепроверяем каждый скан
        return {"w": None, "h": None, "dur": None, "taken": None,
                "err": "ffprobe: таймаут"}
    try:
        data = json.loads(out.decode("utf-8", "replace") or "{}")
    except ValueError:
        data = None
    if not data:
        return None
    return data


def probe_video(path):
    """Ширина/высота/длительность/дата съёмки видео — через ffprobe.

    Дата берётся из тега creation_time (телефоны его пишут). Если тега нет,
    остаётся mtime — как у фото без EXIF.
    """
    data = ffprobe_json(path, ["-select_streams", "v:0", "-show_entries",
                               "stream=width,height:format=duration:format_tags=creation_time"])
    # ffprobe_json либо словарь с данными, либо готовый ответ с ошибкой
    if data and data.get("err"):
        return data
    if not data:
        return {"w": None, "h": None, "dur": None, "taken": None,
                "err": "ffprobe: файл не читается"}
    w = h = dur = taken = None
    for st in data.get("streams") or []:
        if st.get("width") and st.get("height"):
            w, h = int(st["width"]), int(st["height"])
            break
    fmt = data.get("format") or {}
    try:
        dur = float(fmt.get("duration"))
    except (TypeError, ValueError):
        dur = None
    raw = (fmt.get("tags") or {}).get("creation_time")
    if raw:
        try:
            # «2020-04-15T18:02:11.000000Z» — ISO 8601 с Z
            taken = datetime.strptime(raw[:19], "%Y-%m-%dT%H:%M:%S") \
                .replace(tzinfo=timezone.utc).timestamp()
        except (ValueError, TypeError):
            taken = None
    # Мусорный тег лучше, чем ничего: встречаются ролики «снятые» в 2036-м
    # (пустой/сбитый creation_time у конвертеров). Такой файл улетал бы
    # в начало ленты навсегда, поэтому не верим датам из будущего и из
    # глубокого прошлого — для них останется mtime, как у фото без EXIF.
    if taken is not None and not (631152000 <= taken <= time.time() + 86400):
        taken = None
    return {"w": w, "h": h, "dur": dur, "taken": taken, "err": None}


# ------------------------------------------------------------------ место съёмки
# Справочник городов (geonames cities15000, имена по-русски) лежит в /data.
# Обратного геокодера в интернете не спрашиваем: один раз загрузили в память
# и ищем ближайший город по сетке 1°. Файла нет — фича тихо выключается.
CITIES_FILE = settings.cities_file
CITY_MAX_KM = 30.0        # дальше города не называем, только координаты
CITY_SPRAWL_KM = 60.0      # пригород миллионника: Омск в 41 км от центра — Омск
CITY_MID_KM = 45.0         # город от 50 тыс. — пригороды чуть шире обычного
CITY_BIG = 50000          # крупный город перебивает ближний посёлок
CITY_BIG_BONUS = 8.0      # …если он не дальше чем на столько км

_CITIES = None


def _dist_km(lat1, lon1, lat2, lon2):
    """Расстояние по большому кругу — для «какой город ближе» хватает."""
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(dlon / 2) ** 2)
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def cities():
    """(список (широта, долгота, имя, население), сетка 1° → индексы)."""
    global _CITIES
    if _CITIES is not None:
        return _CITIES
    arr, grid = [], {}
    try:
        with io.open(CITIES_FILE, encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                if len(f) < 5:
                    continue
                try:
                    la, lo = float(f[1]), float(f[2])
                    pop = int(f[4] or 0)
                except ValueError:
                    continue
                idx = len(arr)
                arr.append((la, lo, f[0], pop))
                grid.setdefault((int(math.floor(la)), int(math.floor(lo))),
                                []).append(idx)
        print("cities: %d из %s" % (len(arr), CITIES_FILE), flush=True)
    except OSError as exc:
        print("cities: нет справочника (%s)" % exc, flush=True)
    _CITIES = (arr, grid)
    return _CITIES


def city_radius(pop):
    """Докуда город ещё «этот город»: у миллионника пригороды далеко."""
    if pop >= 500000:
        return CITY_SPRAWL_KM
    if pop >= CITY_BIG:
        return CITY_MID_KM
    return CITY_MAX_KM


def nearest_city(lat, lon, max_km=CITY_MAX_KM):
    """Название ближайшего города или пустая строка, если вокруг пусто."""
    if lat is None or lon is None:
        return ""
    arr, grid = cities()
    if not arr:
        return ""
    key = (int(math.floor(lat)), int(math.floor(lon)))
    best = None
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for idx in grid.get((key[0] + dy, key[1] + dx), ()):
                la, lo, name, pop = arr[idx]
                d = _dist_km(lat, lon, la, lo)
                if d > max_km and d > city_radius(pop):
                    continue
                # Крупный город чуть в стороне важнее деревни под ногами:
                # снимок в пригороде Омска должен называться Омском.
                score = d - (CITY_BIG_BONUS if pop >= CITY_BIG else 0.0)
                if best is None or score < best[0]:
                    best = (score, name)
    return best[1] if best else ""


_CITY_POP = None


def city_population(name):
    """Население города по справочнику; 0 — если это не город (район, село).

    Нужен, чтобы поездку по Питеру и пригородам подписать «Санкт-Петербург»,
    а не «Адмиралтейский»: обратный геокодер иногда отдаёт район.
    """
    global _CITY_POP
    if _CITY_POP is None:
        _CITY_POP = {}
        arr, _grid = cities()
        for _la, _lo, nm, pop in arr:
            _CITY_POP.setdefault(fold2(nm), pop)
    return _CITY_POP.get(fold2(name or ""), 0)


def _exif_gps(ex):
    """GPS из EXIF. Возвращает (широта, долгота) или (None, None).

    Внимание: числа приходят в градусах-минутах-секундах и с буквой полушария
    отдельно (S/W — минус). Ноль-ноль тоже считаем «нет координат»: так пишут
    телефоны, у которых геометка включена, но спутники не поймались.
    """
    try:
        raw = ex.get_ifd(0x8825) if hasattr(ex, "get_ifd") else None
        if not raw:
            return None, None

        def dms(v):
            try:
                d, m, sec = v
                return float(d) + float(m) / 60.0 + float(sec) / 3600.0
            except (TypeError, ValueError):
                return None

        lat, lon = dms(raw.get(2)), dms(raw.get(4))
        if lat is None or lon is None:
            return None, None
        if str(raw.get(1, "N")).upper().startswith("S"):
            lat = -lat
        if str(raw.get(3, "E")).upper().startswith("W"):
            lon = -lon
        if abs(lat) < 0.01 and abs(lon) < 0.01:
            return None, None
        return round(lat, 6), round(lon, 6)
    except Exception:
        return None, None


def read_meta(path):
    if is_video(path):
        return probe_video(path)
    if not HAVE_PIL:
        return {}
    try:
        with Image.open(path) as im:
            w, h = im.size
            taken = None
            lat = lon = None
            try:
                ex = im.getexif()
                # Только DateTimeOriginal (36867). Тег 306 — «дата файла»,
                # её переписывают копировальщики и камеры без часов: в старых
                # папках там ровно 2005:01:01 00:00, и «Новый год · 2005»
                # собирался из летних снимков. Нет оригинала — дата из mtime,
                # а её события не берут (см. фильтр ABS(taken - mtime) > 1).
                raw = ex.get_ifd(0x8769).get(36867) if hasattr(ex, "get_ifd") else None
                raw = raw or ex.get(36867)
                if raw:
                    taken = datetime.strptime(str(raw).strip()[:19],
                                              "%Y:%m:%d %H:%M:%S").timestamp()
                lat, lon = _exif_gps(ex)
            except Exception:
                pass
            return {"w": w, "h": h, "taken": taken, "dur": None, "err": None,
                    "lat": lat, "lon": lon}
    except Exception as exc:
        return {"w": None, "h": None, "taken": None, "dur": None,
                "err": str(exc)[:200], "lat": None, "lon": None}


def upsert_photo(conn, path):
    """Завести/обновить строку `photos` для одного файла.

    Нужно загрузке с телефона: полный скан ради одного нового снимка гонять
    незачем. Логика ровно как в scan() — если меняешь там, меняй и здесь.
    """
    st = os.stat(path)
    root = next((r for r in ROOTS if path.startswith(r + "/")), "")
    rel = os.path.relpath(os.path.dirname(path), root) if root else ""
    meta = read_meta(path)
    kind = "video" if is_video(path) else "photo"
    place = nearest_city(meta.get("lat"), meta.get("lon"))
    conn.execute(
        """INSERT INTO photos (path, root, rel, name, ext, size, mtime,
                               taken, w, h, err, name_fold, kind, dur,
                               lat, lon, place, place_fold, geo_tried)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
           ON CONFLICT(path) DO UPDATE SET
               size=excluded.size, mtime=excluded.mtime,
               taken=CASE WHEN photos.taken_fixed = 1
                          THEN photos.taken ELSE excluded.taken END,
               w=excluded.w, h=excluded.h, err=excluded.err,
               name_fold=excluded.name_fold, kind=excluded.kind,
               dur=excluded.dur, lat=excluded.lat, lon=excluded.lon,
               place=excluded.place, place_fold=excluded.place_fold,
               geo_tried=1""",
        (path, root, rel, os.path.basename(path),
         os.path.splitext(path)[1].lower(), st.st_size, st.st_mtime,
         meta.get("taken"), meta.get("w"), meta.get("h"), meta.get("err"),
         fold(os.path.basename(path)), kind, meta.get("dur"),
         meta.get("lat"), meta.get("lon"), place,
         fold(place) if place else None),
    )
    conn.commit()
    row = conn.execute("SELECT id FROM photos WHERE path = ?", (path,)).fetchone()
    return int(row["id"]) if row else 0


# Модуль загрузки не знает про этот файл — отдаём ему нужные функции.
uploads.ROOTS = ROOTS
uploads.TAKEN = lambda p: (read_meta(p) or {}).get("taken")
uploads.UPSERT = upsert_photo


def scan():
    with SCAN_LOCK:
        if SCAN["running"]:
            return False
        SCAN.update(running=True, seen=0, added=0, updated=0, removed=0, errors=0,
                    started=time.time(), finished=None, current="", last_error="")
    try:
        conn = db()
        set_setting(conn, "scan_last", "%.0f" % time.time())
        # Ожидаемый объём — сколько строк уже знаем: новый файл сдвинет счётчик
        # вперёд, поэтому процент подрезаем в [1, 99], а не ждём ровно 100.
        try:
            SCAN["expect"] = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        except sqlite3.Error:
            SCAN["expect"] = 0
        existing = {}
        for row in conn.execute("SELECT path, size, mtime, err FROM photos"):
            existing[row["path"]] = (row["size"], row["mtime"], row["err"])
        seen = set()
        roots = [r for r in ROOTS if os.path.isdir(r)]
        for path in walk_images():
            SCAN["seen"] += 1
            SCAN["current"] = path
            seen.add(path)
            try:
                st = os.stat(path)
            except OSError:
                continue
            prev = existing.get(path)
            # файлы с прошлой ошибкой перечитываем всегда — вдруг уже читаются,
            # кроме таймаутов ffprobe: такой файл будет тормозить каждый скан
            if prev and prev[2] is None and prev[0] == st.st_size \
                    and abs(prev[1] - st.st_mtime) < 1.0:
                continue
            if prev and (prev[2] or "").startswith("ffprobe: таймаут") \
                    and prev[0] == st.st_size and abs(prev[1] - st.st_mtime) < 1.0:
                continue
            root = next((r for r in roots if path.startswith(r + "/")), "")
            rel = os.path.relpath(os.path.dirname(path), root) if root else ""
            # Коммитим до чтения метаданных: иначе открытая транзакция висит всё
            # время ffprobe, а админ в это время получает «database is locked».
            conn.commit()
            meta = read_meta(path)
            if meta.get("err"):
                SCAN["errors"] += 1
            kind = "video" if is_video(path) else "photo"
            place = nearest_city(meta.get("lat"), meta.get("lon"))
            try:
                conn.execute(
                    """INSERT INTO photos (path, root, rel, name, ext, size, mtime,
                                           taken, w, h, err, name_fold, kind, dur,
                                           lat, lon, place, place_fold, geo_tried)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
                       ON CONFLICT(path) DO UPDATE SET
                           size=excluded.size, mtime=excluded.mtime,
                           taken=CASE WHEN photos.taken_fixed = 1
                                      THEN photos.taken ELSE excluded.taken END,
                           w=excluded.w, h=excluded.h, err=excluded.err,
                           name_fold=excluded.name_fold, kind=excluded.kind,
                           dur=excluded.dur, lat=excluded.lat, lon=excluded.lon,
                           place=excluded.place, place_fold=excluded.place_fold,
                           geo_tried=1""",
                    (path, root, rel, os.path.basename(path),
                     os.path.splitext(path)[1].lower(), st.st_size, st.st_mtime,
                     meta.get("taken"), meta.get("w"), meta.get("h"), meta.get("err"),
                     fold(os.path.basename(path)), kind, meta.get("dur"),
                     meta.get("lat"), meta.get("lon"), place,
                     fold(place) if place else None),
                )
                if prev:
                    SCAN["updated"] += 1
                else:
                    SCAN["added"] += 1
            except sqlite3.Error as exc:
                SCAN["last_error"] = str(exc)[:200]
            if SCAN["seen"] % 200 == 0:
                conn.commit()
        conn.commit()
        stale = [p for p in existing if p not in seen]
        for i in range(0, len(stale), 500):
            chunk = stale[i:i + 500]
            SCAN["removed"] += forget_paths(conn, chunk)
        conn.commit()
        conn.close()
    except Exception as exc:  # pragma: no cover
        SCAN["last_error"] = str(exc)[:300]
    finally:
        with SCAN_LOCK:
            SCAN.update(running=False, finished=time.time(), current="")
            drop_caches()
    return True


# Досчёт места съёмки для строк, которые появились до этой фичи. Идёт фоном
# и не мешает никому: EXIF читается по одному файлу, потом пауза. Статус виден
# в админке рядом с расписанием скана.
GEO = {"running": False, "done": 0, "left": 0, "places": 0}


def geo_loop():
    if not os.path.isfile(CITIES_FILE):
        print("geo: справочника городов нет, место съёмки отключено", flush=True)
        return
    with db() as conn:
        GEO["left"] = conn.execute(
            "SELECT COUNT(*) FROM photos WHERE geo_tried = 0"
            " AND kind = 'photo'").fetchone()[0]
    if not GEO["left"]:
        return
    GEO["running"] = True
    print("geo: досчитываю координаты у %d файлов" % GEO["left"], flush=True)
    while True:
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path FROM photos WHERE geo_tried = 0"
                " AND kind = 'photo' LIMIT 40").fetchall()
        if not rows:
            break
        for row in rows:
            meta = read_meta(row["path"])
            lat, lon = meta.get("lat"), meta.get("lon")
            place = nearest_city(lat, lon)
            with db() as conn:
                conn.execute(
                    "UPDATE photos SET lat = ?, lon = ?, place = ?,"
                    " place_fold = ?, geo_tried = 1 WHERE id = ?",
                    (lat, lon, place or None, fold(place) if place else None,
                     row["id"]))
                conn.commit()
            GEO["done"] += 1
            GEO["left"] -= 1
            if place:
                GEO["places"] += 1
        time.sleep(1.0)
    GEO["running"] = False
    print("geo: готово, с местом %d файлов" % GEO["places"], flush=True)


def forget_paths(conn, paths):
    """Удалить строки фото по путям и всё, что на них ссылается. Сколько убрали."""
    ids = []
    for i in range(0, len(paths), 400):
        chunk = paths[i:i + 400]
        q = "SELECT id FROM photos WHERE path IN (%s)" % ",".join("?" * len(chunk))
        ids.extend(r["id"] for r in conn.execute(q, chunk))
    return forget_ids(conn, ids)


def forget_ids(conn, ids):
    """Строки photos по id + метки/альбомы/избранное/лица: иначе остаются сироты."""
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        marks = ",".join("?" * len(chunk))
        for table in ("doc_flags", "trash_flags", "doc_label", "album_photos",
                      "favorites", "face_member", "photo_notes"):
            try:
                conn.execute("DELETE FROM %s WHERE photo_id IN (%s)" % (table, marks),
                             chunk)
            except Exception:
                pass  # таблицы может не быть в старой базе
        conn.execute("DELETE FROM photos WHERE id IN (%s)" % marks, chunk)
    conn.commit()
    drop_caches()
    return len(ids)


# Полный скан раз в столько секунд (0 — только по кнопке). Уборка сирот дешевле,
# но не замечает новых файлов и не обновляет метаданные.
SCAN_EVERY = settings.scan_every

# Раз в сколько секунд подчищать строки, чьих файлов давно нет.
PRUNE_EVERY = settings.prune_every

# Расписание полного скана. Живёт в таблице settings, а не в окружении: Вова
# меняет его из админки и не должен ради этого перезапускать контейнер.
SCAN_MODES = ("off", "interval", "daily")
SCAN_EVERY_MIN = 1800        # чаще раза в полчаса NAS не выдержит
SCAN_EVERY_DEFAULT = SCAN_EVERY or 21600
SCAN_AT_DEFAULT = "04:00"
SCAN_TZ_DEFAULT = 360        # Омск, UTC+6
SCAN_TICK = 30               # как часто проверяем, не пора ли (секунды)


def scan_config(conn):
    """mode: off | interval (каждые every секунд) | daily (раз в сутки в at).

    at и tz нужны вместе: время в админке человек видит в своём поясе, а
    контейнер живёт в UTC (проверено: TZ не задан), поэтому смещение храним
    рядом с временем, иначе «04:00» означало бы 10:00 по Омску.
    """
    mode = str(get_setting(conn, "scan_mode", "") or "").strip()
    if mode not in SCAN_MODES:
        mode = "interval" if SCAN_EVERY > 0 else "off"
    try:
        every = int(get_setting(conn, "scan_every", SCAN_EVERY_DEFAULT) or 0)
    except (TypeError, ValueError):
        every = SCAN_EVERY_DEFAULT
    every = max(SCAN_EVERY_MIN, every) if every > 0 else 0
    at = str(get_setting(conn, "scan_at", SCAN_AT_DEFAULT) or "").strip()
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
        at = SCAN_AT_DEFAULT
    try:
        tz = int(get_setting(conn, "scan_tz", SCAN_TZ_DEFAULT) or 0)
    except (TypeError, ValueError):
        tz = SCAN_TZ_DEFAULT
    tz = max(-720, min(840, tz))
    try:
        last = float(get_setting(conn, "scan_last", 0) or 0)
    except (TypeError, ValueError):
        last = 0.0
    return {"mode": mode, "every": every, "at": at, "tz": tz, "last": last}


def scan_due(cfg, now=None):
    """Пора ли запускать полный скан (по расписанию из админки)."""
    now = time.time() if now is None else now
    if cfg["mode"] == "interval":
        return cfg["every"] > 0 and now - cfg["last"] >= cfg["every"]
    if cfg["mode"] == "daily":
        hh, mm = (int(x) for x in cfg["at"].split(":"))
        off = cfg["tz"] * 60
        # Полночь по часам админа в epoch-секундах: сутки считаем от смещения,
        # а не от локального времени процесса (в контейнере оно UTC).
        local_midnight = now + off - ((now + off) % 86400)
        target = local_midnight - off + hh * 3600 + mm * 60
        return now >= target and cfg["last"] < target
    return False


# ---------------------------------------------------- очистка корзины по времени
# Корзина — папка TRASH_DIR (по умолчанию /data/trash), куда админское удаление
# переносит файлы. Она растёт молча, поэтому чистка тоже по расписанию: интервал
# или раз в сутки в заданное время. Удаляются только файлы старше N дней.
TRASH_MODES = ("off", "interval", "daily")
TRASH_EVERY_MIN = 3600        # чаще раза в час смысла нет
TRASH_EVERY_DEFAULT = 604800  # раз в неделю
TRASH_AT_DEFAULT = "05:00"
TRASH_DAYS_DEFAULT = 30
TRASH_DAYS_MAX = 3650
TRASH_ST = {"running": False, "files": 0, "bytes": 0, "finished": 0,
            "last_error": ""}


def trash_config(conn):
    """Расписание очистки корзины: mode/every/at/tz/days/last."""
    mode = str(get_setting(conn, "trash_mode", "") or "").strip()
    if mode not in TRASH_MODES:
        mode = "off"          # удаление файлов само не включается
    try:
        every = int(get_setting(conn, "trash_every", TRASH_EVERY_DEFAULT) or 0)
    except (TypeError, ValueError):
        every = TRASH_EVERY_DEFAULT
    every = max(TRASH_EVERY_MIN, every) if every > 0 else 0
    at = str(get_setting(conn, "trash_at", TRASH_AT_DEFAULT) or "").strip()
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
        at = TRASH_AT_DEFAULT
    try:
        days = int(get_setting(conn, "trash_days", TRASH_DAYS_DEFAULT) or 0)
    except (TypeError, ValueError):
        days = TRASH_DAYS_DEFAULT
    days = max(1, min(TRASH_DAYS_MAX, days))
    try:
        tz = int(get_setting(conn, "trash_tz", SCAN_TZ_DEFAULT) or 0)
    except (TypeError, ValueError):
        tz = SCAN_TZ_DEFAULT
    tz = max(-720, min(840, tz))
    try:
        last = float(get_setting(conn, "trash_last", 0) or 0)
    except (TypeError, ValueError):
        last = 0.0
    return {"mode": mode, "every": every, "at": at, "tz": tz,
            "days": days, "last": last}


def purge_trash(days):
    """Удалить из корзины файлы старше `days` дней. Возвращает (файлов, байт).

    Предохранители: корзина должна существовать и НЕ лежать внутри фото-корней,
    иначе один неверный PHOTO_TRASH выкосит архив. Симлинки не трогаем.
    """
    root = os.path.realpath(TRASH_DIR)
    if not os.path.isdir(root):
        return 0, 0
    for r in ROOTS:
        rr = os.path.realpath(r)
        if root == rr or root.startswith(rr + os.sep) or rr.startswith(root + os.sep):
            print("purge_trash: %s пересекается с корнем %s — не трогаю"
                  % (root, rr), flush=True)
            return 0, 0
    cutoff = time.time() - max(1, int(days)) * 86400
    files = 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            try:
                if os.path.islink(full):
                    continue
                st = os.stat(full)
                if st.st_mtime > cutoff:
                    continue
                os.unlink(full)
                files += 1
                total += st.st_size
            except OSError as exc:
                print("purge_trash: %s: %s" % (full, exc), flush=True)
    # пустые папки дней — за файлами
    for dirpath, _dirnames, _filenames in os.walk(root, topdown=False):
        if os.path.realpath(dirpath) == root:
            continue
        try:
            os.rmdir(dirpath)
        except OSError:
            pass
    return files, total


def trash_loop():
    """Тик раз в 30 с: перечитывает настройки, поэтому контейнер не перезапускают."""
    time.sleep(180)
    while True:
        try:
            with db() as conn:
                cfg = trash_config(conn)
            if trash_due(cfg) and not TRASH_ST["running"]:
                TRASH_ST["running"] = True
                try:
                    files, total = purge_trash(cfg["days"])
                    TRASH_ST.update(files=files, bytes=total,
                                    finished=time.time(), last_error="")
                    with db() as conn:
                        set_setting(conn, "trash_last", "%.0f" % time.time())
                        set_setting(conn, "trash_last_files", files)
                        set_setting(conn, "trash_last_bytes", total)
                    print("trash: очистка корзины — %d файлов, %d байт"
                          % (files, total), flush=True)
                except Exception as exc:  # pragma: no cover
                    TRASH_ST["last_error"] = str(exc)[:200]
                    print("trash: %s" % exc, flush=True)
                finally:
                    TRASH_ST["running"] = False
        except Exception as exc:  # pragma: no cover
            print("trash_loop: %s" % exc, flush=True)
        time.sleep(SCAN_TICK)


def trash_due(cfg, now=None):
    """Пора ли чистить корзину — та же арифметика, что у расписания скана."""
    now = time.time() if now is None else now
    if cfg["mode"] == "interval":
        return cfg["every"] > 0 and now - cfg["last"] >= cfg["every"]
    if cfg["mode"] == "daily":
        hh, mm = (int(x) for x in cfg["at"].split(":"))
        off = cfg["tz"] * 60
        local_midnight = now + off - ((now + off) % 86400)
        target = local_midnight - off + hh * 3600 + mm * 60
        return now >= target and cfg["last"] < target
    return False


def scan_config_public(cfg):
    """То, что отдаём в админку: без служебного last."""
    out = {"mode": cfg["mode"], "every": cfg["every"], "at": cfg["at"],
           "tz": cfg["tz"], "last": cfg["last"],
           "every_min": SCAN_EVERY_MIN}
    # досчёт координат: сколько уже посмотрели и сколько осталось
    out["geo"] = {k: GEO.get(k) for k in ("running", "done", "left", "places")}
    # очистка корзины: расписание + что было в прошлый раз
    with db() as conn:
        tc = trash_config(conn)
        try:
            last_files = int(get_setting(conn, "trash_last_files", 0) or 0)
        except (TypeError, ValueError):
            last_files = 0
        try:
            last_bytes = int(get_setting(conn, "trash_last_bytes", 0) or 0)
        except (TypeError, ValueError):
            last_bytes = 0
    out["trash"] = {"mode": tc["mode"], "every": tc["every"], "at": tc["at"],
                    "tz": tc["tz"], "days": tc["days"], "last": tc["last"],
                    "last_files": last_files, "last_bytes": last_bytes,
                    "every_min": TRASH_EVERY_MIN, "days_max": TRASH_DAYS_MAX,
                    "state": {k: TRASH_ST.get(k) for k in
                              ("running", "files", "bytes", "finished",
                               "last_error")}}
    out["scan"] = {k: SCAN.get(k) for k in
                   ("running", "seen", "added", "updated", "removed", "errors",
                    "started", "finished", "last_error")}
    return out


def prune_missing():
    """Убрать из базы то, что удалили с телефона или через TerraSync.

    Полный скан это тоже делает, но он тяжёлый и запускается руками: без дешёвой
    уборки в ленте копятся чёрные плитки — превью отдавать нечего, файла нет.
    Смотрим только каталоги: их в разы меньше, чем файлов.
    """
    try:
        with db() as conn:
            # Коруны должны быть на месте: иначе «пропало всё» — это отвалившийся
            # диск, а не уборка, и удалять строки нельзя.
            if not all(os.path.isdir(r) for r in ROOTS):
                return 0
            counts = {}
            for row in conn.execute("SELECT path FROM photos"):
                d = os.path.dirname(row["path"])
                counts[d] = counts.get(d, 0) + 1
            if not counts:
                return 0
            gone = [d for d in counts if not os.path.isdir(d)]
            if not gone:
                return 0
            victims = sum(counts[d] for d in gone)
            # Страховка: массовая «пропажа» — почти всегда сбой монтирования.
            if victims > max(50, sum(counts.values()) // 20):
                print("prune: пропало %d из %d — похоже на сбой, не трогаю"
                      % (victims, sum(counts.values())), flush=True)
                return 0
            ids = []
            for d in gone:
                for row in conn.execute("SELECT id FROM photos WHERE path LIKE ?",
                                        (d + "/%",)):
                    ids.append(row["id"])
            n = forget_ids(conn, ids)
            print("prune: убрано %d строк без файла" % n, flush=True)
            return n
    except Exception as exc:  # pragma: no cover
        print("prune: ошибка: %s" % exc, flush=True)
        return 0


def prune_loop():
    while True:
        time.sleep(PRUNE_EVERY)
        prune_missing()


def scan_async():
    with SCAN_LOCK:
        if SCAN["running"]:
            return False
    threading.Thread(target=scan, daemon=True).start()
    return True


def scan_loop():
    if SCAN_ON_START:
        scan()
    if RESCAN_SECONDS > 0:
        while True:
            time.sleep(RESCAN_SECONDS)
            scan()
    else:
        # Расписание из админки. Первый проход не сразу: NAS после включения
        # разгоняется, и морда должна открыться раньше, чем мы начнём читать
        # 29 тысяч файлов.
        time.sleep(180)
        while True:
            try:
                with db() as conn:
                    cfg = scan_config(conn)
                if scan_due(cfg) and not SCAN["running"]:
                    scan()
            except Exception as exc:  # pragma: no cover
                print("scan_loop: %s" % exc, flush=True)
            time.sleep(SCAN_TICK)


# -------------------------------------------------------------- thumbnails ---
# Нечитаемые файлы: вместо 500 отдаём серую заглушку с кодом 200,
# иначе браузер пишет в консоль ошибку на каждую битую фотографию.
_PLACEHOLDER = [None]


def placeholder(size):
    if _PLACEHOLDER[0] is None:
        try:
            im = Image.new("RGB", (size, size), (235, 235, 238))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=70)
            _PLACEHOLDER[0] = buf.getvalue()
        except Exception:
            return None
    return _PLACEHOLDER[0]


def render_crop(path, box, size):
    """Кроп лица из файла, приведённый к квадрату size×size.

    box — доли 0..1 от ширины/высоты кадра. Берём превью, потому что лицо на
    маленьком тамбе не разобрать, а оригинал декодировать дорого.
    """
    if not HAVE_PIL:
        return None
    full = render(path, PREVIEW_SIZE)
    if full is None:
        return None
    try:
        with Image.open(io.BytesIO(full)) as im:
            W, H = im.size
            x1, y1, x2, y2 = box
            # Чуть расширяем рамку: InsightFace даёт тесный bbox без волос.
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            w, h = (x2 - x1) * 1.7, (y2 - y1) * 1.7
            left = max(0, int((cx - w / 2) * W))
            top = max(0, int((cy - h / 2) * H))
            right = min(W, int((cx + w / 2) * W))
            bottom = min(H, int((cy + h / 2) * H))
            if right - left < 8 or bottom - top < 8:
                return None
            crop = im.crop((left, top, right, bottom)).convert("RGB")
        crop.thumbnail((size, size), Image.LANCZOS)
        square = Image.new("RGB", (size, size), (24, 26, 32))
        square.paste(crop, ((size - crop.width) // 2, (size - crop.height) // 2))
        buf = io.BytesIO()
        square.save(buf, "JPEG", quality=86, optimize=True)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def poster_cache(path, size, st=None):
    """Путь в дисковом кэше для обложки видео (или None, если файла нет).

    Ключ — путь+mtime+размер: перекодированное видео само получит новую обложку.
    """
    if st is None:
        try:
            st = os.stat(path)
        except OSError:
            return None
    key = hashlib.sha1(("%s|%d|%d|%d" % (path, size, st.st_mtime_ns,
                                        st.st_size)).encode()).hexdigest()
    return os.path.join(CACHE_DIR, str(size), key[:2], key + ".jpg")


def render_poster(path, size, st=None):
    """Кадр-обложка видео через ffmpeg, с тем же дисковым кэшем, что у фото.

    Снимаем кадр на 2-й секунде: на нулевой часто чёрный кадр или логотип.

    Главный трюк — `-skip_frame nokey`: декодируем только ключевые кадры.
    На NAS (Celeron J3355 без AVX2) это разница 8,8 с против 0,82 с на файл
    1080p — без него первая прогрузка сетки с видео длилась бы часами.

    Кэш ключуется путём+mtime+размером, так что перекодированное видео
    само получит новую обложку.
    """
    cached = poster_cache(path, size, st)
    if not cached:
        return None
    if os.path.isfile(cached):
        try:
            with open(cached, "rb") as fh:
                return fh.read()
        except OSError:
            pass
    vf = "scale=%d:%d:force_original_aspect_ratio=decrease" % (size, size)
    tail = ["-frames:v", "1", "-vf", vf, "-threads", "2",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "-"]
    # По убыванию скорости: точный кадр на 2-й секунде, первая же точка
    # (для роликов короче двух секунд), потом обычный точный seek для файлов,
    # которые не понимают -skip_frame.
    attempts = [
        ["-skip_frame", "nokey", "-i", path, "-ss", "2"] + tail,
        ["-skip_frame", "nokey", "-i", path] + tail,
        ["-ss", "2", "-i", path] + tail,
        ["-i", path] + tail,
    ]
    with POSTER_SEM:
        if os.path.isfile(cached):
            try:
                with open(cached, "rb") as fh:
                    return fh.read()
            except OSError:
                pass
        data = None
        for args in attempts:
            cmd = ["ffmpeg", "-v", "error", "-nostdin"] + args
            out = run_timeout(cmd, 60)
            if out and len(out) > 200:
                data = out
                break
        if data is None:
            return None
        try:
            os.makedirs(os.path.dirname(cached), exist_ok=True)
            tmp = cached + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, cached)
        except OSError:
            pass
        return data


POSTER_WARM = settings.poster_warm
WARM = {"running": False, "done": 0, "total": 0}

# ------------------------------------------------------------ прокси-копии ---
# Часть архива снята кодеками, которых в Android нет вообще: старые Canon'ы
# пишут MJPEG (последовательность JPEG-кадров), DivX/Xvid — это MPEG-4 ASP,
# есть MJPEG-мыльницы и WMV. Такой файл не откроет ни один плеер на телефоне,
# сколько ни меняй контейнер. Лечится только перекодированием, поэтому один
# раз делаем H.264-копию в 720p и кладём в кэш. Приложение об этом не знает:
# на запрос файла сервер сам отдаёт копию, и ролик просто играет.
PROXY_DIR = settings.proxy_dir
PROXY_WARM = settings.proxy_warm
PROXY = {"running": False, "done": 0, "fail": 0, "skip": 0, "total": 0}

# Кодеки без аппаратного декодера в Android (и без софтового в ExoPlayer).
PROXY_CODECS = {
    "mjpeg", "mpeg1video", "mpeg2video", "mpeg4", "msmpeg4", "msmpeg4v2",
    "msmpeg4v3", "wmv1", "wmv2", "wmv3", "vc1", "flv1", "h263", "h263p",
    "rv30", "rv40", "theora", "dnxhd", "prores", "cinepak", "indeo3",
}


def proxy_file(path):
    """Путь кэша перекодированной копии для файла."""
    key = hashlib.sha1(path.encode("utf-8", "replace")).hexdigest()
    return os.path.join(PROXY_DIR, key[:2], key + ".mp4")


def proxy_ready(path):
    """Есть ли готовая копия (по ней же решается, что отдавать клиенту)."""
    return os.path.isfile(proxy_file(path))


def needs_proxy(codec, pix):
    """Нужна ли перекодировка: кодек или формат пикселей вне аппаратных."""
    codec = (codec or "").lower()
    pix = (pix or "").lower()
    if codec in PROXY_CODECS:
        return True
    # 10/12-битный H.264 (Hi10P) и 4:2:2/4:4:4 — тоже мимо телефонов
    if codec in ("h264", "hevc") and (
            "10le" in pix or "12le" in pix or "422" in pix or "444" in pix):
        return True
    return False


def make_proxy(path):
    """Перекодировать файл в H.264 720p. True — копия готова."""
    dst = proxy_file(path)
    # расширение важно: по нему ffmpeg выбирает мультиплексор (".part" он не понял)
    tmp = dst + ".part.mp4"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        cmd = ["nice", "-n", "19", "ffmpeg", "-nostdin", "-loglevel", "error",
               "-y", "-i", path,
               "-map", "0:v:0", "-map", "0:a:0?",
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
               # выше 720p не поднимаем: смысл копии — совместимость, а не 4K
               "-vf", "scale=w=min(1280\\,iw):h=-2",
               "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "128k", "-ac", "2",
               "-movflags", "+faststart", tmp]
        run_timeout(cmd, 7200)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 1024:
            _rm(tmp)
            return False
        os.replace(tmp, dst)
        return True
    except Exception as exc:  # noqa: BLE001
        print("прокси: ошибка на %s (%s)" % (path, exc), flush=True)
        _rm(tmp)
        return False


def _rm(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# ------------------------------------------- перекодировка по запросу клиента ---
# Бывает, что кодек телефону по силам, а конкретный файл — нет: 4K на 50 Мбит/с
# не тянет ни декодер, ни Wi-Fi, и ExoPlayer падает. Раньше надпись «сервер
# готовит копию» была враньём: копию никто не готовил, и «Повторить» не могло
# ничего изменить. Теперь клиент сам просит перекодировать файл, а мы честно
# говорим, что сервер его перекодирует.
FIX = {}
FIX_LOCK = threading.Lock()
# Один ffmpeg на всю машину: на J3355 два одновременных 4K-декода роняют
# и галерею, и сам ffmpeg. Остальные запросы ждут в очереди и честно
# показывают «перекодирую» — их время придёт.
FIX_SEM = threading.Semaphore(1)


def video_fix_state(path):
    """done — копия есть, running — делается, fail — не вышло, none — не начинали."""
    if proxy_ready(path):
        return "done"
    with FIX_LOCK:
        return FIX.get(path, "none")


def video_fix_start(path):
    """Поставить файл в перекодировку. Повторный вызов не плодит потоки."""
    if proxy_ready(path):
        return "done"
    with FIX_LOCK:
        if FIX.get(path) == "running":
            return "running"
        FIX[path] = "running"

    def work():
        with FIX_SEM:
            ok = make_proxy(path)
        with FIX_LOCK:
            FIX[path] = "done" if ok else "fail"
        try:
            with db() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO proxy(path, state, ts, codec)"
                    " VALUES (?,?,?,?)",
                    (path, "done" if ok else "fail", time.time(), "on-demand"))
                conn.commit()
        except Exception:  # noqa: BLE001
            pass
        print("прокси: по запросу %s — %s"
              % (os.path.basename(path), "готов" if ok else "ошибка"), flush=True)

    threading.Thread(target=work, daemon=True).start()
    return "running"


def warm_proxies():
    """Один проход: найти несовместимые ролики и сделать им копии.

    Работает по одному файлу, с nice 19, и только когда скан и кадры уже
    закончили: ffmpeg на J3355 один, и три задачи одновременно его душат.
    Результат пишется в таблицу proxy, поэтому перезапуск продолжает с места.
    """
    PROXY["running"] = True
    try:
        time.sleep(5)
        while SCAN["running"] or FRAMES["running"]:
            time.sleep(10)
        with db() as conn:
            rows = conn.execute(
                "SELECT p.path AS path FROM photos p"
                " LEFT JOIN proxy x ON x.path = p.path"
                " WHERE p.kind = 'video' AND x.path IS NULL").fetchall()
        todo = [r["path"] for r in rows]
        PROXY["total"] = len(todo)
        if todo:
            print("прокси: проверить %d роликов" % len(todo), flush=True)
        for _i, path in enumerate(todo, 1):
            state, codec = "skip", ""
            if not os.path.isfile(path):
                state = "gone"
            else:
                data = ffprobe_json(path, ["-select_streams", "v:0",
                                           "-show_entries",
                                           "stream=codec_name,pix_fmt"])
                stream = None
                if data and not data.get("err"):
                    streams = data.get("streams") or []
                    stream = streams[0] if streams else None
                if stream:
                    codec = stream.get("codec_name") or ""
                    if needs_proxy(codec, stream.get("pix_fmt")):
                        state = "done" if make_proxy(path) else "fail"
            with db() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO proxy(path, state, ts, codec)"
                    " VALUES (?,?,?,?)", (path, state, time.time(), codec))
                conn.commit()
            if state == "done":
                PROXY["done"] += 1
            elif state == "fail":
                PROXY["fail"] += 1
            else:
                PROXY["skip"] += 1
            if state == "done":
                print("прокси: готов %s" % os.path.basename(path), flush=True)
    except Exception as exc:  # pragma: no cover
        print("прокси: остановлено (%s)" % exc, flush=True)
    finally:
        PROXY["running"] = False
        print("прокси: готово %d, ошибок %d, не требует %d"
              % (PROXY["done"], PROXY["fail"], PROXY["skip"]), flush=True)


def warm_posters():
    """Фоновая подготовка обложек видео (по одной, чтобы не грузить NAS).

    Без этого первая прогрузка сетки с 4000 роликов тянула бы ffmpeg на
    каждую плитку в момент просмотра: 0,8–3 с на кадр даже с -skip_frame nokey.
    Заранее греем только размер сетки (400 px); крупные обложки для лайтбокса
    делаются по требованию — их запрашивают единицы плиток.
    """
    WARM["running"] = True
    try:
        # Скан сам ест CPU и диск — подождём, пока он закончит.
        time.sleep(5)
        while SCAN["running"]:
            time.sleep(5)
        # Кадры для смыслового поиска важнее: один ffmpeg на этой машине
        # упирается в CPU, и две грелки одновременно только мешают друг другу.
        while FRAMES["running"]:
            time.sleep(15)
        with db() as conn:
            rows = conn.execute("SELECT path FROM photos WHERE kind = 'video'")
            paths = [r["path"] for r in rows]
        todo = []
        sizes = [THUMB_SIZE, TV_THUMB_SIZE]
        for p in paths:
            need = []
            for s in sizes:
                c = poster_cache(p, s)
                if c and not os.path.isfile(c):
                    need.append(s)
            if need:
                todo.append((p, need))
        WARM.update(total=len(todo), done=0)
        if todo:
            print("обложки: нужно подготовить %d" % len(todo), flush=True)
        for i, item in enumerate(todo, 1):
            p, need = item
            if not os.path.isfile(p):
                continue
            for s in need:
                render_poster(p, s)
            WARM["done"] = i
            if i % 100 == 0:
                print("обложки: %d/%d" % (i, len(todo)), flush=True)
    except Exception as exc:  # pragma: no cover
        print("обложки: остановлено (%s)" % exc, flush=True)
    finally:
        WARM["running"] = False
        print("обложки: готово %d" % WARM["done"], flush=True)


# ------------------------------------------------------- кадры для смысла ---
# Семантический поиск по видео: SigLIP не умеет видео, поэтому индексируем
# несколько кадров-«ключей» из каждого ролика. Кадры делает ffmpeg здесь, на
# NAS (на PC его нет, а тянуть 258 ГБ видео на PC — безумие), а забирает их
# индексатор на PC прямо из этого кэша по SSH.
FRAME_WARM = settings.frame_warm
FRAME_N = settings.frame_count
FRAME_SIZE = settings.frame_size
FRAME_DIR = os.path.join(CACHE_DIR, "frames")
FRAME_SEM = threading.BoundedSemaphore(1)
# Кадры — фоновая задача: на NAS всего два ядра, и без nice ffmpeg съедает
# их целиком. Тогда HTTP-запросы галереи (в том числе health-чек сервиса
# смыслового поиска с таймаутом 2 с) начинают отваливаться по времени.
NICE = ["nice", "-n", "19"] if shutil.which("nice") else []
FRAMES = {"running": False, "done": 0, "total": 0, "failed": 0, "ts": 0.0}


def frame_file(pid, idx):
    """Кадр номер idx ролика pid. Имя по id, а не по хэшу: индексатору на PC
    нужно найти кадры по photo_id, которое он знает из gallery.db."""
    return os.path.join(FRAME_DIR, str(int(pid)), "%d.jpg" % idx)


def frame_marker(pid):
    """Пустой файл-метка: кадры снять не удалось, повторять не надо."""
    return os.path.join(FRAME_DIR, str(int(pid)), ".none")


def frame_times(dur):
    """Метки времени для кадров: 15%, 50%, 85% длительности.

    Края пропускаем намеренно — в начале часто чёрный кадр или логотип,
    в конце — затемнение.
    """
    try:
        dur = float(dur or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if dur <= 0:
        return [2.0]
    if dur <= 4:
        return [max(0.0, dur / 2.0)]
    out = []
    for i in range(FRAME_N):
        frac = 0.5 if FRAME_N == 1 else 0.15 + 0.7 * (i / (FRAME_N - 1))
        out.append(round(min(max(dur * frac, 0.3), dur - 0.3), 2))
    return out


def grab_frame(path, t):
    """Один кадр на секунде t. Тот же приём, что у обложек: -skip_frame nokey,
    иначе на J3355 один кадр 4K считается десятками секунд."""
    vf = "scale=%d:%d:force_original_aspect_ratio=decrease" % (FRAME_SIZE, FRAME_SIZE)
    tail = ["-frames:v", "1", "-vf", vf, "-threads", "1",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "5", "-"]
    # Замер на 4K-ролике (3840x2160, 3 мин): -ss ДО -i + -skip_frame nokey —
    # 3,2 с; -ss после -i (как у обложек) — 22,5 с. Разница в том, что входной
    # seek прыгает по индексу контейнера сразу к нужному ключевому кадру, а не
    # декодирует все ключевые кадры от начала файла.
    attempts = [
        ["-skip_frame", "nokey", "-ss", str(t), "-i", path] + tail,
        ["-ss", str(t), "-i", path] + tail,
        ["-skip_frame", "nokey", "-i", path] + tail,
    ]
    for args in attempts:
        out = run_timeout(NICE + ["ffmpeg", "-v", "error", "-nostdin"] + args, 45)
        if out and len(out) > 200:
            return out
    return None


def make_frames(pid, path, dur):
    """Снять все кадры одного ролика. Возвращает, сколько получилось."""
    got = 0
    for idx, t in enumerate(frame_times(dur)):
        dst = frame_file(pid, idx)
        if os.path.isfile(dst):
            got += 1
            continue
        with FRAME_SEM:
            data = grab_frame(path, t)
        if not data:
            continue
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, dst)
            got += 1
        except OSError:
            return got
    if got == 0:
        # Битый ролик: ставим метку, чтобы не долбить его при каждом запуске.
        try:
            os.makedirs(os.path.dirname(frame_marker(pid)), exist_ok=True)
            with open(frame_marker(pid), "w"):
                pass
        except OSError:
            pass
    return got


def warm_frames():
    """Фон: кадры для всех роликов (по одному ffmpeg за раз).

    Обложки специально не ждём: кадры нужны смысловому поиску, а обложка
    и так отрисуется по требованию при первом показе плитки.
    """
    FRAMES["running"] = True
    try:
        time.sleep(10)
        while SCAN["running"]:
            time.sleep(5)
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, dur FROM photos WHERE kind = 'video'").fetchall()
        todo = [(r["id"], r["path"], r["dur"]) for r in rows
                if not os.path.isfile(frame_file(r["id"], 0))
                and not os.path.isfile(frame_marker(r["id"]))]
        FRAMES.update(total=len(todo), done=0)
        if todo:
            print("кадры: нужно снять у %d роликов" % len(todo), flush=True)
        for i, (pid, path, dur) in enumerate(todo, 1):
            if os.path.isfile(path):
                if make_frames(pid, path, dur) == 0:
                    FRAMES["failed"] += 1
            FRAMES["done"] = i
            if i % 50 == 0:
                print("кадры: %d/%d, без кадров %d" % (i, len(todo),
                                                       FRAMES["failed"]), flush=True)
    except Exception as exc:  # pragma: no cover
        print("кадры: остановлено (%s)" % exc, flush=True)
    finally:
        FRAMES["running"] = False
        FRAMES["ts"] = time.time()
        print("кадры: готово %d из %d" % (FRAMES["done"], FRAMES["total"]),
              flush=True)


def render(path, size):
    try:
        st = os.stat(path)
    except OSError:
        return None
    if is_video(path):
        return render_poster(path, size, st)
    key = hashlib.sha1(("%s|%d|%d|%d" % (path, size, st.st_mtime_ns,
                                        st.st_size)).encode()).hexdigest()
    cached = os.path.join(CACHE_DIR, str(size), key[:2], key + ".jpg")
    if os.path.isfile(cached):
        try:
            with open(cached, "rb") as fh:
                return fh.read()
        except OSError:
            pass
    if not HAVE_PIL:
        return None
    # Не больше 3 рендеров одновременно — иначе OOM на слабой машине.
    with RENDER_SEM:
        # Пока ждали очередь, файл мог отрендерить соседний поток.
        if os.path.isfile(cached):
            try:
                with open(cached, "rb") as fh:
                    return fh.read()
            except OSError:
                pass
        try:
            os.makedirs(os.path.dirname(cached), exist_ok=True)
            with Image.open(path) as im:
                # JPEG-декодер умеет отдавать сразу уменьшенную картинку.
                # Просим ровно size, а не size*2: DCT-декодер отдаёт 1/2, 1/4
                # или 1/8 кадра, значит мы получаем кадр в 1–2 раза больше
                # целевого и всё равно дожимаем LANCZOS. Замер на 24 тысячах
                # фото: 1 506 → 489 мс на кадр при PSNR 51–65 дБ (разницы
                # не видно). Память тоже меньше — важно при 1,8 ГБ на NAS.
                try:
                    im.draft("RGB", (size, size))
                except Exception:
                    pass
                im = ImageOps.exif_transpose(im)
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                im.thumbnail((size, size), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82, optimize=True)
            data = buf.getvalue()
        except Exception:
            return None
        try:
            tmp = cached + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, cached)
        except OSError:
            pass
        return data


# ------------------------------------------------------------------ helpers ---
def safe_path(path):
    try:
        real = os.path.realpath(path)
    except OSError:
        return None
    for root in ROOTS:
        rroot = os.path.realpath(root)
        if real == rroot or real.startswith(rroot + os.sep):
            return real
    return None


def like_prefix(value):
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def fold(value):
    """Регистронезависимая форма для сравнения имён.

    Встроенный LIKE в SQLite понимает регистр только для латиницы: «вова»
    не найдёт «ВОВА.JPG». Поэтому нормализуем обе стороны сами. Оставляем
    только буквы и цифры — так «ова» находится и в «Вова.jpg», и в
    «IMG_2020_ВОВА.JPG», где мешают подчёркивания.
    """
    return "".join(ch for ch in str(value or "").lower() if ch.isalnum())


def fold2(value):
    """Как fold(), но «ё» считается «е».

    Люди пишут и «тёща», и «теща», и «Серёжа», и «Сережа». Для имён и ролей
    это одно и то же слово, поэтому ключи сравнения приводим к «е».
    Для имён файлов fold() не трогаем: name_fold в базе уже посчитан старым
    правилом, и менять его на ходу — значит потерять половину совпадений.
    """
    return fold(value).replace("ё", "е")


def notes_match_sql(text):
    """Условие «в заметке есть все слова запроса» + параметры.

    Нужно отдельно от LIKE по name_fold: заметки — свободный текст, там есть
    пробелы, падежи и «ё». Поэтому слова режем сами, слова короче трёх букв
    игнорируем (предлоги «на», «в» только шумят), а для длинных слов пробуем
    основу без последней буквы: «даче» находит «дача», «елке» — «ёлка»
    (fold2 уже свёл ё к е). Возвращает (sql, params) или (None, []).
    """
    words = [fold2(w) for w in re.split(r"[^0-9A-Za-z\u0410-\u044f\u0401\u0451]+",
                                        str(text or "")) if w]
    words = [w for w in words if len(w) >= 3]
    if not words:
        return None, []
    parts, params = [], []
    for w in words:
        opts = ["%" + like_prefix(w) + "%"]
        if len(w) >= 5:
            opts.append("%" + like_prefix(w[:-1]) + "%")
        parts.append("(" + " OR ".join(
            ["text_fold LIKE ? ESCAPE '\\'"] * len(opts)) + ")")
        params.extend(opts)
    sql = ("id IN (SELECT photo_id FROM photo_notes WHERE "
           + " AND ".join(parts) + ")")
    return sql, params


def parse_birth(raw):
    """Дата рождения → ISO. Год можно не указывать: «14.05» → «--05-14».

    Принимаем «14.05.1962», «14.05», «14/05/1962», «1962-05-14».
    Возвращает None, если разобрать не удалось.
    """
    txt = " ".join(str(raw or "").split())
    if not txt:
        return ""
    txt = txt.replace("/", ".").replace(",", ".")
    parts = [p for p in txt.split(".") if p]
    day = month = year = None
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        if len(parts[0]) == 4:          # 1962.05.14
            year, month, day = parts
        else:                            # 14.05.1962
            day, month, year = parts
    elif len(parts) == 2 and all(p.isdigit() for p in parts):
        day, month = parts
    elif "-" in txt:                     # 1962-05-14 или 05-14
        seg = txt.split("-")
        if len(seg) == 3 and all(p.isdigit() for p in seg):
            year, month, day = seg
        elif len(seg) == 2 and all(p.isdigit() for p in seg):
            month, day = seg
        else:
            return None
    else:
        return None
    if day is None or month is None:
        return None
    try:
        d, m = int(day), int(month)
    except ValueError:
        return None
    if not (1 <= d <= 31 and 1 <= m <= 12):
        return None
    if year is not None:
        y = int(year)
        if not (1850 <= y <= 2100):
            return None
        return "%04d-%02d-%02d" % (y, m, d)
    return "--%02d-%02d" % (m, d)


# --------------------------------------------------------------- формы имён
# «Домашние» варианты одного человека. Нужны, чтобы «Вовик» и «Вован» находили
# Вову, даже если админ не вписал эти варианты руками.
# Включаем только однозначные случаи: «Владик» — отдельный кластер в базе,
# поэтому в семью Владимира он не попадает, иначе поиск стал бы угадывать.
NAME_GROUPS = (
    {"вова", "вован", "вовик", "вовка", "вовчик", "вовочка", "володя", "володька", "владимир"},
    {"ксюша", "ксюха", "ксюшка", "ксюня", "ксения"},
    {"полина", "поля", "полинка", "полечка"},
    {"ярик", "ярослав"},
    {"наташа", "наталья", "натали", "наташка", "ната"},
    {"аня", "анюта", "аняша", "анна", "нюша"},
    {"дима", "дмитрий", "димка", "димон"},
    {"саша", "сашка", "сашок", "александр", "шура"},
    {"сергей", "серёга", "серега", "серёжа", "сережа"},
    {"юра", "юрий", "юрка", "юрчик"},
    {"галя", "галина", "галька", "галочка"},
    {"владислав", "влад", "владик"},
    {"вера", "верка", "верочка"},
    {"лёха", "леха", "алексей", "лёшка", "лешка"},
    {"настя", "анастасия", "настюша"},
    {"маша", "мария", "машка", "маруся"},
    {"катя", "екатерина", "катюша"},
    {"таня", "татьяна", "танечка"},
    {"оля", "ольга", "олечка"},
    {"ира", "ирина", "ирочка"},
    {"люда", "людмила"},
    {"света", "светлана", "светик"},
    {"миша", "михаил", "мишка"},
    {"паша", "павел", "пашка"},
    {"коля", "николай", "коленька"},
    {"витя", "виктор", "витёк"},
    {"женя", "евгений", "евгения"},
    {"рома", "роман", "ромка"},
    {"стас", "станислав"},
    {"илья", "илюша"},
    {"максим", "макс"},
    {"артём", "артем", "тёма", "тема"},
    {"кирилл", "кирюша"},
    {"егор", "егорка"},
    {"марина", "маринка"},
    {"оксана", "ксана"},
    {"лена", "елена", "лёнка", "ленка"},
    {"соня", "софья", "софия", "софа"},
    {"боря", "борис"},
)

# служебные слова: из описания их выбрасываем, иначе «фото Вовы»
# превратилось бы в поиск смысла слова «фото»
QUERY_NOISE = frozenset((
    "фото", "фотка", "фотки", "фотку", "фотографию", "фотографии", "фотография",
    "снимок", "снимки", "кадр", "кадры", "видео", "ролик", "файл", "файлы",
    "в", "во", "на", "с", "со", "у", "и", "а", "но", "о", "об", "от", "до",
    "по", "за", "из", "к", "ко", "при", "для", "про", "над", "под", "без",
    "через", "около", "после", "перед", "между", "это", "же", "ли", "бы",
    "покажи", "найди", "где", "все", "всё",
))


def _case_forms(word):
    """Падежные формы единственного числа.

    Окончание ЗАМЕНЯЕТ последнюю букву, а не дописывается: «вова» → «вовы»,
    а не «воваы». Для многосложных имён («Сергей Борисович» после fold
    превращается в одно слово) склоняется последняя часть.
    """
    if len(word) < 3:
        return set()
    out = set()
    if word.endswith("ия"):
        stem = word[:-1]
        out |= {stem + "и", stem + "ю", stem + "ей"}
    elif word.endswith("ья"):
        stem = word[:-2]
        out |= {stem + "ьи", stem + "ье", stem + "ью", stem + "ьей"}
    elif word[-1:] in "иоуыеэю":
        # «Натали», «Сочи» — не склоняются, гадать нечего
        return set()
    elif word.endswith("а"):
        stem = word[:-1]
        # после шипящих и задненёбных в родительном «и», а не «ы»
        gen = "и" if stem[-1:] in "кгхжчшщ" else "ы"
        # творительный: «тёщей», а не «тёщой»
        instr = "ей" if stem[-1:] in "жчшщц" else "ой"
        out |= {stem + gen, stem + "е", stem + "у", stem + instr}
    elif word.endswith("я"):
        stem = word[:-1]
        out |= {stem + "и", stem + "е", stem + "ю", stem + "ей"}
    elif word.endswith("й"):
        stem = word[:-1]
        out |= {stem + "я", stem + "ю", stem + "ем", stem + "е"}
    elif word.endswith("ь"):
        stem = word[:-1]
        # род у «-ь» не угадать: даём оба набора, лишние формы безвредны
        out |= {stem + "я", stem + "ю", stem + "ем", stem + "е"}
        out |= {stem + "и", stem + "ью"}
    else:
        out |= {word + "а", word + "у", word + "ом", word + "е"}
    return out


def _possessives(word):
    """Притяжательные: Вова → Вовин, мама → мамин («Вовин день рождения»).

    Строим только от слов на гласную: «Сергей» → «Сергеев» по общим правилам
    не получается, а угадывать там нечего — такие варианты админ впишет сам.
    """
    if word[-1:] not in "аяоеуюыи" or len(word) < 4:
        return set()
    stem = word[:-1]
    return {stem + "ин", stem + "ина", stem + "ину", stem + "иным", stem + "ином",
            stem + "ины", stem + "иной", stem + "иных", stem + "иными"}


# Родня: нерегулярные формы, которые общими правилами не получаются
# («дочь» → «дочери», а не «дочи»; «дочка» — вообще другая основа).
# Группа = одно и то же лицо в любом написании. Записано обычным регистром,
# сравнение идёт по fold2 (ё→е), поэтому «тёща» и «теща» — одна запись.
KIN_GROUPS = (
    ("дочь", "дочка дочки дочке дочку дочкой дочкою дочек дочкам дочками"
             " доченька дочурка доча дочери дочерью дочерям дочерьми"),
    ("сын", "сына сыну сыном сыне сынок сыночек сынишка сыновья сыновей"
            " сыновьям сыновьями"),
    ("мать", "мама мамы маме маму мамой мамочка мамуля мамулечка мам матери"
             " матерью матерей матерям матерями"),
    ("отец", "папа папы папе папу папой папочка пап отца отцу отцом отце"),
    ("жена", "жены жене жену женой жёны жён женам женами супруга супруги"
             " супруге супругу супругой"),
    ("муж", "мужа мужу мужем муже мужья мужей мужьям мужьями супруг супруга"),
    ("брат", "брата брату братом брате братья братьев братьям братьями"
             " братик братишка"),
    ("сестра", "сестры сестре сестру сестрой сестёр сестрам сестрами"
               " сестрёнка сестренка сестричка"),
    ("дед", "деда деду дедом деде деды дедов дедам дедами дедушка дедушки"
            " дедушке дедушку дедушкой дедуля"),
    ("баба", "бабы бабе бабу бабой бабушка бабушки бабушке бабушку бабушкой"
             " бабуля бабуся"),
    ("тёща", "тёщи тёще тёщу тёщей теща тещи теще тещу тещей"),
    ("тесть", "тестя тестю тестем тесте"),
    ("свёкор", "свёкра свёкру свёкром свёкре свекор свекра свекру свекром"
               " свекре"),
    ("свекровь", "свекрови свекровью свёкровь"),
    ("внук", "внука внуку внуком внуке внуки внуков внукам внуками внучка"
             " внучки внучке внучку внучкой внучек внученька"),
    ("тётя", "тёти тёте тётю тётей тётка тетя тети тете тетю тетей тетка"),
    ("дядя", "дяди дяде дядю дядей дядька"),
    ("племянник", "племянника племяннику племянником племяннике племянница"
                  " племянницы племяннице племянницу племянницей"),
    ("зять", "зятя зятю зятем зяте зятья зятьёв зятьев"),
    ("невестка", "невестки невестке невестку невесткой сноха снохи снохе"
                 " сноху снохой"),
    ("кум", "кума куму кумом куме кума кумы куме куму кумой"),
)
# индекс: любое написание → вся группа
KIN_INDEX = {}


def is_birthday_query(words):
    """«День рождения», «днюха», «birthday» — слова, задающие повод."""
    low = [fold2(w) for w in words]
    return ("рождения" in low or "рожденья" in low or "рождение" in low
            or "рожденье" in low or "днюха" in low or "днюхи" in low
            or "днюху" in low or "днюхой" in low or "днюхе" in low
            or "birthday" in low)
for _g in KIN_GROUPS:
    _words = set()
    for _w in _g:
        _words |= {fold2(x) for x in _w.split()}
    for _w in _words:
        KIN_INDEX[_w] = _words


def name_forms(text):
    """Все написания, которые считаем тем же именем.

    Своё написание + варианты из словаря + падежи и притяжательные.
    Это ключи таблицы `name_form`: поиск больше не угадывает, а ищет точно.
    """
    word = fold2(text)
    if not word:
        return set()
    forms = {word}
    for group in NAME_GROUPS:
        if word in group:
            forms |= group
            break
    # родня: «дочери», «дочку», «дочкой» — та же дочь
    extra = KIN_INDEX.get(word)
    if extra:
        forms |= extra
    # падежи строим только от исходных написаний: склонять уже склонённое
    # («вовы» → «вовыа») — это мусор в таблице
    for base in list(forms):
        forms |= _case_forms(base)
        forms |= _possessives(base)
    return {f for f in forms if len(f) >= 3 and f not in FORM_STOP}


# «День рождения мамы» — не описание кадра, а дата. Эти слова выкидываем из
# остатка запроса и включаем календарный фильтр по дате рождения человека.
BIRTH_WORDS = frozenset((
    "день", "рождения", "рожденья", "рождение", "рожденье",
    "днюха", "днюхи", "днюху", "днюхой", "днюхе",
    "др", "birthday",
))


# Падеж имени, совпадающий с обычным словом: «в поле», «у дома» — это не люди.
FORM_STOP = frozenset(("поле", "дома", "горе", "море", "пора", "гости"))


def _name_words(alias):
    """Слова имени, которые индексируются отдельно от полной строки.

    «Селюнин Юра» — это фамилия и имя, и человек ищет то «Юра», то «Селюнин».
    Целиком такое имя fold2 склеивает в «селюнинюра», и по отдельности его не
    найти (дефект 30.12).

    Берём только двухсоставные имена. Три слова и больше — это обычно уже
    описание («Света с работы»), и отдельные слова такого псевдонима ловили бы
    обычные слова запроса: «работа» стала бы человеком.
    """
    words = [w for w in re.split(r"[\s\-—]+", (alias or "").strip()) if w]
    if len(words) != 2:
        return []
    out = []
    for w in words:
        key = fold2(w)
        if len(key) < 3 or key in QUERY_NOISE or key in BIRTH_WORDS:
            continue
        if key in FORM_STOP:
            continue
        out.append(w)
    return out


def rebuild_name_forms(conn, cluster_id):
    """Пересобрать формы имени кластера из его псевдонимов.

    Вызывается после любого изменения имён (задать имя, слияние), чтобы
    таблица форм не разъезжалась с face_alias.
    """
    conn.execute("DELETE FROM name_form WHERE cluster_id = ?", (cluster_id,))
    rows = conn.execute(
        "SELECT alias, alias_fold FROM face_alias WHERE cluster_id = ?",
        (cluster_id,)).fetchall()
    for r in rows:
        forms = name_forms(r["alias"] or r["alias_fold"])
        # плюс каждое слово двухсоставного имени: «Юра» должен находить
        # «Селюнин Юра», а «Селюнин» — того же человека по фамилии
        for word in _name_words(r["alias"] or ""):
            forms |= name_forms(word)
        for form in forms:
            conn.execute(
                "INSERT OR IGNORE INTO name_form(form_fold, cluster_id, alias_fold)"
                " VALUES (?, ?, ?)", (form, cluster_id, r["alias_fold"]))


def human_size(num):
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return ("%.0f %s" % (num, unit)) if unit == "B" else ("%.1f %s" % (num, unit))
        num /= 1024.0
    return str(num)


def dir_size(path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for fn in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    return total


GUEST_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<title>{{TITLE}} — общий альбом</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: #0b0d12; color: #e7ecf5;
    font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased; padding-bottom: env(safe-area-inset-bottom);
  }
  header {
    position: sticky; top: 0; z-index: 5; display: flex; align-items: center;
    gap: 10px; padding: 12px 14px calc(12px + env(safe-area-inset-top));
    background: rgba(11,13,18,.92); backdrop-filter: blur(8px);
    border-bottom: 1px solid #1d2230;
  }
  h1 { font-size: 16px; font-weight: 600; margin: 0; flex: 1; min-width: 0;
       overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cnt { color: #8a93a6; font-size: 13px; white-space: nowrap; }
  .btn {
    display: inline-flex; align-items: center; gap: 7px; border: 0;
    background: #2c6ef2; color: #fff; font: inherit; font-weight: 600;
    padding: 9px 14px; border-radius: 10px; cursor: pointer;
  }
  .btn:active { transform: scale(.98); }
  .btn:disabled { opacity: .55; }
  .btn--ghost { background: #1a1f2b; color: #cfd6e6; font-weight: 500; }
  main { padding: 10px 12px 40px; }
  .grid {
    display: grid; gap: 4px; grid-template-columns: repeat(auto-fill, minmax(108px, 1fr));
  }
  .cell {
    position: relative; padding-top: 100%; border-radius: 8px; overflow: hidden;
    background: #141924; cursor: pointer;
  }
  .cell img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
  .cell .play {
    position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    font-size: 26px; color: #fff; text-shadow: 0 1px 6px rgba(0,0,0,.7); pointer-events: none;
  }
  .hint { color: #8a93a6; text-align: center; padding: 30px 10px; }
  .lock { max-width: 340px; margin: 60px auto; padding: 0 16px; text-align: center; }
  .lock h2 { font-size: 17px; margin: 0 0 8px; }
  .lock p { color: #8a93a6; margin: 0 0 16px; }
  input[type=password] {
    width: 100%; padding: 11px 13px; border-radius: 10px; border: 1px solid #2a3244;
    background: #11151f; color: inherit; font: inherit; margin-bottom: 10px;
  }
  .err { color: #ff8d8d; font-size: 13px; min-height: 18px; margin-top: 8px; }
  #prog { margin: 0 0 10px; font-size: 13px; color: #9fb0cc; min-height: 18px; }
  .bar { height: 4px; background: #1b2130; border-radius: 3px; overflow: hidden; margin-top: 6px; }
  .bar > i { display: block; height: 100%; width: 0; background: #2c6ef2; transition: width .15s; }
  #log { font-size: 12.5px; color: #8a93a6; margin-top: 6px; }
  #log div { padding: 2px 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #log .bad { color: #ff8d8d; }
  #view {
    position: fixed; inset: 0; z-index: 20; display: none; background: #05070b;
    align-items: center; justify-content: center;
  }
  #view.on { display: flex; }
  #view img, #view video { max-width: 100%; max-height: 100%; }
  #view .close {
    position: absolute; top: calc(10px + env(safe-area-inset-top)); right: 12px;
    width: 40px; height: 40px; border-radius: 50%; border: 0; background: rgba(255,255,255,.14);
    color: #fff; font-size: 20px; line-height: 1; cursor: pointer;
  }
  .foot { color: #5f687a; font-size: 12px; text-align: center; margin-top: 22px; }
</style>
</head>
<body>
<header>
  <h1>{{TITLE}}</h1>
  <span class="cnt" id="cnt">{{COUNT}}</span>
  <button class="btn" id="add" style="display:none">Загрузить</button>
</header>
<main>
  <div id="lock" class="lock" style="display:none">
    <h2>Альбом под паролем</h2>
    <p>Введите пароль, который прислали вместе со ссылкой.</p>
    <input type="password" id="pwd" autocomplete="current-password" placeholder="Пароль">
    <button class="btn" id="unlock" style="width:100%">Открыть</button>
    <div class="err" id="lockerr"></div>
  </div>
  <div id="prog"></div>
  <div class="bar" id="bar" style="display:none"><i></i></div>
  <div id="log"></div>
  <div class="grid" id="grid"></div>
  <div class="hint" id="empty" style="display:none">Пока пусто</div>
  <div class="foot">Общий альбом галереи</div>
</main>
<div id="view"><button class="close" id="vclose">✕</button><div id="vinner"></div></div>
<input type="file" id="file" accept="image/*,video/*" multiple style="display:none">
<script>
(function () {
  var TOKEN = "{{TOKEN}}";
  var CAN_UPLOAD = "{{UPLOAD}}" === "1";
  var LOCKED = "{{LOCK}}" === "1";
  var base = "/g/" + TOKEN;
  var grid = document.getElementById("grid");
  var cnt = document.getElementById("cnt");
  var empty = document.getElementById("empty");
  var prog = document.getElementById("prog");
  var bar = document.getElementById("bar");
  var log = document.getElementById("log");
  var addBtn = document.getElementById("add");
  var fileInput = document.getElementById("file");
  var view = document.getElementById("view");

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function say(text, bad) {
    var d = el("div", bad ? "bad" : "", text);
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
  }

  function tile(p) {
    var cell = el("div", "cell");
    var img = el("img");
    img.loading = "lazy";
    img.src = p.kind === "video" ? (p.poster || p.thumb) : p.thumb;
    img.alt = p.name || "";
    cell.appendChild(img);
    if (p.kind === "video") cell.appendChild(el("div", "play", "▶"));
    cell.addEventListener("click", function () { open(p); });
    return cell;
  }

  function open(p) {
    var inner = document.getElementById("vinner");
    inner.textContent = "";
    if (p.kind === "video") {
      var v = document.createElement("video");
      v.src = p.full; v.controls = true; v.autoplay = true;
      v.setAttribute("playsinline", "");
      if (p.poster) v.poster = p.poster;
      inner.appendChild(v);
    } else {
      var i = el("img");
      i.src = p.full;
      inner.appendChild(i);
    }
    view.className = "on";
  }
  document.getElementById("vclose").addEventListener("click", function () {
    view.className = "";
    document.getElementById("vinner").textContent = "";
  });

  function render(items) {
    grid.textContent = "";
    for (var i = 0; i < items.length; i++) grid.appendChild(tile(items[i]));
    empty.style.display = items.length ? "none" : "";
  }

  function patchCount(n) {
    cnt.textContent = n ? String(n) : "";
  }

  function load() {
    return fetch("/api/guest/" + encodeURIComponent(TOKEN) + "/list?limit=200", { credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (d) { return { s: r.status, d: d }; }); })
      .then(function (o) {
        if (o.s === 401 && o.d && o.d.lock) { showLock(); return; }
        if (o.s !== 200) { say(o.d && o.d.error ? o.d.error : ("ошибка " + o.s), true); return; }
        patchCount(o.d.total);
        render(o.d.items || []);
        if (o.d.upload && CAN_UPLOAD) addBtn.style.display = "";
      })
      .catch(function () { say("нет связи с сервером", true); });
  }

  function showLock() {
    document.getElementById("lock").style.display = "";
  }

  document.getElementById("unlock").addEventListener("click", function () {
    var pwd = document.getElementById("pwd").value;
    var err = document.getElementById("lockerr");
    err.textContent = "";
    fetch("/api/guest/" + encodeURIComponent(TOKEN) + "/unlock", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: pwd })
    }).then(function (r) { return r.json().then(function (d) { return { s: r.status, d: d }; }); })
      .then(function (o) {
        if (o.s === 200) { document.getElementById("lock").style.display = "none"; load(); }
        else err.textContent = (o.d && o.d.error) || "не пустило";
      })
      .catch(function () { err.textContent = "нет связи"; });
  });

  addBtn.addEventListener("click", function () { fileInput.click(); });
  fileInput.addEventListener("change", function () {
    var files = Array.prototype.slice.call(fileInput.files || []);
    fileInput.value = "";
    if (files.length) run(files);
  });

  function send(file) {
    return new Promise(function (res, rej) {
      var x = new XMLHttpRequest();
      x.open("POST", "/api/guest/" + encodeURIComponent(TOKEN) + "/upload");
      x.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
      x.setRequestHeader("Content-Type", "application/octet-stream");
      x.upload.onprogress = function (e) {
        if (e.lengthComputable) bar.firstChild.style.width = (e.loaded / e.total * 100) + "%";
      };
      x.onload = function () {
        var d = null;
        try { d = JSON.parse(x.responseText); } catch (e) {}
        if (x.status >= 200 && x.status < 300) res(d || {});
        else rej(new Error((d && d.error) || ("HTTP " + x.status)));
      };
      x.onerror = function () { rej(new Error("нет связи")); };
      x.send(file);
    });
  }

  function run(files) {
    addBtn.disabled = true;
    bar.style.display = "";
    var i = 0, ok = 0, bad = 0;
    function next() {
      if (i >= files.length) {
        bar.style.display = "none";
        prog.textContent = "Готово: " + ok + (bad ? ", с ошибкой " + bad : "");
        addBtn.disabled = false;
        load();
        return;
      }
      var f = files[i++];
      prog.textContent = "Загружаю " + i + " из " + files.length + ": " + f.name;
      bar.firstChild.style.width = "0";
      send(f).then(function () {
        ok++; say("✓ " + f.name);
        next();
      }).catch(function (e) {
        bad++; say("✕ " + f.name + " — " + e.message, true);
        next();
      });
    }
    next();
  }

  if (LOCKED) showLock(); else load();
})();
</script>
</body>
</html>
"""

class Handler(BaseHTTPRequestHandler):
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
        if peer not in TRUSTED_PROXIES:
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
        if not token:
            hdr = self.headers.get("Authorization", "")
            if hdr.lower().startswith("bearer "):
                token = hdr[7:].strip()
        if not token:
            q = parse_qs(urlparse(self.path).query)
            token = (q.get("token", [""])[0] or "").strip()
        if not token:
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
        if COOKIE_SECURE:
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
        self.send_header("X-Content-Type-Options", "nosniff")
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
            self._json(200, {"status": "ok", "pil": HAVE_PIL, "heif": HAVE_HEIF})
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
            self._json(200, {"user": user, "roots": user_roots(user),
                             "all_roots": ROOTS, "can_scan": user["is_admin"],
                             "can_hide": can_hide(user),
                             "can_delete": can_delete(user),
                             "must_change": bool(user.get("must_change")),
                             "search": self._search_alive(),
                             "search_mode": user.get("search_mode", "auto"),
                             "search_delay_ms": delay,
                             "funnel_kinds": funnel,
                             "hide_documents": docs_hidden()})
        elif path == "/api/scan":
            self._json(200, dict(SCAN, total=self._total(user), roots=user_roots(user),
                                 all_roots=ROOTS, pct=scan_pct()))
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
                self._json(200, {"users": self._users_out(conn), "all_roots": ROOTS})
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
            self._json(200 if started else 409, {"started": started, "scan": dict(SCAN)})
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
            drop_caches()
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
    MUST_CHANGE_ALLOWED = ("/api/me", "/api/password", "/api/logout")

    def _must_change_block(self, path, user):
        if not user or not user.get("must_change"):
            return False
        if path in self.MUST_CHANGE_ALLOWED or not path.startswith("/api/"):
            return False
        self._json(403, {"error": "Сначала смените пароль",
                         "must_change": True})
        return True

    def _login(self):
        data = self._read_json() or {}
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
        remember = bool(data.get("remember"))

        ip = self._client_ip()
        now = time.time()
        with LOGIN_LOCK:
            hits = [t for t in LOGIN_FAILS.get(ip, []) if now - t < LOGIN_WINDOW]
            LOGIN_FAILS[ip] = hits
            if len(hits) >= LOGIN_MAX_FAILS:
                wait = int(LOGIN_WINDOW - (now - hits[0])) + 1
                self._json(429, {"error": "Слишком много попыток. Подождите %d с." % wait})
                return

        def failed():
            with LOGIN_LOCK:
                LOGIN_FAILS.setdefault(ip, []).append(time.time())
            time.sleep(0.4)  # ровный темп на перебор паролей
            self._json(401, {"error": "Неверный логин или пароль"})

        with db() as conn:
            user = auth.get_user_by_name(conn, username)
            stored = conn.execute(
                "SELECT pass_hash FROM users WHERE username = ? COLLATE NOCASE",
                (username,)).fetchone()
            ok = bool(stored) and auth.verify_password(password, stored[0])
            if not ok or user is None or user["disabled"]:
                failed()
                return
            with LOGIN_LOCK:
                LOGIN_FAILS.pop(ip, None)
            token, ttl = auth.create_session(
                conn, user["id"], remember=remember,
                ua=self.headers.get("User-Agent", ""),
                ip=ip)
            payload = {"user": user, "roots": user_roots(user), "all_roots": ROOTS,
                       "can_scan": user["is_admin"],
                       "must_change": bool(user.get("must_change")),
                       # нативному клиенту кука неудобна — отдаём сам токен
                       "token": token, "expires_in": ttl}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", self._set_cookie(token, ttl, remember))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _save_prefs(self, user):
        """Личные настройки: пока только режим поиска."""
        data = self._read_json() or {}
        mode = data.get("search_mode")
        if mode not in ("auto", "button"):
            self._json(400, {"error": "search_mode: auto или button"})
            return
        with db() as conn:
            auth.update_user(conn, user["id"], search_mode=mode)
        self._json(200, {"ok": True, "search_mode": mode})

    def _client_log(self, user):
        """Принять текст ошибки с телефона и дописать его в файл на сервере."""
        log_path = os.path.join(settings.data_dir, "client_log.txt")
        try:
            data = self._read_json()
        except Exception:
            data = None
        if not isinstance(data, dict):
            return self._json(400, {"error": "нет данных"})
        text = str(data.get("text") or "")[:20000]
        if not text.strip():
            return self._json(400, {"error": "пусто"})
        line = "\n===== %s · %s (id %s) =====\n%s\n" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), user.get("username"),
            user.get("id"), text)
        try:
            os.makedirs(settings.data_dir, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
            # файл не должен расти бесконечно: держим последние ~512 КБ
            if os.path.getsize(log_path) > 512 * 1024:
                with open(log_path, "r", encoding="utf-8",
                          errors="replace") as f:
                    tail = f.read()[-262144:]
                with open(log_path, "w", encoding="utf-8") as f:
                    f.write(tail)
        except OSError as exc:
            return self._json(500, {"error": "не записалось: %s" % exc})
        self._json(200, {"ok": True})

    def _client_log_read(self, query):
        """Последние строки журнала с телефонов (?tail=8000, максимум 64 КБ)."""
        try:
            tail = int(query.get("tail", ["8000"])[0])
        except (TypeError, ValueError):
            tail = 8000
        tail = max(500, min(tail, 65536))
        log_path = os.path.join(settings.data_dir, "client_log.txt")
        try:
            with open(log_path, "r", encoding="utf-8",
                      errors="replace") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - tail))
                text = f.read()
        except OSError:
            text = ""
        self._json(200, {"text": text, "bytes": len(text)})

    def _change_password(self, user):
        data = self._read_json() or {}
        old = data.get("old") or ""
        new = data.get("new") or ""
        with db() as conn:
            row = conn.execute("SELECT pass_hash FROM users WHERE id = ?",
                               (user["id"],)).fetchone()
            if not row or not auth.verify_password(old, row[0]):
                self._json(400, {"error": "Текущий пароль неверен"})
                return
            try:
                auth.update_user(conn, user["id"], password=new)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            # Пароль сменился — временный больше не нужен.
            auth.update_user(conn, user["id"], must_change=False)
            # сессии сброшены — выдаём новую, чтобы текущий браузер не вылетел
            token, ttl = auth.create_session(
                conn, user["id"], remember=True,
                ua=self.headers.get("User-Agent", ""),
                ip=self._client_ip())
        body = json.dumps({"ok": True, "token": token, "expires_in": ttl},
                          ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", self._set_cookie(token, ttl, True))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _admin_settings(self, user):
        """Глобальные настройки — правит только админ, действуют на всех."""
        if self.command == "GET":
            with db() as conn:
                self._json(200, {
                    "search_delay_ms": search_delay_ms(conn),
                    "min": SEARCH_DELAY_MIN,
                    "max": SEARCH_DELAY_MAX,
                    "hide_documents": docs_hidden(),
                    "hide_junk": junk_hidden(),
                    # Два разных порога: документы (своя настройка) и мусор
                    # (обученный фильтр). Клиенты раньше видели один.
                    "docs_threshold": docs_threshold(),
                    "trash_threshold": doc_threshold(),
                    "docs_flagged": self._docs_flagged(conn),
                    "funnel_kinds": funnel_kinds(conn),
                })
            return
        data = self._read_json() or {}

        # Какие пункты воронки видят обычные пользователи. Админ отмечает
        # галочками прямо в меню воронки, остальным список приходит в /api/me.
        raw_funnel = data.get("funnel_kinds")
        if raw_funnel is not None:
            if isinstance(raw_funnel, str):
                raw_funnel = raw_funnel.split(",")
            if not isinstance(raw_funnel, (list, tuple)):
                self._json(400, {"error": "funnel_kinds: нужен список"})
                return
            codes = []
            for part in raw_funnel:
                code = str(part).strip()
                if code not in FUNNEL_CODES:
                    self._json(400, {"error": "funnel_kinds: неизвестный пункт %r"
                                             % code})
                    return
                if code not in codes:
                    codes.append(code)
            if not codes:
                self._json(400, {"error": "funnel_kinds: нужен хотя бы один пункт"})
                return
            # "all" не съедает "hidden": скрытые — отдельная опт-ин галочка,
            # «всё» их не включает. Остальные поштучные коды при "all" всё равно
            # не имеют смысла — клиенты их не дают выставить.
            if "all" in codes:
                codes = ["all"] + [c for c in codes if c == "hidden"]
            with db() as conn:
                set_setting(conn, "funnel_kinds", ",".join(codes))
            self._json(200, {"ok": True, "funnel_kinds": codes})
            return

        # Порог документов — своя настройка (вкладка «Документы»).
        raw_docs_thr = data.get("docs_threshold")
        if raw_docs_thr is not None:
            try:
                dt = float(raw_docs_thr)
            except (TypeError, ValueError):
                self._json(400, {"error": "docs_threshold: нужно число"})
                return
            if not (DOC_THRESHOLD_MIN <= dt <= DOC_THRESHOLD_MAX):
                self._json(400, {"error": "docs_threshold: допустимо %.2f..%.2f"
                                         % (DOC_THRESHOLD_MIN, DOC_THRESHOLD_MAX)})
                return
            with db() as conn:
                set_setting(conn, "docs_threshold", "%.4f" % dt)
            DOCS_THR["val"] = None
            DOCS_THR["ts"] = 0.0
            drop_caches()
            with db() as conn:
                flagged = self._docs_flagged(conn)
            self._json(200, {"ok": True, "docs_threshold": dt,
                             "docs_flagged": flagged})
            return

        # Порог скрытия мусора — отдельно от флагов и задержки.
        raw_thr = data.get("doc_threshold")
        if raw_thr is not None:
            try:
                thr = float(raw_thr)
            except (TypeError, ValueError):
                self._json(400, {"error": "doc_threshold: нужно число"})
                return
            if not (DOC_THRESHOLD_MIN <= thr <= DOC_THRESHOLD_MAX):
                self._json(400, {"error": "doc_threshold: допустимо %.2f..%.2f"
                                         % (DOC_THRESHOLD_MIN, DOC_THRESHOLD_MAX)})
                return
            with db() as conn:
                set_setting(conn, "doc_threshold", "%.4f" % thr)
            TRASH_FLAG["val"] = None
            TRASH_FLAG["ts"] = 0.0
            drop_caches()
            with db() as conn:
                flagged = self._docs_flagged(conn)
            self._json(200, {"ok": True, "docs_threshold": thr,
                             "docs_flagged": flagged})
            return

        # Скрытие документов — булев флаг, можно менять отдельно от задержки.
        if "hide_documents" in data:
            raw = data.get("hide_documents")
            if isinstance(raw, str):
                on = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                on = bool(raw)
            with db() as conn:
                set_setting(conn, "hide_documents", "1" if on else "0")
            DOCS_FLAG["on"] = None
            DOCS_FLAG["ts"] = 0.0
            drop_caches()

        # Мусор прячется отдельной галочкой: свой флаг, свой смысл.
        if "hide_junk" in data:
            raw = data.get("hide_junk")
            if isinstance(raw, str):
                jon = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                jon = bool(raw)
            with db() as conn:
                set_setting(conn, "hide_junk", "1" if jon else "0")
            JUNK_FLAG["on"] = None
            JUNK_FLAG["ts"] = 0.0
            drop_caches()

        raw = data.get("search_delay_ms")
        if raw is None:
            if "hide_documents" in data or "hide_junk" in data:
                self._json(200, {"ok": True, "hide_documents": docs_hidden(),
                                 "hide_junk": junk_hidden()})
            else:
                self._json(400, {"error": "нечего сохранять"})
            return
        try:
            val = int(raw)
        except (TypeError, ValueError):
            self._json(400, {"error": "search_delay_ms: нужно число"})
            return
        if not (SEARCH_DELAY_MIN <= val <= SEARCH_DELAY_MAX):
            self._json(400, {"error": "search_delay_ms: допустимо %d..%d"
                                     % (SEARCH_DELAY_MIN, SEARCH_DELAY_MAX)})
            return
        with db() as conn:
            set_setting(conn, "search_delay_ms", val)
        self._json(200, {"ok": True, "search_delay_ms": val,
                         "hide_documents": docs_hidden()})

    def _admin_scan_config(self, user):
        """Расписание полного скана: mode/every/at/tz.

        Время приходит от браузера вместе со смещением пояса (JavaScript знает
        его точно), поэтому в базе лежит и то и другое: контейнер в UTC и «04:00»
        без пояса означало бы другое время.
        """
        data = self._read_json() or {}
        if not isinstance(data, dict):
            self._json(400, {"error": "нужен JSON"})
            return
        with db() as conn:
            cfg = scan_config(conn)
            mode = data.get("mode", cfg["mode"])
            if mode not in SCAN_MODES:
                self._json(400, {"error": "mode: off, interval или daily"})
                return
            every = cfg["every"] or SCAN_EVERY_DEFAULT
            if "every" in data:
                try:
                    every = int(data["every"])
                except (TypeError, ValueError):
                    self._json(400, {"error": "every: нужно число секунд"})
                    return
            if every and every < SCAN_EVERY_MIN:
                self._json(400, {"error": "every: не чаще раза в %d минут"
                                          % (SCAN_EVERY_MIN // 60)})
                return
            at = str(data.get("at") or cfg["at"]).strip()
            if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
                self._json(400, {"error": "at: нужно время ЧЧ:ММ"})
                return
            try:
                tz = int(data.get("tz", cfg["tz"]))
            except (TypeError, ValueError):
                tz = cfg["tz"]
            tz = max(-720, min(840, tz))
            set_setting(conn, "scan_mode", mode)
            set_setting(conn, "scan_every", every)
            set_setting(conn, "scan_at", at)
            set_setting(conn, "scan_tz", tz)
            cfg = scan_config(conn)

            # Расписание очистки корзины приходит отдельным блоком: у него свои
            # mode/every/at и срок хранения. Нет блока — не трогаем.
            tdata = data.get("trash")
            if isinstance(tdata, dict):
                tc = trash_config(conn)
                tmode = tdata.get("mode", tc["mode"])
                if tmode not in TRASH_MODES:
                    self._json(400, {"error": "trash.mode: off, interval или daily"})
                    return
                tevery = tc["every"] or TRASH_EVERY_DEFAULT
                if "every" in tdata:
                    try:
                        tevery = int(tdata["every"])
                    except (TypeError, ValueError):
                        self._json(400, {"error": "trash.every: нужно число секунд"})
                        return
                if tevery and tevery < TRASH_EVERY_MIN:
                    self._json(400, {"error": "trash.every: не чаще раза в %d минут"
                                              % (TRASH_EVERY_MIN // 60)})
                    return
                tat = str(tdata.get("at") or tc["at"]).strip()
                if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", tat):
                    self._json(400, {"error": "trash.at: нужно время ЧЧ:ММ"})
                    return
                tdays = tc["days"]
                if "days" in tdata:
                    try:
                        tdays = int(tdata["days"])
                    except (TypeError, ValueError):
                        self._json(400, {"error": "trash.days: нужно число дней"})
                        return
                if not (1 <= tdays <= TRASH_DAYS_MAX):
                    self._json(400, {"error": "trash.days: допустимо 1..%d"
                                              % TRASH_DAYS_MAX})
                    return
                set_setting(conn, "trash_mode", tmode)
                set_setting(conn, "trash_every", tevery)
                set_setting(conn, "trash_at", tat)
                set_setting(conn, "trash_days", tdays)
                set_setting(conn, "trash_tz", tz)
        drop_caches()
        self._json(200, scan_config_public(cfg))

    @staticmethod
    def _docs_flagged(conn):
        """Сколько фото скрывается каждой из двух моделей.

        doc_flags — офлайн-модель документов (порог DOC_THRESHOLD),
        trash_flags — обученный на метках админа фильтр (порог из настроек).
        """
        thr = doc_threshold()
        try:
            docs = conn.execute(
                "SELECT COUNT(*) FROM doc_flags WHERE score >= ?",
                (docs_threshold(),)).fetchone()[0]
            trash = conn.execute(
                "SELECT COUNT(*) FROM trash_flags WHERE score >= ?",
                (thr,)).fetchone()[0]
        except sqlite3.Error:
            return {"hidden": 0, "threshold": thr, "docs": 0, "trash": 0,
                    "docs_threshold": docs_threshold()}
        return {"hidden": max(docs, trash), "threshold": thr, "docs": docs,
                "trash": trash, "docs_threshold": docs_threshold()}

    # --------------------------------------------------- мусор/документы ---
    def _admin_trash_train(self, user):
        """Обучить фильтр мусора на ручных метках и обновить doc_flags.

        Векторы живут в сервисе gallery-search (в контейнере нет numpy),
        поэтому считает он, а мы только передаём метки и принимаем score.
        """
        if not SEARCH_URL:
            self._json(503, {"error": "сервис поиска не настроен (SEARCH_URL)"})
            return
        with db() as conn:
            rows = conn.execute(
                "SELECT photo_id, label FROM doc_label").fetchall()
            labels = [[int(r[0]), int(r[1])] for r in rows]
        pos = sum(1 for _, lab in labels if lab == 1)
        if pos < 3:
            self._json(400, {"error": "мало меток «мусор»: нужно минимум 3, есть %d" % pos})
            return
        thr = doc_threshold()
        try:
            req = urllib.request.Request(
                SEARCH_URL + "/train_trash",
                data=json.dumps({"labels": labels, "threshold": thr}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=120) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            self._json(502, {"error": "сервис обучения отказал: %s" % detail})
            return
        except Exception as e:  # noqa: BLE001
            self._json(503, {"error": "сервис обучения недоступен: %s" % type(e).__name__})
            return
        scores = payload.get("scores") or []
        if not scores:
            self._json(502, {"error": "сервис вернул пустой список оценок"})
            return
        with db() as conn:
            conn.execute("DELETE FROM trash_flags")
            conn.executemany(
                "INSERT INTO trash_flags (photo_id, score) VALUES (?, ?)",
                [(int(pid), float(sc)) for pid, sc in scores])
            conn.commit()
            hidden = conn.execute(
                "SELECT COUNT(*) FROM trash_flags WHERE score >= ?", (thr,)).fetchone()[0]
        DOCS_FLAG["on"] = None
        DOCS_FLAG["ts"] = 0.0
        drop_caches()
        stats = payload.get("stats") or {}
        stats["hidden_now"] = int(hidden)
        stats["total"] = len(scores)
        stats["threshold"] = thr
        stats["ms"] = payload.get("ms")
        self._json(200, {"ok": True, "stats": stats})

    def _admin_trash(self, query, user):
        """Сетка для разметки мусора: последние фото + текущее состояние меток.

        Фильтры:
          view = all | marked | unmarked | hidden | visible
          q    — подстрока имени файла
        Возвращает для каждого фото: id, name, path, w, h, ts,
        label (0/1/null), score (автооценка или null), hidden (bool).
        """
        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0
        view = (query.get("view", ["all"])[0] or "all").strip()
        needle = (query.get("q", [""])[0] or "").strip()
        thr = doc_threshold()

        where, params = [], []
        if needle:
            where.append("p.name_fold LIKE ? ESCAPE '\\'")
            params.append("%" + like_prefix(fold(needle)) + "%")
        if view == "marked":
            where.append("l.photo_id IS NOT NULL")
        elif view == "unmarked":
            where.append("l.photo_id IS NULL")
        elif view == "hidden":
            where.append("(" + self._hidden_cond() + ")")
        elif view == "visible":
            where.append("NOT (" + self._hidden_cond() + ")")
        clause = (" WHERE " + " AND ".join(where)) if where else ""

        base = ("FROM photos p"
                " LEFT JOIN doc_label l ON l.photo_id = p.id"
                " LEFT JOIN doc_flags f ON f.photo_id = p.id"
                " LEFT JOIN trash_flags t ON t.photo_id = p.id")
        with db() as conn:
            total = conn.execute("SELECT COUNT(*) " + base + clause, params).fetchone()[0]
            rows = conn.execute(
                "SELECT p.id, p.path, p.name, p.w, p.h, p.size,"
                " COALESCE(p.taken, p.mtime) AS ts, l.label, f.score, t.score AS tscore "
                + base + clause +
                " ORDER BY COALESCE(p.taken, p.mtime) DESC LIMIT ? OFFSET ?",
                params + [limit, offset]).fetchall()
            labeled = conn.execute(
                "SELECT COUNT(*) FROM doc_label WHERE label = 1").fetchone()[0]
            labeled_ok = conn.execute(
                "SELECT COUNT(*) FROM doc_label WHERE label = 0").fetchone()[0]
            auto = conn.execute(
                "SELECT COUNT(*) FROM trash_flags WHERE score >= ?",
                (thr,)).fetchone()[0]
        # Две галочки — два дела: документы и похожий мусор.
        hide_on = junk_hidden()
        docs_on = docs_hidden()
        photos = []
        for r in rows:
            # score в ответе — самая сильная из двух моделей, по ней и решается.
            sc = r["score"]
            ts = r["tscore"]
            if ts is not None and (sc is None or ts >= thr):
                sc = ts
            hidden = (r["label"] == 1) or (r["label"] != 0 and (
                (hide_on and r["tscore"] is not None and r["tscore"] >= thr)
                or (docs_on and r["score"] is not None
                    and r["score"] >= docs_threshold())))
            # Кто именно спрятал: вручную, документы или мусор. Без этого
            # в админке не понять, чья галочка отвечает за пропажу файла.
            doc_hit = (docs_on and r["score"] is not None
                       and r["score"] >= docs_threshold())
            junk_hit = (hide_on and r["tscore"] is not None and r["tscore"] >= thr)
            by = "manual" if r["label"] == 1 else (
                "doc" if doc_hit else ("junk" if junk_hit else ""))
            photos.append({
                "id": r["id"], "name": r["name"], "path": r["path"],
                "w": r["w"], "h": r["h"], "size": r["size"], "ts": r["ts"],
                "label": r["label"], "score": sc, "hidden": bool(hidden),
                "dscore": r["score"], "jscore": r["tscore"], "by": by,
            })
        return {
            "total": total, "limit": limit, "offset": offset, "view": view,
            "hide_on": hide_on, "docs_on": docs_on, "threshold": thr,
            "counts": {"trash": labeled, "keep": labeled_ok, "auto": auto},
            "photos": photos,
        }

    @staticmethod
    def _hidden_cond():
        """SQL-условие «фото сейчас не видно» — для фильтров в админке.

        Порог подставляется литералом: это число из настроек, а `?` здесь
        нельзя — условие вклеивается в строку, куда params не прокидываются.
        """
        parts = ["p.id IN (SELECT photo_id FROM doc_label WHERE label = 1)"]
        no_keep = "p.id NOT IN (SELECT photo_id FROM doc_label WHERE label = 0)"
        if docs_hidden():
            parts.append(
                "(p.id IN (SELECT photo_id FROM doc_flags WHERE score >= %s) AND %s)"
                % (float(docs_threshold()), no_keep))
        if junk_hidden():
            parts.append(
                "(p.id IN (SELECT photo_id FROM trash_flags WHERE score >= %s) AND %s)"
                % (float(doc_threshold()), no_keep))
        return "(" + " OR ".join(parts) + ")"

    def _admin_trash_label(self, user):
        """Поставить или снять ручную метку мусора.

        Тело: {"id": 123, "label": 1|0|null}. null — снять метку совсем.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "id: нужно число"})
            return
        raw = data.get("label", None)
        if raw is None or raw == "":
            label = None
        else:
            try:
                label = int(raw)
            except (TypeError, ValueError):
                self._json(400, {"error": "label: 0, 1 или null"})
                return
            if label not in (0, 1):
                self._json(400, {"error": "label: допустимо 0, 1 или null"})
                return
        with db() as conn:
            exists = conn.execute("SELECT 1 FROM photos WHERE id = ?", (pid,)).fetchone()
            if exists is None:
                self._json(404, {"error": "фото не найдено"})
                return
            if label is None:
                conn.execute("DELETE FROM doc_label WHERE photo_id = ?", (pid,))
            else:
                conn.execute(
                    "INSERT INTO doc_label (photo_id, label, created) VALUES (?, ?, ?)"
                    " ON CONFLICT(photo_id) DO UPDATE SET label = excluded.label,"
                    " created = excluded.created",
                    (pid, label, time.time()))
            conn.commit()
            counts = {
                "trash": conn.execute(
                    "SELECT COUNT(*) FROM doc_label WHERE label = 1").fetchone()[0],
                "keep": conn.execute(
                    "SELECT COUNT(*) FROM doc_label WHERE label = 0").fetchone()[0],
            }
            score = conn.execute(
                "SELECT score FROM trash_flags WHERE photo_id = ?",
                (pid,)).fetchone()
            drop_caches()
        self._json(200, {"ok": True, "id": pid, "label": label,
                         "score": score[0] if score else None,
                         "counts": counts})

    def _admin_photo_hide(self, user):
        """Скрыть файл от всех или вернуть обратно.

        Тело: {"id": N, "on": true|false}. Скрытое не отдаётся ни в ленте, ни в
        поиске, ни в таймлайне, ни по прямой ссылке /img/, ни в шаринге — только
        админу. Файл при этом не трогаем: это не корзина, всё обратимо.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        if not media_allowed(user, pid, "hide"):
            self._json(403, {"error": "нет прав на этот файл"})
            return
        code, payload = hide_one(pid, data.get("on"))
        self._json(code, payload)

    def _admin_photo_date(self, user):
        """Правка даты съёмки вручную.

        Тело: {"id": N, "date": "ГГГГ-ММ-ДДTЧЧ:ММ", "tz": минуты, "reset": bool}.

        Зачем: у пересланных/пересохранённых файлов EXIF теряется, и сканер берёт
        `DateTime` (время записи файла) — снимок уезжает в чужой месяц. Дату можно
        поправить руками; файл при этом не трогаем — правим только строку в базе,
        поэтому `taken_fixed = 1` защищает значение от следующего скана.

        `tz` — смещение часового пояса клиента в минутах (как в /api/photos).
        Дату человек вводит в своих часах, поэтому храним так, чтобы при том же
        смещении `strftime(...)` вернул ровно введённое число.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        # смещение клиента нужно и при сбросе: дату отдаём в его часах
        try:
            tz = int(data.get("tz") or 0)
        except (TypeError, ValueError):
            tz = 0
        if abs(tz) > 18 * 60:
            tz = 0

        def iso_client(value):
            """ISO-время в часах клиента — клиенты рисуют дату из этой строки."""
            if value is None:
                return None
            try:
                return datetime.fromtimestamp(
                    float(value), timezone(timedelta(minutes=tz))).isoformat()
            except (TypeError, ValueError, OSError, OverflowError):
                return None

        with db() as conn:
            row = conn.execute("SELECT id, path FROM photos WHERE id = ?",
                               (pid,)).fetchone()
            if not row:
                self._json(404, {"error": "фото не найдено"})
                return
            if data.get("reset"):
                # вернуть как в файле: перечитываем EXIF и снимаем защиту
                meta = read_meta(row["path"])
                conn.execute(
                    "UPDATE photos SET taken = ?, taken_fixed = 0 WHERE id = ?",
                    (meta.get("taken"), pid))
                conn.commit()
                self._json(200, {"ok": True, "id": pid, "ts": meta.get("taken"),
                                 "date": iso_client(meta.get("taken")),
                                 "fixed": False})
                return
            raw = str(data.get("date") or "").strip()
            try:
                naive = datetime.strptime(raw[:16], "%Y-%m-%dT%H:%M")
            except ValueError:
                self._json(400, {"error": "date: нужен формат ГГГГ-ММ-ДДTЧЧ:ММ"})
                return
            # EXIF-время у нас лежит как «наивное в UTC», а показ сдвигается
            # на смещение клиента — значит из введённого вычитаем то же смещение.
            ts = calendar.timegm(naive.timetuple()) - tz * 60
            conn.execute("UPDATE photos SET taken = ?, taken_fixed = 1 WHERE id = ?",
                         (float(ts), pid))
            conn.commit()
        drop_caches()
        self._json(200, {"ok": True, "id": pid, "ts": ts,
                         "date": iso_client(ts), "fixed": True})

    # ---------------------------------------------------------- даты пачками
    # В старых папках EXIF часто потерян, и сканер ставит дату файла. В итоге
    # летний снимок оказывается 1 января, а «Новый год» собирается из чужих
    # кадров. Править по одному фото — вечер работы, поэтому папками.
    DATE_RANGE_RX = None

    @staticmethod
    def _date_from_name(rel):
        """Дата из имени папки: «19.09.2007», «2010-08-02», «15-16.07.06».

        Возвращает (iso_дата | None, сколько_дней). Диапазон «15-16» читаем как
        два дня: в старой папке так и написано — «ДР Важовой 15-16.07.06».
        """
        name = rel or ""
        m = re.search(r"(20\d{2})-(\d{1,2})-(\d{1,2})", name)
        if m:
            yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return ("%04d-%02d-%02d" % (yy, mm, dd), 1)
        rng = re.search(r"(\d{1,2})\s*[-–—]\s*(\d{1,2})[.\-](\d{1,2})[.\-](\d{2,4})", name)
        if rng:
            d1, d2, mm, yy = (int(rng.group(1)), int(rng.group(2)),
                              int(rng.group(3)), int(rng.group(4)))
            if yy < 100:
                yy += 2000 if yy < 70 else 1900
            if 1 <= d1 <= 31 and 1 <= d2 <= 31 and 1 <= mm <= 12:
                days = d2 - d1 + 1
                if 1 <= days <= 14:
                    return ("%04d-%02d-%02d" % (yy, mm, d1), days)
        m2 = re.search(r"(\d{1,2})[.\-](\d{1,2})[.\-](\d{2,4})", name)
        if m2:
            dd, mm, yy = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
            if yy < 100:
                yy += 2000 if yy < 70 else 1900
            if 1 <= dd <= 31 and 1 <= mm <= 12:
                return ("%04d-%02d-%02d" % (yy, mm, dd), 1)
        return (None, 1)

    def _admin_dates_suspect(self, user):
        """Папки, где дата фото похожа на ошибку.

        Два случая: в имени папки написана дата и она расходится с тем, что
        в базе; и «заглушка» — вся папка стоит на 1 января. Оба чинятся одной
        кнопкой, поэтому и отдаём их одним списком.
        """
        try:
            tz = int((self.query.get("tz", ["0"])[0] or 0))
        except ValueError:
            tz = 0
        if abs(tz) > 18 * 60:
            tz = 0
        with db() as conn:
            rows = conn.execute(
                "SELECT root, rel, taken FROM photos"
                " WHERE taken_fixed = 0 AND taken IS NOT NULL AND rel IS NOT NULL"
                " AND rel != ''").fetchall()
        groups = {}
        for r in rows:
            key = (r["root"], r["rel"])
            g = groups.setdefault(key, {"n": 0, "days": {}})
            g["n"] += 1
            t = datetime.fromtimestamp(float(r["taken"]),
                                       timezone(timedelta(minutes=tz)))
            d = "%04d-%02d-%02d" % (t.year, t.month, t.day)
            g["days"][d] = g["days"].get(d, 0) + 1
        out = []
        for (root, rel), g in groups.items():
            if g["n"] < 2:
                continue
            have, hn = max(g["days"].items(), key=lambda kv: kv[1])
            iso, days = self._date_from_name(rel)
            kind = ""
            if iso and iso != have:
                kind = "name"          # дата написана в имени папки
            elif len(g["days"]) == 1 and have[5:] == "01-01":
                kind = "stub"          # вся папка на 1 января — так выглядит пустой EXIF
            if not kind:
                continue
            if kind == "name" and hn > g["n"] * 0.9 and iso == have:
                continue
            out.append({
                "key": root + "|" + rel,
                "root": root, "rel": rel,
                "title": rel.split("/")[-1] or rel,
                "count": g["n"],
                "kind": kind,
                "have": have,
                "suggest": iso or "",
                "days": days if kind == "name" else 1,
                "mismatch": g["n"] - hn,
            })
        out.sort(key=lambda x: (-x["mismatch"], -x["count"]))
        self._json(200, {"groups": out[:200], "total": len(out)})

    def _admin_dates_apply(self, user):
        """Поставить дату всей папке.

        Тело: {"root", "rel", "date": "ГГГГ-ММ-ДД", "days": N, "tz": минуты}.

        Время суток у каждого снимка сохраняем: меняем только календарь.
        Если в имени папки был диапазон («15-16.07.06»), `days` > 1 и фото
        раскладываются по дням в том порядке, в каком были сняты.
        """
        data = self._read_json() or {}
        root = str(data.get("root") or "").strip()
        rel = str(data.get("rel") or "").strip()
        raw = str(data.get("date") or "").strip()
        if not root or not rel:
            self._json(400, {"error": "нужны root и rel"})
            return
        try:
            start = datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except ValueError:
            self._json(400, {"error": "date: нужен формат ГГГГ-ММ-ДД"})
            return
        try:
            days = int(data.get("days") or 1)
        except (TypeError, ValueError):
            days = 1
        days = max(1, min(days, 31))
        try:
            tz = int(data.get("tz") or 0)
        except (TypeError, ValueError):
            tz = 0
        if abs(tz) > 18 * 60:
            tz = 0
        with db() as conn:
            rows = conn.execute(
                "SELECT id, taken FROM photos WHERE root = ? AND rel = ?"
                " ORDER BY taken, id", (root, rel)).fetchall()
            if not rows:
                self._json(404, {"error": "в этой папке нет фотографий"})
                return
            n = len(rows)
            for i, r in enumerate(rows):
                old = float(r["taken"] or 0)
                if old <= 0:
                    # у файла нет даты вовсе: полдень лучше, чем полночь —
                    # иначе снимок уезжает в предыдущий день у соседа слева
                    t = datetime(2000, 1, 1, 12, 0, 0)
                else:
                    t = datetime.fromtimestamp(old, timezone(timedelta(minutes=tz)))
                bucket = min(days - 1, int(i * days / n))
                day = start + timedelta(days=bucket)
                naive = datetime(day.year, day.month, day.day,
                                 t.hour, t.minute, t.second)
                ts = float(calendar.timegm(naive.timetuple()) - tz * 60)
                conn.execute(
                    "UPDATE photos SET taken = ?, taken_fixed = 1 WHERE id = ?",
                    (ts, r["id"]))
            conn.commit()
        drop_caches()
        self._json(200, {"ok": True, "count": n, "date": start.isoformat(),
                         "days": days})

    def _admin_photos_hide(self, user):
        """Пакетно: {"ids": [..], "on": true|false}. Ответ — что реально изменилось."""
        data = self._read_json()
        ids, err = parse_ids(data)
        if err:
            self._json(400, {"error": err})
            return
        if not ids:
            self._json(400, {"error": "пустой список ids"})
            return
        on = data.get("on")
        want = None if on is None else bool(on)
        done, errors = [], []
        for pid in ids:
            if not media_allowed(user, pid, "hide"):
                errors.append({"id": pid, "error": "нет прав на этот файл"})
                continue
            code, payload = hide_one(pid, want)
            if code == 200:
                done.append(pid)
                if want is None:
                    want = bool(payload.get("hidden"))
            else:
                errors.append({"id": pid, "error": payload.get("error")})
        self._json(200, {"ids": done, "count": len(done), "errors": errors,
                         "hidden": bool(want)})
        if done:
            # в кэше дублей лежит снимок колонки hidden: после скрытия/возврата
            # его надо пересчитать, иначе экран покажет старые метки
            DUP_CACHE["stale"] = True

    def _admin_photo_delete(self, user):
        """Удалить фотографию с сервера.

        Файл не стирается безвозвратно: он уезжает в PHOTO_TRASH/<дата>/, а из
        базы запись убирается. Так ошибку админа всегда можно откатить — файл
        на месте, достаточно вернуть его в корень и пересканировать.
        """
        data = self._read_json()
        if not isinstance(data, dict):
            self._json(400, {"error": "нужен JSON с полем id"})
            return
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id фотографии"})
            return
        if not media_allowed(user, pid, "delete"):
            self._json(403, {"error": "нет прав на этот файл"})
            return
        code, payload = delete_one(pid)
        if code == 200:
            DUP_CACHE["stale"] = True
        self._json(code, payload)

    def _admin_photos_delete(self, user):
        """Пакетное удаление: {"ids": [..]}. Возвращает список удалённых и ошибки."""
        data = self._read_json()
        ids, err = parse_ids(data)
        if err:
            self._json(400, {"error": err})
            return
        if not ids:
            self._json(400, {"error": "пустой список ids"})
            return
        done, errors = [], []
        for pid in ids:
            if not media_allowed(user, pid, "delete"):
                errors.append({"id": pid, "error": "нет прав на этот файл"})
                continue
            code, payload = delete_one(pid)
            if code == 200:
                done.append(pid)
            else:
                errors.append({"id": pid, "error": payload.get("error")})
        if done:
            # группы дубликатов пересчитаются при следующем открытии экрана
            DUP_CACHE["stale"] = True
        self._json(200, {"ok": True, "ids": done, "deleted": len(done),
                         "errors": errors})

    def _admin_faces(self, query, user):
        """Список кластеров лиц: обложка, размер, имя.

        Сортировка: именованные сверху (по размеру), потом безымянные по размеру.
        Админ видит все лица; обычный пользователь сюда не попадает.
        """
        try:
            limit = min(int(query.get("limit", ["300"])[0] or 300), 2000)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
            min_size = max(int(query.get("min_size", ["3"])[0] or 3), 1)
        except ValueError:
            limit, offset, min_size = 300, 0, 3
        named = (query.get("named", [""])[0] or "").strip()
        q = (query.get("q", [""])[0] or "").strip()
        with db() as conn:
            where = ["size >= ?"]
            params = [min_size]
            if named == "yes":
                where.append("name IS NOT NULL AND name <> ''")
            elif named == "no":
                where.append("(name IS NULL OR name = '')")
            # Поиск по имени и псевдонимам. SQLite LIKE не знает кириллицу,
            # а именованных кластеров сотни — фильтруем в Python и подставляем id.
            if q:
                ql = q.casefold()
                hit = set()
                for r in conn.execute("SELECT id, name FROM face_cluster"):
                    if ql in (r["name"] or "").casefold():
                        hit.add(r["id"])
                for a in conn.execute("SELECT cluster_id, alias FROM face_alias"):
                    if ql in (a["alias"] or "").casefold():
                        hit.add(a["cluster_id"])
                if not hit:
                    where.append("1 = 0")
                else:
                    where.append("id IN (" + ",".join("?" * len(hit)) + ")")
                    params.extend(sorted(hit))
            clause = " WHERE " + " AND ".join(where)
            total = conn.execute("SELECT COUNT(*) FROM face_cluster" + clause,
                                 params).fetchone()[0]
            unnamed = conn.execute(
                "SELECT COUNT(*) FROM face_cluster WHERE name IS NULL OR name = ''"
                ).fetchone()[0]
            rows = conn.execute(
                "SELECT id, size, photo_id, x1, y1, x2, y2, name, birth"
                " FROM face_cluster"
                + clause +
                " ORDER BY (name IS NULL OR name = '') ASC, size DESC"
                " LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
            ids = [r["id"] for r in rows]
            alias_map = {}
            if ids:
                marks = ",".join("?" * len(ids))
                for a in conn.execute(
                        "SELECT cluster_id, alias FROM face_alias WHERE cluster_id IN ("
                        + marks + ") ORDER BY cluster_id, rowid", ids):
                    alias_map.setdefault(a["cluster_id"], []).append(a["alias"])
        return {
            "total": total,
            "unnamed": unnamed,
            "limit": limit,
            "offset": offset,
            "clusters": [
                {"id": r["id"], "size": r["size"], "photo_id": r["photo_id"],
                 "box": [r["x1"], r["y1"], r["x2"], r["y2"]],
                 "name": r["name"] or "",
                 "birth": r["birth"] or "",
                 "aliases": alias_map.get(r["id"], [])}
                for r in rows
            ],
        }

    def _admin_face_birth(self, user):
        """Дата рождения человека: по ней работает запрос «день рождения мамы».

        Пустая строка стирает дату. Год необязателен — «14.05» тоже годится:
        для поиска фото нужен только день и месяц.
        """
        data = self._read_json() or {}
        try:
            cid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "id: нужно число"})
            return
        raw = (data.get("birth") or "").strip()
        iso = parse_birth(raw)
        if iso is None:
            self._json(400, {"error": "дата: дд.мм.гггг или дд.мм"})
            return
        iso = iso or None
        with db() as conn:
            row = conn.execute("SELECT 1 FROM face_cluster WHERE id = ?",
                               (cid,)).fetchone()
            if not row:
                self._json(404, {"error": "такого человека нет"})
                return
            conn.execute("UPDATE face_cluster SET birth = ? WHERE id = ?", (iso, cid))
        self._json(200, {"ok": True, "id": cid, "birth": iso or ""})

    def _admin_face_name(self, user):
        """Задать имя кластера и его псевдонимы через запятую.

        «Вова, Владимир, Вовка» — три отдельных псевдонима. Поиск по любому
        из них найдёт человека. Основное имя (первое) идёт в face_cluster.name,
        все варианты — в face_alias.
        Пустая строка снимает метку и все псевдонимы.
        """
        data = self._read_json() or {}
        try:
            cid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "id: нужно число"})
            return
        raw = (data.get("name") or "").strip()
        # Разбираем «Вова, Владимир» и нормализуем пробелы внутри.
        parts = [" ".join(p.split()) for p in raw.split(",")]
        aliases = []
        seen = set()
        for p in parts:
            if not p:
                continue
            key = fold(p)
            if not key or key in seen:
                continue
            seen.add(key)
            aliases.append((p, key))
        if len(aliases) > 20:
            self._json(400, {"error": "не больше 20 имён"})
            return
        long_alias = [p for p, _ in aliases if len(p) > 60]
        if long_alias:
            self._json(400, {"error": "имя длиннее 60 символов"})
            return
        name = aliases[0][0] if aliases else ""
        with db() as conn:
            row = conn.execute("SELECT id FROM face_cluster WHERE id = ?",
                               (cid,)).fetchone()
            if row is None:
                self._json(404, {"error": "кластер не найден"})
                return
            conn.execute("UPDATE face_cluster SET name = ? WHERE id = ?",
                         (name or None, cid))
            conn.execute("DELETE FROM face_alias WHERE cluster_id = ?", (cid,))
            for alias, key in aliases:
                conn.execute("INSERT OR IGNORE INTO face_alias VALUES (?, ?, ?)",
                             (cid, alias, key))
            rebuild_name_forms(conn, cid)
            conn.commit()
        self._json(200, {"ok": True, "id": cid, "name": name,
                         "aliases": [a for a, _ in aliases]})

    def _admin_face_merge(self, user):
        """Слить несколько кластеров лиц в один.

        Принимает `ids: [1, 2, 3]` и необязательный `target` — кто останется.
        Без target главным становится именованный (самый крупный из именованных),
        иначе самый крупный вообще. Имена остальных переезжают псевдонимами,
        лица переносятся без дублей, лишние кластеры удаляются.
        Старый формат {from, into} тоже принимается.
        """
        data = self._read_json() or {}
        raw = data.get("ids")
        if raw is None and data.get("from") is not None and data.get("into") is not None:
            raw = [data.get("from"), data.get("into")]
        if not isinstance(raw, list):
            self._json(400, {"error": "ids: нужен список кластеров"})
            return
        try:
            ids = sorted({int(v) for v in raw})
        except (TypeError, ValueError):
            self._json(400, {"error": "ids: нужны числа"})
            return
        if len(ids) < 2:
            self._json(400, {"error": "нужно минимум два кластера"})
            return
        if len(ids) > 50:
            self._json(400, {"error": "не больше 50 кластеров за раз"})
            return
        try:
            target = data.get("target")
            target = int(target) if target is not None else None
        except (TypeError, ValueError):
            self._json(400, {"error": "target: нужно число"})
            return
        if target is not None and target not in ids:
            self._json(400, {"error": "target должен быть среди ids"})
            return

        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, size, name FROM face_cluster WHERE id IN (" + marks + ")",
                ids).fetchall()
            if len(rows) != len(ids):
                self._json(404, {"error": "кластер не найден"})
                return
            by_id = {r["id"]: r for r in rows}
            if target is None:
                named = [r for r in rows if (r["name"] or "").strip()]
                pool = named or rows
                target = max(pool, key=lambda r: r["size"] or 0)["id"]

            # Целевой без имени, а у кого-то имя есть — берём имя, иначе
            # при слиянии «безымянный + Ксюша» человек потерял бы имя.
            t_name = (by_id[target]["name"] or "").strip()
            if not t_name:
                named = [r for r in rows if (r["name"] or "").strip()]
                if named:
                    best = max(named, key=lambda r: r["size"] or 0)
                    conn.execute("UPDATE face_cluster SET name = ? WHERE id = ?",
                                 (best["name"], target))

            # Birthdays travel the same way: the merged clusters are deleted,
            # so a date left on one of them would be lost forever.
            t_birth = conn.execute("SELECT birth FROM face_cluster WHERE id = ?",
                                   (target,)).fetchone()[0]
            if not (t_birth or "").strip():
                for r in rows:
                    if r["id"] == target:
                        continue
                    src_birth = conn.execute(
                        "SELECT birth FROM face_cluster WHERE id = ?",
                        (r["id"],)).fetchone()[0]
                    if (src_birth or "").strip():
                        conn.execute(
                            "UPDATE face_cluster SET birth = ? WHERE id = ?",
                            (src_birth, target))
                        break

            srcs = [i for i in ids if i != target]
            smarks = ",".join("?" * len(srcs))

            # Лица: фото, уже привязанные к целевому, не дублируем — иначе
            # счётчик размера и выдачи по имени начнут врать.
            have = {r[0] for r in conn.execute(
                "SELECT photo_id FROM face_member WHERE cluster_id = ?", (target,))}
            if have:
                conn.executemany(
                    "DELETE FROM face_member WHERE cluster_id IN (" + smarks +
                    ") AND photo_id = ?",
                    [tuple(srcs) + (pid,) for pid in have])
            conn.execute(
                "UPDATE face_member SET cluster_id = ? WHERE cluster_id IN (" + smarks + ")",
                [target] + srcs)

            # Псевдонимы переезжают вместе с лицами, иначе поиск по имени
            # молча перестанет их находить.
            for src in srcs:
                conn.execute("UPDATE OR IGNORE face_alias SET cluster_id = ?"
                             " WHERE cluster_id = ?", (target, src))
                conn.execute("DELETE FROM face_alias WHERE cluster_id = ?", (src,))

            size = conn.execute("SELECT COUNT(*) FROM face_member WHERE cluster_id = ?",
                                (target,)).fetchone()[0]
            conn.execute("UPDATE face_cluster SET size = ? WHERE id = ?", (size, target))
            conn.executemany("DELETE FROM face_cluster WHERE id = ?", [(i,) for i in srcs])
            rebuild_name_forms(conn, target)
            conn.commit()
            name = conn.execute("SELECT name FROM face_cluster WHERE id = ?",
                                (target,)).fetchone()[0]
        self._json(200, {"ok": True, "id": target, "size": size,
                         "name": name or "", "merged": len(srcs)})

    def _kin_for(self, conn, user_id):
        """Родня пользователя: термин → имя кластера."""
        out = []
        for r in conn.execute(
                "SELECT term, cluster_id FROM user_kin WHERE user_id = ?"
                " ORDER BY term", (user_id,)):
            row = conn.execute("SELECT name, birth FROM face_cluster WHERE id = ?",
                               (r["cluster_id"],)).fetchone()
            out.append({"term": r["term"], "cluster_id": r["cluster_id"],
                        "name": (row["name"] if row and row["name"] else ""),
                        "birth": (row["birth"] if row and row["birth"] else "")})
        return out

    def _set_kin(self, conn, user_id, items):
        """Заменить всю родню пользователя. Невалидные строки молча пропускаем.

        Один человек может приходиться сразу кем-то нескольким («брат, друг»,
        «тёща, тётя»), поэтому термин можно писать через запятую, точку с запятой
        или слэш — каждая часть станет отдельной строкой user_kin.
        """
        conn.execute("DELETE FROM user_kin WHERE user_id = ?", (user_id,))
        seen = set()
        # Что не приняли и почему — вернём в ответе, иначе в редакторе слово
        # просто исчезает и выглядит как «не сохранилось».
        dropped = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            try:
                cid = int(it.get("cluster_id"))
            except (TypeError, ValueError):
                continue
            if conn.execute("SELECT 1 FROM face_cluster WHERE id = ?",
                            (cid,)).fetchone() is None:
                dropped.append(str(it.get("term") or "") + " (человек не найден)")
                continue
            raw = str(it.get("term") or "")
            for piece in re.split(r"\s*[,;/]\s*", raw):
                term = " ".join(piece.split())
                key = fold(term)
                # Одно слово разным людям — законно: два брата, две бабушки.
                # Отбрасываем только точный повтор пары «слово + человек».
                if not key:
                    continue
                if len(key) > 30:
                    dropped.append(term + " (слишком длинно)")
                    continue
                if (key, cid) in seen:
                    continue
                seen.add((key, cid))
                conn.execute(
                    "INSERT OR REPLACE INTO user_kin(user_id, term, term_fold, cluster_id)"
                    " VALUES (?, ?, ?, ?)", (user_id, term, key, cid))
        return dropped

    def _users_out(self, conn):
        """Список учёток с тем, что нужно админке: роли родни, мини-фото и
        признак «на связи»."""
        users = auth.list_users(conn)
        online = auth.online_users(conn)
        avatars = self._user_avatars(conn, users)
        for u in users:
            u["kin"] = self._kin_for(conn, u["id"])
            # Аватар — обложка лица из «Людей» с тем же именем, что в учётке.
            # Не нашли человека — клиент нарисует кружок с инициалами.
            u["avatar"] = avatars.get(u["id"])
            u["online"] = u["id"] in online
        return users

    def _user_avatars(self, conn, users):
        """Учётка → мини-фото человека. Имя в учётке и имя в «Людях» — одно
        слово, поэтому связь не храним, а ищем по имени, фамилии и псевдонимам.

        Сначала пробуем полное совпадение («Владимир Алешков»), потом отдельные
        слова: «Галина» находит человека «Галина Николаевна», фамилия — того,
        у кого она записана в имени.
        """
        exact, words = self._cluster_maps(conn)
        out = {}
        for u in users:
            cid = self._match_cluster(exact, words, u)
            if cid:
                out[u["id"]] = "/api/face/cover/%d" % cid
        return out

    def _cluster_maps(self, conn):
        """Имена «Людей» → id кластера: точные строки и отдельные слова.

        Крупные кластеры первыми: при равном имени берём того, у кого больше фото.
        """
        exact, words = {}, {}

        def add_exact(text, cid):
            key = fold2(text)
            if key and key not in exact:
                exact[key] = cid

        def add_words(text, cid):
            for word in fold2(text).split():
                if len(word) >= 3 and word not in words:
                    words[word] = cid

        for r in conn.execute(
                "SELECT id, name FROM face_cluster"
                " WHERE name IS NOT NULL AND name != '' ORDER BY size DESC"):
            add_exact(r["name"], r["id"])
            add_words(r["name"], r["id"])
        for a in conn.execute("SELECT cluster_id, alias FROM face_alias"):
            add_exact(a["alias"], a["cluster_id"])
            add_words(a["alias"], a["cluster_id"])
        return exact, words

    def _match_cluster(self, exact, words, u):
        """Кластер лица для учётки: сначала полное имя, потом отдельные слова.

        Связи «учётка ↔ человек» в базе нет и не нужно: имя в учётке и имя
        человека — одно слово. Полные варианты точнее одного слова, поэтому
        сначала «Владимир Алешков», потом «Владимир».
        """
        full = (u.get("full_name") or "").strip()
        first = (u.get("first_name") or "").strip()
        last = (u.get("last_name") or "").strip()
        wholes = [x for x in (full,
                              (first + " " + last).strip(),
                              (last + " " + first).strip()) if x]
        for cand in wholes:
            cid = exact.get(fold2(cand))
            if cid:
                return cid
        for cand in (first, last):
            if not cand:
                continue
            key = fold2(cand)
            cid = exact.get(key) or words.get(key)
            if cid:
                return cid
        return None

    def _person_cluster_id(self, conn, user):
        """Человек из «Людей», который соответствует учётке. None — не нашли."""
        exact, words = self._cluster_maps(conn)
        return self._match_cluster(exact, words, user)

    def _admin_users(self, path, self_user):
        data = self._read_json() or {}
        action = data.get("action") or ""
        # Живут только в ветке create, но читаются после try — объявляем заранее,
        # иначе «delete» падал с NameError и рвал соединение.
        generated = ""
        created_username = ""
        dropped = []
        with db() as conn:
            try:
                if action == "create":
                    # Пароль на руки не выдаём: генерируем сами и показываем
                    # админу один раз. Типографский пароль — тоже временный.
                    pwd = (data.get("password") or "").strip()
                    if not pwd:
                        pwd = auth.gen_password()
                        generated = pwd
                    user = auth.create_user(conn, data.get("username"),
                                            pwd,
                                            bool(data.get("is_admin")),
                                            bool(data.get("albums_only")),
                                            data.get("full_name") or "",
                                            must_change=True,
                                            first_name=data.get("first_name") or "",
                                            last_name=data.get("last_name") or "",
                                            birth=data.get("birth") or "",
                                            can_hide=bool(data.get("can_hide")),
                                            can_delete=bool(data.get("can_delete")))
                    roots = [r for r in (data.get("roots") or [])
                             if valid_root_path(r)]
                    auth.set_roots(conn, user["id"], roots)
                    # Личный каталог создаётся вместе с учёткой: `<корень>/<логин>`
                    # (загрузчик кладёт файлы в его подпапку `phone`). В нём
                    # человек сам скрывает и удаляет свои файлы, а без корня он
                    # не увидел бы даже их.
                    try:
                        base = uploads._base_dir(user) or ""
                        if base:
                            personal = os.path.dirname(base.rstrip("/")) or base
                            os.makedirs(base, exist_ok=True)
                            if personal not in roots:
                                auth.add_root(conn, user["id"], personal)
                    except OSError:
                        pass
                    if data.get("phone_upload") is not None:
                        auth.update_user(conn, user["id"],
                                         phone_upload=bool(data.get("phone_upload")))
                    deny = [r for r in (data.get("deny") or [])
                            if valid_root_path(r)]
                    auth.set_deny(conn, user["id"], deny)
                    if data.get("search_mode"):
                        auth.update_user(conn, user["id"],
                                         search_mode=data.get("search_mode"))
                    if data.get("kin") is not None:
                        self._set_kin(conn, user["id"], data.get("kin"))
                    created_username = user["username"]
                elif action == "update":
                    uid = int(data.get("id") or 0)
                    target = auth.get_user(conn, uid)
                    if not target:
                        raise ValueError("Пользователь не найден")
                    if uid == self_user["id"] and data.get("is_admin") is False:
                        raise ValueError("Нельзя снять админа с самого себя")
                    pwd = data.get("password") or None
                    albums_only = data.get("albums_only")
                    if uid == self_user["id"] and albums_only:
                        raise ValueError("Себе «только альбомы» включить нельзя")
                    auth.update_user(conn, uid, password=pwd,
                                     username=data.get("username"),
                                     is_admin=data.get("is_admin"),
                                     disabled=data.get("disabled"),
                                     search_mode=data.get("search_mode"),
                                     albums_only=albums_only,
                                     full_name=data.get("full_name"),
                                     first_name=data.get("first_name"),
                                     last_name=data.get("last_name"),
                                     birth=data.get("birth"),
                                     phone_upload=data.get("phone_upload"),
                                     phone_quota=data.get("phone_quota"),
                                     can_hide=data.get("can_hide"),
                                     can_delete=data.get("can_delete"))
                    if data.get("roots") is not None:
                        roots = [r for r in (data.get("roots") or [])
                                 if valid_root_path(r)]
                        auth.set_roots(conn, uid, roots)
                    if data.get("deny") is not None:
                        deny = [r for r in (data.get("deny") or [])
                                if valid_root_path(r)]
                        auth.set_deny(conn, uid, deny)
                    if data.get("kin") is not None:
                        dropped = self._set_kin(conn, uid, data.get("kin"))
                elif action == "delete":
                    uid = int(data.get("id") or 0)
                    if uid == self_user["id"]:
                        raise ValueError("Нельзя удалить самого себя")
                    auth.delete_user(conn, uid)
                elif action == "logout_all":
                    uid = int(data.get("id") or 0)
                    conn.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
                    conn.commit()
                else:
                    raise ValueError("Неизвестное действие")
                users = self._users_out(conn)
            except (ValueError, sqlite3.Error) as exc:
                self._json(400, {"error": str(exc)})
                return
        out = {"users": users, "all_roots": ROOTS}
        if dropped:
            # Роли, которые не легли: пусть админка скажет об этом прямо.
            out["kin_dropped"] = dropped
        if generated:
            # Один раз и только в ответе на создание: пароль нужен, чтобы
            # передать его человеку. В списке пользователей его нет.
            out["created_password"] = generated
            out["created_username"] = created_username
        self._json(200, out)

    # ---- implementations
    def _total(self, user=None):
        clause, params = access_sql(user)
        if clause is None:
            return 0
        with db() as conn:
            return conn.execute("SELECT COUNT(*) FROM photos WHERE " + clause,
                                params).fetchone()[0]

    def _stats(self, user):
        clause, params = access_sql(user)
        if clause is None:
            return {"photos": 0, "bytes": 0, "human_bytes": human_size(0),
                    "roots": [], "cache_bytes": dir_size(CACHE_DIR),
                    "scan": dict(SCAN)}
        with db() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(size),0) AS bytes FROM photos"
                " WHERE " + clause, params
            ).fetchone()
            roots = conn.execute(
                "SELECT root, COUNT(*) AS n FROM photos WHERE " + clause +
                " GROUP BY root ORDER BY n DESC", params
            ).fetchall()
        return {
            "photos": row["n"],
            "bytes": row["bytes"],
            "human_bytes": human_size(row["bytes"]),
            "roots": [{"root": r["root"], "count": r["n"]} for r in roots],
            "cache_bytes": dir_size(CACHE_DIR),
            "scan": dict(SCAN),
        }

    def _folders(self, parent, user):
        parent = parent or ""
        roots = folder_roots(user)
        if not roots:
            return {"parent": parent, "folders": []}
        if parent:
            real = safe_path(parent)
            if not real or not os.path.isdir(real) or not allowed_path(real, user):
                return {"parent": parent, "folders": []}
        else:
            real = ""
        now = time.time()
        cache_key = (user["id"], parent)
        cached = FOLDER_CACHE["data"].get(cache_key)
        if cached is not None and now - FOLDER_CACHE["ts"] < 60:
            return cached
        bases = [real] if real else roots
        entries = []
        for base in bases:
            try:
                subs = sorted(d for d in os.listdir(base)
                              if os.path.isdir(os.path.join(base, d))
                              and d not in SKIP_DIRS and not d.startswith("."))
            except OSError:
                subs = []
            with db() as conn:
                for name in subs:
                    full = os.path.join(base, name)
                    if denied_path(os.path.realpath(full), user):
                        continue
                    pattern = like_prefix(full) + "/%"
                    sql = "SELECT COUNT(*) FROM photos WHERE path LIKE ? ESCAPE '\\'"
                    cnt_params = [pattern]
                    doc, docparams = doc_sql()
                    if doc:
                        sql += " AND " + doc
                        cnt_params += docparams
                    cnt = conn.execute(sql, cnt_params).fetchone()[0]
                    if cnt:
                        entries.append({"name": name, "path": full, "count": cnt})
        result = {"parent": parent, "folders": entries}
        FOLDER_CACHE["data"][cache_key] = result
        FOLDER_CACHE["ts"] = now
        return result

    def _folders_find(self, q, user):
        """Папки по имени, на любой глубине под корнями пользователя.

        Возвращаем только непустые (в них есть фото) и только те, куда
        человеку действительно можно: `denied_path` проверяется как везде.
        """
        roots = folder_roots(user)
        if not roots:
            return {"q": q, "folders": []}
        needle = q.lower()
        now = time.time()
        cache_key = (user["id"], "find:" + needle)
        cached = FOLDER_CACHE["data"].get(cache_key)
        if cached is not None and now - FOLDER_CACHE["ts"] < 60:
            return cached
        found = []
        for root in roots:
            base = os.path.realpath(root)
            if not os.path.isdir(base):
                continue
            for cur, dirs, _files in os.walk(base):
                # мусор и скрытое не обходим вовсе
                dirs[:] = [d for d in dirs
                           if d not in SKIP_DIRS and not d.startswith(".")
                           and not denied_path(os.path.realpath(os.path.join(cur, d)), user)]
                if cur == base:
                    continue
                name = os.path.basename(cur)
                if needle not in name.lower():
                    continue
                found.append((cur, name))
                if len(found) >= 200:
                    break
            if len(found) >= 200:
                break
        out = []
        doc, docparams = doc_sql()
        with db() as conn:
            for full, name in found:
                sql = "SELECT COUNT(*) FROM photos WHERE path LIKE ? ESCAPE '\\'"
                prm = [like_prefix(full) + "/%"]
                if doc:
                    sql += " AND " + doc
                    prm += docparams
                cnt = conn.execute(sql, prm).fetchone()[0]
                if not cnt:
                    continue
                rel = full
                for root in roots:
                    rb = os.path.realpath(root).rstrip("/")
                    if full == rb or full.startswith(rb + "/"):
                        rel = full[len(rb):].lstrip("/") or name
                        break
                out.append({"name": name, "path": full, "count": cnt, "rel": rel})
        out.sort(key=lambda f: (-f["count"], f["rel"].lower()))
        result = {"q": q, "folders": out}
        FOLDER_CACHE["data"][cache_key] = result
        FOLDER_CACHE["ts"] = now
        return result

    def _valbums(self, user):
        """Виртуальные альбомы, которые человеку видно.

        Админ видит все. Остальные — общие (owner_id IS NULL), свои и те, к которым
        выдан доступ. Кладём сразу обложку и счётчик, чтобы клиенту хватило одного
        запроса на весь список.
        """
        with db() as conn:
            hid = {r[0] for r in conn.execute(
                "SELECT album_id FROM album_hidden WHERE user_id = ?", (user["id"],))}
            if user["is_admin"]:
                rows = conn.execute(
                    "SELECT * FROM albums ORDER BY title COLLATE NOCASE").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM albums WHERE owner_id IS NULL OR owner_id = ?"
                    " OR visible_all = 1"
                    " OR id IN (SELECT album_id FROM album_access WHERE user_id = ?)"
                    " ORDER BY title COLLATE NOCASE",
                    (user["id"], user["id"])).fetchall()
            out = []
            for r in rows:
                cnt = conn.execute(
                    "SELECT COUNT(*) FROM album_photos WHERE album_id = ?",
                    (r["id"],)).fetchone()[0]
                cover = conn.execute(
                    "SELECT p.id, p.path FROM album_photos ap"
                    " JOIN photos p ON p.id = ap.photo_id"
                    " WHERE ap.album_id = ?"
                    " ORDER BY COALESCE(p.taken, p.mtime) DESC LIMIT 1",
                    (r["id"],)).fetchone()
                item = {
                    "id": r["id"],
                    "title": r["title"],
                    "count": cnt,
                    "owner_id": r["owner_id"],
                    "shared": r["owner_id"] is None,
                    "can_edit": user["is_admin"] or r["owner_id"] == user["id"],
                    # Открыт всем. Личный альбом владелец может открыть сам,
                    # общий (owner_id IS NULL) и так виден всем.
                    "visible_all": bool(r["visible_all"]),
                    "can_share": r["owner_id"] is not None and (
                        user["is_admin"] or r["owner_id"] == user["id"]),
                    "cover_id": cover["id"] if cover else None,
                    "cover": self._thumb_url(cover["path"]) if cover else None,
                    # Свой альбом спрятать нельзя: он и есть «мои подборки».
                    # Чужой — можно, и он уезжает в отдельный список, чтобы
                    # человек всегда мог вернуть его из настроек.
                    "mine": r["owner_id"] == user["id"],
                    "can_hide": r["owner_id"] != user["id"],
                    "hidden_by_me": r["id"] in hid,
                }
                # Кому уже выдан доступ — нужно только админу: он один правит
                # чужие права, и лишний запрос на каждого пользователя ему
                # дешевле отдать одним пакетом вместе со списком альбомов.
                if user["is_admin"]:
                    item["user_ids"] = [x[0] for x in conn.execute(
                        "SELECT user_id FROM album_access WHERE album_id = ?"
                        " ORDER BY user_id", (r["id"],))]
                out.append(item)
        # Спрятанные не пропадают из ответа совсем: клиенту они нужны для
        # списка «вернуть» в настройках. В полке показываем только visible.
        visible = [a for a in out if not a["hidden_by_me"]]
        hidden = [a for a in out if a["hidden_by_me"]]
        return {"albums": visible, "items": visible, "hidden": hidden}

    def _album_title_taken(self, user, title, exclude_id=None):
        """Занято ли имя — среди всего, что человеку видно.

        Сравниваем в Python: SQLite lower() не знает кириллицу. `exclude_id`
        нужен при переименовании: альбом не должен конфликтовать сам с собой.
        """
        key = title.strip().casefold()
        with db() as conn:
            if user["is_admin"]:
                rows = conn.execute("SELECT id, title FROM albums").fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, title FROM albums WHERE owner_id IS NULL"
                    " OR owner_id = ?"
                    " OR visible_all = 1"
                    " OR id IN (SELECT album_id FROM album_access WHERE user_id = ?)",
                    (user["id"], user["id"])).fetchall()
        for r in rows:
            if exclude_id is not None and r["id"] == exclude_id:
                continue
            if (r["title"] or "").strip().casefold() == key:
                return r
        return None

    def _valbum_title(self, data):
        title = (data.get("title") or "").strip()
        if not (1 <= len(title) <= 60):
            return None
        return title

    def _valbums_create(self, user):
        """Создать альбом. {'title': str, 'shared': bool} — общий только для админа."""
        data = self._read_json() or {}
        title = self._valbum_title(data)
        if title is None:
            self._json(400, {"error": "название: от 1 до 60 символов"})
            return
        shared = bool(data.get("shared")) and user["is_admin"]
        owner = None if shared else user["id"]
        # Имя должно быть уникальным среди всего, что человеку видно:
        # общие альбомы + свои + выданные (иначе у него в полке две «Рыбки»
        # и не понять, где что). Админ видит всё — проверяем против всех.
        # Сравниваем в Python: SQLite lower() не знает кириллицу.
        key = title.strip().casefold()
        with db() as conn:
            if user["is_admin"]:
                rows = conn.execute("SELECT id, title FROM albums").fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, title FROM albums WHERE owner_id IS NULL"
                    " OR owner_id = ?"
                    " OR visible_all = 1"
                    " OR id IN (SELECT album_id FROM album_access WHERE user_id = ?)",
                    (user["id"], user["id"])).fetchall()
        for r in rows:
            if (r["title"] or "").strip().casefold() == key:
                self._json(400, {"error": "альбом «%s» уже есть — введите другое имя"
                                          % r["title"],
                                 "code": "duplicate", "album_id": r["id"]})
                return
        with db() as conn:
            cur = conn.execute(
                "INSERT INTO albums (title, owner_id, created_ts) VALUES (?,?,?)",
                (title, owner, time.time()))
            conn.commit()
            vid = cur.lastrowid
        self._json(200, {"ok": True, "album": next(
            (a for a in self._valbums(user)["albums"] if a["id"] == vid), None)})

    def _valbum_ids(self, data):
        ids, err = parse_ids(data)
        if err:
            return None, err
        if not ids:
            return None, "пустой список ids"
        return ids, None

    def _valbums_rename(self, user):
        """Переименовать альбом. {'id': N, 'title': str} — только свой (или админ)."""
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id альбома"})
            return
        title = self._valbum_title(data)
        if title is None:
            self._json(400, {"error": "название: от 1 до 60 символов"})
            return
        with db() as conn:
            row = conn.execute("SELECT owner_id, title FROM albums WHERE id = ?",
                               (vid,)).fetchone()
        if row is None:
            self._json(404, {"error": "альбом не найден"})
            return
        if not (user["is_admin"] or row["owner_id"] == user["id"]):
            self._json(403, {"error": "это не ваш альбом"})
            return
        clash = self._album_title_taken(user, title, exclude_id=vid)
        if clash is not None:
            self._json(400, {"error": "альбом «%s» уже есть — введите другое имя" % clash["title"],
                             "code": "duplicate", "album_id": clash["id"]})
            return
        if (row["title"] or "") == title:
            self._json(200, {"ok": True, "id": vid, "title": title})
            return
        with db() as conn:
            conn.execute("UPDATE albums SET title = ? WHERE id = ?", (title, vid))
            conn.commit()
        drop_caches()
        self._json(200, {"ok": True, "id": vid, "title": title})

    def _valbums_add(self, user):
        """Добавить выделенные файлы в альбом. {'id': N, 'ids': [...]}."""
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id альбома"})
            return
        ids, err = self._valbum_ids(data)
        if err:
            self._json(400, {"error": err})
            return
        with db() as conn:
            if not valbum_can_edit(user, vid, conn):
                self._json(403, {"error": "этот альбом вам не принадлежит"})
                return
            # добавлять можно только то, что человек реально видит
            vis, vparams = access_sql(user)
            if vis is None:
                self._json(403, {"error": "нет доступа к этим файлам"})
                return
            marks = ",".join("?" * len(ids))
            allowed = {r[0] for r in conn.execute(
                "SELECT id FROM photos WHERE id IN (" + marks + ") AND " + vis,
                list(ids) + list(vparams))}
            added, skipped = 0, 0
            now = time.time()
            for pid in ids:
                if pid not in allowed:
                    skipped += 1
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO album_photos (album_id, photo_id, ts)"
                    " VALUES (?,?,?)", (vid, pid, now))
                added += cur.rowcount
            conn.commit()
        self._json(200, {"ok": True, "added": added, "skipped": skipped})

    def _valbums_remove(self, user):
        """Убрать файлы из альбома. Сами файлы остаются на месте."""
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id альбома"})
            return
        ids, err = self._valbum_ids(data)
        if err:
            self._json(400, {"error": err})
            return
        with db() as conn:
            if not valbum_can_edit(user, vid, conn):
                self._json(403, {"error": "этот альбом вам не принадлежит"})
                return
            marks = ",".join("?" * len(ids))
            cur = conn.execute(
                "DELETE FROM album_photos WHERE album_id = ? AND photo_id IN ("
                + marks + ")", [vid] + list(ids))
            conn.commit()
        self._json(200, {"ok": True, "removed": cur.rowcount})

    def _valbums_delete(self, user):
        """Удалить альбом целиком. Фотографии на диске не трогаем."""
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id альбома"})
            return
        with db() as conn:
            if not valbum_can_edit(user, vid, conn):
                self._json(403, {"error": "этот альбом вам не принадлежит"})
                return
            conn.execute("DELETE FROM album_photos WHERE album_id = ?", (vid,))
            conn.execute("DELETE FROM album_access WHERE album_id = ?", (vid,))
            # след «из какого события собран» не должен пережить сам альбом:
            # иначе копятся сироты, и по ним не понять, что уже предложено
            conn.execute("DELETE FROM album_events WHERE album_id = ?", (vid,))
            conn.execute("DELETE FROM albums WHERE id = ?", (vid,))
            conn.commit()
        self._json(200, {"ok": True, "id": vid})

    def _valbums_share(self, user):
        """Открыть свой альбом всем или снова закрыть. {'id': N, 'on': bool}."""
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id альбома"})
            return
        on = data.get("on")
        on = True if on is None else bool(on)
        with db() as conn:
            row = conn.execute("SELECT owner_id FROM albums WHERE id = ?",
                               (vid,)).fetchone()
            if row is None:
                self._json(404, {"error": "альбом не найден"})
                return
            if row["owner_id"] is None:
                # Общий альбом и так виден всем — флаг ему не нужен.
                self._json(400, {"error": "общий альбом виден всем и без флага"})
                return
            if not (user["is_admin"] or row["owner_id"] == user["id"]):
                self._json(403, {"error": "это не ваш альбом"})
                return
            conn.execute("UPDATE albums SET visible_all = ? WHERE id = ?",
                         (1 if on else 0, vid))
            conn.commit()
        self._json(200, {"ok": True, "id": vid, "visible_all": on})

    def _valbums_hide(self, user):
        """Спрятать чужой альбом у себя или вернуть. {'id': N, 'on': bool}.

        Скрытие личное и обратимое: строка живёт в album_hidden, сам альбом и
        права не трогаются. Свой альбом прятать нечего — он и есть «мои».
        """
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id альбома"})
            return
        on = data.get("on")
        on = True if on is None else bool(on)
        with db() as conn:
            row = conn.execute("SELECT owner_id FROM albums WHERE id = ?",
                               (vid,)).fetchone()
            if row is None:
                self._json(404, {"error": "альбом не найден"})
                return
            if row["owner_id"] == user["id"]:
                self._json(400, {"error": "свой альбом скрывать не нужно"})
                return
            # Видеть альбом человек должен иначе скрывать нечего (и нельзя
            # спрятать то, чего не видно, — это была бы утечка чужого id).
            vis = (row["owner_id"] is None)
            if not vis:
                chk = conn.execute(
                    "SELECT 1 FROM albums WHERE id = ? AND (visible_all = 1"
                    " OR id IN (SELECT album_id FROM album_access WHERE user_id = ?))",
                    (vid, user["id"])).fetchone()
                vis = chk is not None
            if not vis and not user["is_admin"]:
                self._json(403, {"error": "этот альбом вам не показывается"})
                return
            if on:
                conn.execute(
                    "INSERT OR IGNORE INTO album_hidden (user_id, album_id, ts)"
                    " VALUES (?,?,?)", (user["id"], vid, time.time()))
            else:
                conn.execute(
                    "DELETE FROM album_hidden WHERE user_id = ? AND album_id = ?",
                    (user["id"], vid))
            conn.commit()
        self._json(200, {"ok": True, "id": vid, "hidden": on})

    def _valbums_access(self, user):
        """Выдать или отозвать доступ к альбому. {'id': N, 'user_id': N, 'on': bool}."""
        data = self._read_json() or {}
        try:
            vid = int(data.get("id"))
            uid = int(data.get("user_id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужны id альбома и user_id"})
            return
        on = data.get("on")
        on = True if on is None else bool(on)
        with db() as conn:
            if conn.execute("SELECT 1 FROM albums WHERE id = ?", (vid,)).fetchone() is None:
                self._json(404, {"error": "альбом не найден"})
                return
            if conn.execute("SELECT 1 FROM users WHERE id = ?", (uid,)).fetchone() is None:
                self._json(404, {"error": "пользователь не найден"})
                return
            if on:
                conn.execute(
                    "INSERT OR IGNORE INTO album_access (album_id, user_id, ts)"
                    " VALUES (?,?,?)", (vid, uid, time.time()))
            else:
                conn.execute(
                    "DELETE FROM album_access WHERE album_id = ? AND user_id = ?",
                    (vid, uid))
            conn.commit()
            who = [r[0] for r in conn.execute(
                "SELECT u.id FROM album_access a JOIN users u ON u.id = a.user_id"
                " WHERE a.album_id = ? ORDER BY u.username COLLATE NOCASE", (vid,))]
        self._json(200, {"ok": True, "id": vid, "user_ids": who})

    def _albums(self, user):
        """Альбомы = верхние папки (у нас их нет как отдельной сущности).

        Клиенту нужен плоский список с обложкой. Обложка — первое фото
        из папки по дате съёмки.
        """
        # Список альбомов — та же верхняя папка и та же обложка. Считаем его
        # раз в минуту на человека: раньше каждый заход «домой» заново
        # перебирал 30 папок с сортировкой по всем 29 тысячам строк, и кнопка
        # «домик» думала по две секунды, а под нагрузкой — по двадцать.
        now = time.time()
        cached = ALBUMS_CACHE["data"].get(user["id"])
        if cached is not None and now - ALBUMS_CACHE["ts"] < 60:
            return cached
        top = self._folders("", user)
        out = []
        vis, vparams = access_sql(user)
        if vis is None:
            return {"albums": []}
        doc, docparams = doc_sql()
        # Папки из _folders уже прошли права и корни, поэтому в запросе обложки
        # хватает самого пути и вычеркнутых подпапок: длинная цепочка OR по
        # корням не давала индексу шанса и превращала поиск обложки в скан.
        deny_parts, deny_params = [], []
        for d in user_deny(user):
            dr = os.path.realpath(d)
            deny_parts.append("path LIKE ? ESCAPE '\\'")
            deny_params.append(like_prefix(dr) + "/%")
        with db() as conn:
            for f in top.get("folders", []):
                # Пустая папка — сразу мимо: сортировка по индексу дат идёт от
                # самых новых снимков и, не найдя ни одного, проходит все 29 тысяч
                # строк. Именно на пустых папках список альбомов и висел.
                if not f.get("count"):
                    continue
                real = f["path"]
                sql = ("SELECT id, path, name, size, w, h, COALESCE(taken, mtime) AS ts"
                       " FROM photos WHERE path LIKE ? ESCAPE '\\'")
                prm = [like_prefix(real) + "/%"]
                if deny_parts:
                    sql += " AND NOT (" + " OR ".join(deny_parts) + ")"
                    prm += deny_params
                if doc:
                    sql += " AND " + doc
                    prm += docparams
                sql += " ORDER BY COALESCE(taken, mtime) DESC LIMIT 1"
                row = conn.execute(sql, prm).fetchone()
                if not row:
                    continue
                out.append({
                    "id": real,
                    "title": f["name"],
                    "name": f["name"],
                    "count": f["count"],
                    "count_photos": f["count"],
                    "path": real,
                    "cover": self._thumb_url(row["path"]),
                    "cover_id": row["id"],
                })
        out.sort(key=lambda a: a["title"].lower())
        result = {"albums": out, "items": out}
        ALBUMS_CACHE["data"][user["id"]] = result
        ALBUMS_CACHE["ts"] = now
        return result

        # ------------------------------------------------------- семантика ---
    def _search_alive(self):
        """Быстрая проверка сервиса с кэшем на 30 с: не дёргаем его на каждый запрос."""
        if not SEARCH_URL:
            return False
        now = time.time()
        if SEARCH_HEALTH["ok"] is not None and now - SEARCH_HEALTH["ts"] < SEARCH_HEALTH_TTL:
            return SEARCH_HEALTH["ok"]
        ok = False
        try:
            with urllib.request.urlopen(SEARCH_URL + "/health", timeout=6) as r:
                ok = r.status == 200
        except Exception:
            ok = False
        SEARCH_HEALTH["ok"] = ok
        SEARCH_HEALTH["ts"] = now
        return ok

    def _filters(self, query, user):
        """Общие фильтры: права + документы + папка + поиск. (where, params) или (None, None)."""
        # «Скрытые» — отдельная галочка воронки: там нужны ВСЕ скрытые файлы,
        # включая спрятанные автоматикой. Обычная лента наоборот вычитает их,
        # поэтому права считаем по-разному: с исключением документов и без.
        want_hidden = (query.get("hidden", [""])[0] or "").strip().lower() \
            in ("1", "true", "yes")
        # ?scope=all — пункт «Всё»: вообще всё, включая спрятанное руками
        # и моделями. Нужен рядом с «Фото и видео» (оно намеренно без скрытого).
        # Обычному пользователю такой режим не выдаём: scope игнорируется.
        scope_all = (query.get("scope", [""])[0] or "").strip().lower() == "all" \
            and (user["is_admin"] or can_hide(user))
        allowed_hidden = False
        if want_hidden:
            if user["is_admin"] or can_hide(user):
                allowed_hidden = True
            else:
                with db() as conn:
                    allowed_hidden = "hidden" in funnel_kinds(conn)
        if allowed_hidden or scope_all:
            vis, vparams = visible_sql(user)
        else:
            vis, vparams = access_sql(user)
        if vis is None:
            return None, None
        where, params = [vis], list(vparams)
        dir_filter = query.get("dir", [""])[0]
        if dir_filter:
            real = safe_path(dir_filter)
            if not real or not allowed_path(real, user):
                return None, None
            where.append("path LIKE ? ESCAPE '\\'")
            params.append(like_prefix(real) + "/%")
        # ?kind=video — только видео, ?kind=photo — только снимки, пусто — всё
        kind = (query.get("kind", [""])[0] or "").strip()
        if kind in ("photo", "video"):
            where.append("kind = ?")
            params.append(kind)
        # ?valbum=N — содержимое виртуального альбома
        valbum = (query.get("valbum", [""])[0] or "").strip()
        if valbum:
            try:
                vid = int(valbum)
            except ValueError:
                return None, None
            with db() as conn:
                if not valbum_can_view(user, vid, conn):
                    return None, None
            where.append("id IN (SELECT photo_id FROM album_photos WHERE album_id = ?)")
            params.append(vid)
        # ?cluster=1,2 — только фото этих людей. Служебный параметр: его
        # ставит разбор запроса («день рождения Вовы» → cluster=3).
        cluster = (query.get("cluster", [""])[0] or "").strip()
        if cluster:
            cids = [int(c) for c in cluster.split(",") if c.strip().isdigit()]
            if cids:
                where.append("id IN (SELECT photo_id FROM face_member"
                             " WHERE cluster_id IN (" + ",".join("?" * len(cids)) + "))")
                params.extend(cids)
        # ?mmdd=05-14 — только снимки этого календарного дня (месяц-день).
        # Так работает «день рождения мамы»: дата берётся из карточки человека.
        # ?day=MM-DD — «в этот день»: одно и то же число в прошлые годы.
        # Тот же SQL, что у mmdd (его ставит разбор «дня рождения»), но это
        # отдельный параметр: клиенты присылают его из полки воспоминаний.
        day_only = (query.get("day", [""])[0] or "").strip()
        mmdd = day_only or (query.get("mmdd", [""])[0] or "").strip()
        if mmdd:
            days = [d for d in mmdd.split(",") if len(d) == 5]
            if days:
                where.append(
                    "strftime('%m-%d', COALESCE(taken, mtime), 'unixepoch', "
                    + self._tz_mod(query) + ") IN (" + ",".join("?" * len(days)) + ")")
                params.extend(days)
        # ?mmonly=01 — весь этот месяц во всех годах. Нужен «дню рождения
        # мамы»: смысл праздника ищем только в её месяце, а не по всей библиотеке.
        mmonly = (query.get("mmonly", [""])[0] or "").strip()
        if mmonly:
            mons = [int(m) for m in mmonly.split(",")
                    if m.strip().isdigit() and 1 <= int(m) <= 12]
            if mons:
                where.append(
                    "CAST(strftime('%m', COALESCE(taken, mtime), 'unixepoch', "
                    + self._tz_mod(query) + ") AS INTEGER) IN ("
                    + ",".join("?" * len(mons)) + ")")
                params.extend(mons)
        # ?fav=1 — только личное избранное (и фото, и видео)
        if (query.get("fav", [""])[0] or "").strip().lower() in ("1", "true", "yes"):
            where.append("id IN (SELECT photo_id FROM favorites WHERE user_id = ?)")
            params.append(user["id"])
        # ?place= — всё из этого места. Тап по городу в подписи раньше
        # превращался в текстовый поиск и подмешивал смысловые совпадения
        # из других городов; тут фильтр точный, по названию места.
        plc = (query.get("place", [""])[0] or "").strip()
        if plc:
            where.append("place_fold = ?")
            params.append(fold(plc))
        # ?notes=1 — только файлы с заметками (пункт воронки «С заметками»).
        if (query.get("notes", [""])[0] or "").strip().lower() in ("1", "true", "yes"):
            where.append("id IN (SELECT photo_id FROM photo_notes)")
        # ?hidden=1 — только скрытые. Пункт «Скрытые» в воронке — отдельная
        # галочка, а не «показывать всё». Раньше у админа без этой галочки
        # фильтра не было вовсе, и скрытые лезли в обычную ленту (дефект 27.12).
        if allowed_hidden:
            # и спрятанное вручную, и спрятанное моделями документов/мусора:
            # иначе админ видел счётчик «скрыто 1700», а в воронке — единицы
            auto, aparams = hide_cond()
            where.append("(hidden = 1 OR " + auto + ")")
            params.extend(aparams)
        elif scope_all:
            # «Всё» — не вычитаем ни ручное скрытие, ни автоскрытие моделей
            pass
        else:
            # скрытые файлы не видит никто, кроме админа: он же должен их вернуть
            where.append("hidden = 0")
        text = (query.get("q", [""])[0] or "").strip()
        if text and not query.get("sem"):
            # Ищем одновременно по имени файла и по имени человека на фото.
            # «Вова» найдёт и «Вова.jpg», и все снимки, где отмечен человек Вова.
            needle = fold(text)
            if needle:
                pat = "%" + like_prefix(needle) + "%"
                # Третье условие — место съёмки: «Омск», «Адлер» находят
                # снимки оттуда, даже если в имени файла города нет вовсе.
                nsql, nparams = notes_match_sql(text)
                where.append(
                    "(name_fold LIKE ? ESCAPE '\\' OR place_fold LIKE ? ESCAPE '\\'"
                    " OR id IN ("
                    "SELECT fm.photo_id FROM face_member fm"
                    " JOIN face_alias fa ON fa.cluster_id = fm.cluster_id"
                    " WHERE fa.alias_fold LIKE ? ESCAPE '\\')"
                    + (" OR " + nsql if nsql else "") + ")")
                params.append(pat)
                params.append(pat)
                params.append(pat)
                params.extend(nparams)
        return where, params

    def _tz_mod(self, query):
        """Часовой пояс браузера как модификатор SQLite.

        Контейнер живёт в UTC, а фото человек смотрит в своём поясе. Без этого
        снимок от 31.12.2019 22:16 UTC показывается как 01.01.2020, но попадает
        в фильтр «2019» — дата в подписи и дата в фильтре расходятся.
        Клиент присылает смещение в минутах от UTC (getTimezoneOffset с обратным
        знаком). Если не прислал — ведём себя как раньше, по локальному времени.
        """
        raw = (query.get("tz", [""])[0] or "").strip().lstrip("+")
        try:
            minutes = int(raw)
        except (TypeError, ValueError):
            return "'localtime'"
        if abs(minutes) > 18 * 60:
            return "'localtime'"
        return "'%+d minutes'" % minutes

    def _year_month_filters(self, where, params, query, with_month=True):
        """Добавляет фильтр по году (и опционально месяцу) из EXIF/mtime."""
        ts = "COALESCE(taken, mtime)"
        tz = self._tz_mod(query)
        year = (query.get("year", [""])[0] or "").strip()
        month = (query.get("month", [""])[0] or "").strip()
        if year.isdigit():
            where.append("CAST(strftime('%Y', " + ts +
                         ", 'unixepoch', " + tz + ") AS INTEGER) = ?")
            params.append(int(year))
            if with_month and month.isdigit() and 1 <= int(month) <= 12:
                where.append("CAST(strftime('%m', " + ts +
                             ", 'unixepoch', " + tz + ") AS INTEGER) = ?")
                params.append(int(month))
        return where, params

    def _classify(self, conn, text):
        """Имя человека из настроек или описание кадра — различаем сами.

        Пользователь не должен выбирать режим вручную. Если строка совпала с
        именем, которое он сам присвоил лицу, — это человек; всё остальное
        считаем описанием и отдаём смысловому поиску.

        Три ступени, от надёжной к рискованной:
          1. Вся строка = имя («Вова», «Полина»).
          2. Начало имени от трёх букв («Влад» → «Владимир»). С двух букв
             нельзя: «в», «на», «по» стали бы людьми.
          3. Имя стоит отдельным словом внутри фразы («Вова на море»).
             Тогда ищем именно этого человека.
        """
        needle = fold(text)
        if not needle:
            return {"kind": "text"}
        row = conn.execute("SELECT alias_fold FROM face_alias"
                           " WHERE alias_fold = ? LIMIT 1", (needle,)).fetchone()
        if row is not None:
            return {"kind": "person", "alias": row[0]}
        if len(needle) >= 3:
            row = conn.execute(
                "SELECT alias_fold FROM face_alias"
                " WHERE alias_fold LIKE ? ESCAPE '\\' LIMIT 1",
                (like_prefix(needle) + "%",)).fetchone()
            if row is not None:
                return {"kind": "person", "alias": row[0]}
        # имя внутри фразы: проверяем каждое слово отдельно
        for word in text.replace(",", " ").split():
            part = fold(word)
            if len(part) < 3:
                continue
            row = conn.execute("SELECT alias_fold FROM face_alias"
                               " WHERE alias_fold = ? LIMIT 1", (part,)).fetchone()
            if row is not None:
                return {"kind": "person", "alias": row[0]}
        return {"kind": "text"}

    def _ask_places(self, conn):
        """Названия мест из архива — по ним узнаём город в свободной фразе."""
        now = time.time()
        if ASK_PLACES["list"] and now - ASK_PLACES["ts"] < ASK_PLACES_TTL:
            return ASK_PLACES["list"]
        rows = conn.execute(
            "SELECT DISTINCT place FROM photos"
            " WHERE place IS NOT NULL AND place <> '' LIMIT 4000").fetchall()
        out = []
        for r in rows:
            name = (r["place"] or "").strip()
            key = fold(name)
            if len(key) >= 4:
                out.append((key, name))
        # длинные раньше: «Нижний Новгород» должен победить «Новгород»
        out.sort(key=lambda x: -len(x[0]))
        ASK_PLACES["list"] = out
        ASK_PLACES["ts"] = now
        return out

    def _ask_extract(self, conn, text):
        """Год, месяцы, сезон и город из фразы. Возвращает остаток текста.

        Ничего не гадаем: год — только четыре цифры, город — только из тех,
        что реально есть в архиве. Всё найденное вырезаем из строки описания,
        иначе смысловой поиск начнёт искать «2019» по картинкам.
        """
        words = text.replace(",", " ").split()
        drop = [False] * len(words)
        years = []
        months = []
        place = ""

        # 1) год
        for i, w in enumerate(words):
            m = ASK_YEAR_RE.search(w)
            if m:
                years.append(int(m.group(1)))
                drop[i] = True
        years = sorted(set(years))
        year = years[0] if len(years) == 1 else None

        # 2) «в этом году», «в прошлом году», «позапрошлом»
        lowered = [fold(w) for w in words]
        for i, w in enumerate(lowered):
            if w in ("этом", "этот") and i + 1 < len(lowered) \
                    and lowered[i + 1] in ("году", "год"):
                years = [int(time.strftime("%Y", time.gmtime()))]
                year = years[0]
                drop[i] = drop[i + 1] = True
            elif w in ("прошлом", "прошлый") and i + 1 < len(lowered) \
                    and lowered[i + 1] in ("году", "год"):
                year = int(time.strftime("%Y", time.gmtime())) - 1
                years = [year]
                drop[i] = drop[i + 1] = True
            elif w in ("позапрошлом", "позапрошлый") and i + 1 < len(lowered) \
                    and lowered[i + 1] in ("году", "год"):
                year = int(time.strftime("%Y", time.gmtime())) - 2
                years = [year]
                drop[i] = drop[i + 1] = True

        # 2б) «прошлым летом», «этим летом», «прошлой зимой»
        for i, w in enumerate(lowered):
            if i + 1 >= len(lowered):
                continue
            nxt = lowered[i + 1]
            if nxt not in ASK_SEASONS:
                continue
            if w in ("прошлым", "прошлой", "прошлую", "прошлого"):
                # сезон тянется через Новый год: «прошлой зимой» в январе —
                # это зима начавшегося года, а не прошлого. Поэтому просто
                # берём предыдущий год от текущего сезона.
                year = int(time.strftime("%Y", time.gmtime()))
                if nxt in ("зима", "зиму", "зимой", "зимы", "зимние"):
                    if int(time.strftime("%m", time.gmtime())) >= 12:
                        year = year - 1
                else:
                    year = year - 1 if nxt not in ("весна", "весной",
                                                   "весну", "весны") \
                        and int(time.strftime("%m", time.gmtime())) < 6 \
                        else year - 1
                years = [year]
                drop[i] = True
            elif w in ("этим", "этой", "эту", "этого"):
                year = int(time.strftime("%Y", time.gmtime()))
                years = [year]
                drop[i] = True

        # 3) сезон и месяцы
        for i, w in enumerate(lowered):
            if w in ASK_SEASONS:
                months.extend(ASK_SEASONS[w])
                drop[i] = True
            elif w in ASK_MONTHS:
                months.append(ASK_MONTHS[w])
                drop[i] = True
        months = sorted(set(months))

        # 4) город: ищем самую длинную фразу из подряд идущих слов
        keys = [fold(w) for w in words]
        best = None
        for key, name in self._ask_places(conn):
            parts = key.split()
            n = len(parts)
            for i in range(len(keys) - n + 1):
                if keys[i:i + n] == parts and not any(drop[i:i + n]):
                    if best is None or n > best[0]:
                        best = (n, i, name)
                    break
        if best:
            n, i, name = best
            place = name
            for j in range(i, i + n):
                drop[j] = True

        rest = " ".join(w for k, w in enumerate(words)
                        if not drop[k] and fold(w) not in ASK_NOISE)
        return {"years": years, "year": year, "months": months,
                "place": place, "rest": rest}

    def _parse_query(self, conn, text, user):
        """Разбирает строку на человека и описание.

        «День рождения Вовы» → человек Вова, описание «день рождения».
        «Мама на море» → человек по личной родне того, кто смотрит.

        Порядок предпочтений: длинное совпадение важнее короткого
        («баба ната» целиком, а не «ната»), личный термин важнее
        общего псевдонима. Кластеров может быть несколько: одинаковое имя
        у двух людей — не повод выбирать за человека, вернём обоих.
        """
        words = [w for w in text.replace(",", " ").split() if w]
        if not words:
            return {"clusters": [], "rest": text}
        # формы личных терминов: мама → мамы, маме, мамин…
        kin = {}
        kin_term = {}
        for row in conn.execute(
                "SELECT term, cluster_id FROM user_kin WHERE user_id = ?",
                (user["id"],)):
            for form in name_forms(row["term"]):
                # список, а не одно значение: «брат» может быть закреплён
                # за двумя людьми, и в поиске нужны оба
                ids = kin.setdefault(form, [])
                if row["cluster_id"] not in ids:
                    ids.append(row["cluster_id"])
                # канонический термин для ответа («фото брата», а не «братом»)
                kin_term.setdefault(form, row["term"])
        best = None
        total = len(words)
        for size in (3, 2, 1):
            for i in range(total - size + 1):
                span = " ".join(words[i:i + size])
                key = fold2(span)
                if len(key) < 3:
                    continue
                hit = kin.get(key)
                if hit:
                    cand = (size, 1, -i, hit, kin_term.get(key, span), "kin")
                else:
                    rows = conn.execute(
                        "SELECT DISTINCT cluster_id FROM name_form"
                        " WHERE form_fold = ?", (key,)).fetchall()
                    if not rows and size >= 2:
                        # Порядок слов человек не помнит: «Юра Селюнин» — тот же
                        # человек, что «Селюнин Юра». Точное совпадение всё равно
                        # важнее (ранг 0 против -1), но набор слов — тоже имя.
                        hits = self._name_set_clusters(
                            conn, [fold2(w) for w in words[i:i + size]])
                        if hits:
                            cand = (size, -1, -i, hits, span, "name")
                            if best is None or cand[:3] > best[:3]:
                                best = cand
                        continue
                    if not rows:
                        continue
                    cand = (size, 0, -i, [r["cluster_id"] for r in rows],
                            span, "name")
                if best is None or cand[:3] > best[:3]:
                    best = cand
        if best is None:
            # Родственный термин, который ни за кем не закреплён: «папа» в
            # запросе есть, а в user_kin его нет. Без этого смысловой поиск
            # выдавал за день рождения чужие праздники за все годы (27.12).
            unbound = ""
            for w in words:
                k = fold2(w)
                if k in KIN_INDEX:
                    unbound = w
                    break
            # остаток без служебных слов и без слов повода: по нему клиент
            # поймёт, какое имя не нашлось
            rest_words = [w for w in words if fold(w) not in QUERY_NOISE]
            rest_wo_birth = [w for w in rest_words
                             if fold2(w) not in BIRTH_WORDS]
            return {"clusters": [], "rest": " ".join(rest_wo_birth),
                    "rest_full": " ".join(rest_words),
                    "birthday": is_birthday_query(words),
                    "kin_unbound": unbound}
        size, _, neg_i, clusters, label, kind = best
        i = -neg_i
        key_words = [fold2(w) for w in words[i:i + size]]
        if kind == "name":
            clusters = self._rank_clusters(conn, clusters, key, key_words)
            # показываем каноническое имя кластера, а не падеж из запроса
            names = []
            for cid in clusters[:4]:
                row = conn.execute("SELECT name FROM face_cluster WHERE id = ?",
                                   (cid,)).fetchone()
                if row and row["name"] and row["name"] not in names:
                    names.append(row["name"])
            if names:
                label = " / ".join(names)
        rest_words = [w for j, w in enumerate(words)
                      if not (i <= j < i + size)]
        rest_words = [w for w in rest_words if fold(w) not in QUERY_NOISE]
        rest_full = " ".join(rest_words)
        birthday = is_birthday_query(words)
        rest_wo_birth = [w for w in rest_words if fold2(w) not in BIRTH_WORDS]
        return {"clusters": clusters, "person": label, "kind": kind,
                "rest": " ".join(rest_wo_birth), "rest_full": rest_full,
                "birthday": bool(birthday)}

    def _name_set_clusters(self, conn, keys):
        """Кластеры, в псевдониме которых есть все эти слова (в любом порядке).

        Нужно для «Юра Селюнин»: в базе человек записан как «Селюнин Юра», а
        целиком такая строка после fold2 — «селюнинюра», и точного совпадения
        с записью в другом порядке не будет.
        """
        keys = {k for k in keys if len(k) >= 3}
        if len(keys) < 2:
            return []
        out = []
        for r in conn.execute("SELECT cluster_id, alias FROM face_alias"):
            have = {fold2(w) for w in re.split(r"[\s\-—]+", (r["alias"] or "").strip()) if w}
            if keys <= have and r["cluster_id"] not in out:
                out.append(r["cluster_id"])
        return out

    def _rank_clusters(self, conn, clusters, key, key_words=None):
        """Порядок людей в выдаче: первым — тот, у кого записано только имя.

        «Юра» — это папа, «Селюнин Юра» — друг. Оба должны найтись (одно имя
        у двух людей — не повод выбирать за человека), но первым идёт человек
        без фамилии: раз фамилию не пишут, это кто-то свой (30.12).

        Дальше по убыванию точности:
          0 — псевдоним из одного слова, ровно как в запросе («Юра»);
          1 — полное имя совпало целиком («Селюнин Юра»);
          2 — совпало имя внутри полного («Юра» в «Селюнин Юра»);
          3 — совпала фамилия («Селюнин» в «Селюнин Юра»).
        """
        wanted = {k for k in (key_words or [key]) if k}

        def rank(cid):
            best = 9
            rows = conn.execute(
                "SELECT alias FROM face_alias WHERE cluster_id = ?", (cid,)).fetchall()
            for r in rows:
                alias = r["alias"] or ""
                words = [w for w in re.split(r"[\s\-—]+", alias.strip()) if w]
                folded = [fold2(w) for w in words]
                if len(words) == 1 and folded[0] == key:
                    best = min(best, 0)
                elif len(words) > 1 and set(folded) == wanted:
                    # все слова запроса — это и есть имя этого человека
                    best = min(best, 1)
                elif len(words) > 1 and key in folded:
                    # имя стоит последним словом («Селюнин Юра») — оно важнее
                    # фамилии: по имени ищут чаще
                    best = min(best, 2 if folded[-1] == key else 3)
            return best

        return sorted(clusters, key=lambda cid: (rank(cid), cid))

    @staticmethod
    @staticmethod
    def _birth_sem(parsed):
        """Чем искать сами праздники, если точной даты нет.

        «день рождения мамы» → «день рождения» (слова даты в rest уже вырезаны).
        Если человек добавил описание («день рождения мамы на даче») — берём его
        целиком: тогда ищем дачу среди её праздников.
        """
        rest_words = [w for w in (parsed.get("rest") or "").split() if w]
        if rest_words:
            return " ".join(rest_words)
        return "день рождения"

    def _sem_hits(self, text, k):
        """Запрос к сервису смыслового поиска. (order, scores, meta) или ошибка."""
        body = {"q": text, "k": k, "offset": 0}
        try:
            req = urllib.request.Request(
                SEARCH_URL + "/search",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=SEARCH_TIMEOUT) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            SEARCH_HEALTH["ok"] = False
            SEARCH_HEALTH["ts"] = time.time()
            return None, None, {"error": "сервис поиска недоступен: %s" % type(e).__name__}
        hits = payload.get("results") or []
        scores = {int(h["photo_id"]): h.get("score", 0.0) for h in hits}
        # Сырая близость нужна клиенту, чтобы отсечь «нет похожего»:
        # нормализованный score всегда даёт кому-то 100 %.
        cos = {int(h["photo_id"]): h.get("cos") for h in hits}
        meta = {"top1": payload.get("top1"), "ms": payload.get("ms"),
                "cos": cos}
        return [int(h["photo_id"]) for h in hits], scores, meta

    def _similar_hits(self, photo_id, k):
        """Похожие на фото: запрос к сервису с вектором этого кадра."""
        body = {"id": int(photo_id), "k": k, "offset": 0}
        try:
            req = urllib.request.Request(
                SEARCH_URL + "/similar",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=SEARCH_TIMEOUT) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            return None, None, {"error": "сервис поиска недоступен: %s" % type(e).__name__}
        hits = payload.get("results") or []
        scores = {int(h["photo_id"]): h.get("score", 0.0) for h in hits}
        cos = {int(h["photo_id"]): h.get("cos") for h in hits}
        meta = {"top1": payload.get("top1"), "ms": payload.get("ms"), "cos": cos}
        return [int(h["photo_id"]) for h in hits], scores, meta

    def _similar(self, query, user):
        """Похожие на это фото: близость к его собственному вектору.

        Права те же, что у ленты: соседи берутся только из видимого человеку.
        Скрытое исключаем — «похожие» не должны вытаскивать спрятанное.
        """
        try:
            pid = int(query.get("id", ["0"])[0] or 0)
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            pid, limit, offset = 0, 120, 0
        out = {"total": 0, "limit": limit, "offset": offset,
               "items": [], "photos": [], "mode": "similar", "semantic": False}
        if pid <= 0:
            return out
        vis, vparams = access_sql(user)
        if vis is None:
            return out
        with db() as conn:
            src = conn.execute(
                "SELECT id, name FROM photos WHERE id = ? AND " + vis,
                [pid] + vparams).fetchone()
        if src is None:
            return out
        out["source"] = {"id": src["id"], "name": src["name"]}
        if not SEARCH_URL or not self._search_alive():
            return out
        order, scores, meta = self._similar_hits(pid, SEARCH_MAX_K)
        if order is None:
            out["error"] = (meta or {}).get("error") or "сервис поиска недоступен"
            return out
        out["semantic"] = True
        if not order:
            return out
        marks = ",".join("?" * len(order))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE hidden = 0 AND " + vis +
                " AND id IN (" + marks + ")", vparams + order).fetchall()
        by_id = {r["id"]: r for r in rows}
        ranked = [by_id[i] for i in order if i in by_id]
        total = len(ranked)
        page = ranked[offset:offset + limit]
        # лица одним запросом на страницу, как в ленте
        fc = self._face_counts([r["id"] for r in page])
        ns = self._note_snippets([r["id"] for r in page])
        items = []
        for r in page:
            it = self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
            # похожесть и сырая близость: по cos клиент понимает, есть ли вообще соседи
            it["score"] = scores.get(r["id"], 0.0)
            it["cos"] = (meta.get("cos") or {}).get(r["id"])
            items.append(it)
        out["total"] = total
        out["items"] = items
        out["photos"] = items
        out["truncated"] = len(order) >= SEARCH_MAX_K
        return out

    def _note_hit_rows(self, query, user, text, skip, limit=200):
        """Снимки, в заметке которых есть слова запроса.

        Заметка — это то, что человек написал сам. Имя в запросе не значит,
        что человек отмечен на самих снимках: «Юра + Ира» может жить только
        в заметке, а лица на фото так и остались неназванными. Поэтому поиск
        по человеку не должен терять совпадения по заметкам.
        """
        nsql, nparams = notes_match_sql(text)
        if not nsql:
            return []
        q = {k: list(v) for k, v in query.items()}
        q["q"] = [""]
        # фильтр по человеку снимаем: заметка принадлежит снимку, а не лицу
        q.pop("cluster", None)
        where, params = self._filters(q, user)
        if where is None:
            return []
        where, params = self._year_month_filters(where, params, query)
        sql = ("SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
               " place, COALESCE(taken, mtime) AS ts FROM photos WHERE "
               + " AND ".join(where) + " AND " + nsql +
               " ORDER BY COALESCE(taken, mtime) DESC LIMIT ?")
        with db() as conn:
            rows = conn.execute(sql, params + nparams + [limit]).fetchall()
        return [r for r in rows if r["id"] not in skip]

    def _with_note_hits(self, query, user, out, text):
        """Дописать к выдаче по человеку фото, чьи заметки содержат слова."""
        if out.get("mode") not in ("person", "person_semantic", "birthday_person"):
            return out
        items = out.get("items") or []
        have = {d.get("id") for d in items}
        rows = self._note_hit_rows(query, user, text, have)
        if not rows:
            return out
        # заметки идут после фото человека: он всё-таки главное в запросе
        fc = self._face_counts([r["id"] for r in rows])
        ns = self._note_snippets([r["id"] for r in rows], text)
        added = [self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
                 for r in rows]
        out["items"] = items + added
        out["photos"] = out["items"]
        out["total"] = (out.get("total") or 0) + len(added)
        out["notes_added"] = len(added)
        out["truncated"] = True
        return out

    def _adaptive_search(self, query, user):
        """«Спроси у архива»: разбираем фразу на фильтры и ищем.

        Год и город из текста подставляем в обычные параметры (year, mmonly,
        place), остаток фразы отдаём тому же адаптивному поиску, что и раньше.
        Ответ получает поле ask — по нему клиент рисует «Понял так: …».
        """
        ask = None
        q = {k: list(v) for k, v in query.items()}
        text = (query.get("q", [""])[0] or "").strip()
        if fold(text):
            with db() as conn:
                ask = self._ask_extract(conn, text)
            if ask["years"]:
                q["year"] = [str(ask["years"][0])]
            if ask["months"]:
                q["mmonly"] = [",".join("%d" % m for m in ask["months"])]
            if ask["place"]:
                q["place"] = [ask["place"]]
            if ask["rest"] != text:
                q["q"] = [ask["rest"]]
        out = self._adaptive_search_inner(q, user)
        if ask and isinstance(out, dict):
            rest = out.get("rest")
            if rest is None:
                rest = ask["rest"]
            out["ask"] = {
                "years": ask["years"], "months": ask["months"],
                "place": ask["place"], "rest": rest,
                "person": out.get("person") or "",
            }
        return out

    def _adaptive_search_inner(self, query, user):
        """Одно поле поиска: сам решает, человек это или описание кадра.

        Клиент не выбирает режим — только шлёт текст. Порядок такой:
          1. В строке есть имя (в любом падеже) или личный термин родни
             («мама») → берём фото этого человека.
          2. Если остались слова описания — сужаем по смыслу внутри его фото
             («день рождения Вовы»). Не нашлось ничего — показываем все
             фото человека и говорим, что описание не совпало.
          3. Иначе — обычный смысловой поиск плюс файловые совпадения.
        """
        text = (query.get("q", [""])[0] or "").strip()
        if not fold(text):
            return self._photos(query, user)
        with db() as conn:
            parsed = self._parse_query(conn, text, user)
        clusters = parsed.get("clusters") or []
        if not clusters and parsed.get("birthday") and parsed.get("rest") \
                and any(w[:1].isupper() for w in parsed["rest"].split()):
            # «день рождения Пети», а Пети в «Людях» нет: не выдаём чужие
            # праздники, а прямо говорим, что человека не нашлось (27.12).
            # Человеком считаем только слово с большой буквы: «день рождения
            # друзей» или «… на даче» — это описание, и оно идёт в смысл.
            return {
                "enabled": True, "semantic": self._search_alive(),
                "mode": "birthday_noface",
                "total": 0, "items": [], "photos": [],
                "not_found": parsed["rest"],
                "birthday": True, "person": "", "person_kind": "",
                "clusters": [], "rest": parsed["rest"],
                "limit": 120, "offset": 0,
            }
        if not clusters:
            if parsed.get("kin_unbound"):
                # Термин родни ни за кем не закреплён — говорим прямо, а не
                # показываем чужие праздники со всей базы.
                return {
                    "enabled": True, "semantic": self._search_alive(),
                    "mode": ("birthday_unbound" if parsed.get("birthday")
                             else "kin_unbound"),
                    "total": 0, "items": [], "photos": [],
                    "kin_term": parsed["kin_unbound"],
                    "birthday": bool(parsed.get("birthday")),
                    "person": "", "person_kind": "kin", "clusters": [],
                    "rest": text, "limit": 120, "offset": 0,
                }
            return self._merged_search(query, user, fold(text))
        q2 = {k: list(v) for k, v in query.items()}
        q2["q"] = [""]
        q2["cluster"] = [",".join(str(c) for c in clusters)]
        rest = (parsed.get("rest") or "").strip()
        # «День рождения мамы»: если у человека записана дата рождения,
        # ищем снимки этого календарного дня. Год не важен — 14 мая любого года.
        days = []
        if parsed.get("birthday"):
            with db() as conn:
                for cid in clusters:
                    r = conn.execute("SELECT birth FROM face_cluster WHERE id = ?",
                                     (cid,)).fetchone()
                    if r and r["birth"]:
                        days.append(r["birth"][-5:])
            days = sorted(set(days))
        # Смысл, которым ищем сами праздники: «день рождения» (или слова
        # описания, если человек их добавил). Нужен, когда точной даты нет
        # или в этот день человека не нашли.
        sem_birth = self._birth_sem(parsed)
        if parsed.get("birthday") and clusters:
            # «День рождения мамы» — сразу оба направления, не цепочка попыток.
            out = self._birthday_search(query, user, parsed, clusters, days,
                                        rest, sem_birth)
        elif not fold(rest):
            out = self._photos(q2, user)
            out["mode"] = "person"
        else:
            out = self._merged_search(q2, user, fold(rest), sem_text=rest)
            out["mode"] = "person_semantic"
            if not out.get("total"):
                # описание не нашлось — не оставляем человека с пустым экраном
                out = self._photos(q2, user)
                out["mode"] = "person"
                out["narrow_missed"] = rest
        out["birthday"] = bool(parsed.get("birthday"))
        out["person"] = parsed.get("person") or ""
        out["person_kind"] = parsed.get("kind") or ""
        out["clusters"] = clusters
        out["rest"] = rest
        # «Юра + Ира» может быть не только человеком, но и заметкой на снимке
        return self._with_note_hits(query, user, out, text)

    @staticmethod
    def _birth_window(days, span=7):
        """Дни рождения плюс неделя после: «23 января» → 23.01 … 30.01.

        Год не важен (ищем во всех годах), поэтому считаем от високосного
        2000-го: так 29 февраля не выпадает. Переход через конец месяца и
        через новый год получается сам собой.
        """
        out = set()
        for d in days:
            try:
                base = datetime(2000, int(d[:2]), int(d[3:5]))
            except ValueError:
                continue
            for i in range(span + 1):
                out.add((base + timedelta(days=i)).strftime("%m-%d"))
        return sorted(out)

    def _birthday_search(self, query, user, parsed, clusters, days, rest, sem_birth):
        """«День рождения мамы»: сначала рамка по дате, потом «похоже на праздник».

        Так попросил Вова 27.12: ограничить поиск окном «дата … +неделя» у
        человека, а уже среди найденного поднимать наверх то, что похоже на
        праздник. Смысл здесь НЕ расширяет выдачу — он только сортирует, что
        показать первым. Рамку задаёт дата.

        Ступени (берётся первая непустая):
          1) window — фото человека в окне «день рождения … +7 дней», все годы;
          2) day    — если его лица в окне нет: снимки окна вообще (лицо могло
                      не распознаться, а вечеринка на них есть);
          3) month  — если окно пустое: его фото за весь месяц рождения;
          4) нет ничего — все фото человека, mode=person, birth_missed.
        """
        base = {k: list(v) for k, v in query.items()}
        base["q"] = [""]
        base["cluster"] = [",".join(str(c) for c in clusters)]
        base["limit"] = [str(SEARCH_MAX_K)]
        base["offset"] = ["0"]

        win = self._birth_window(days)
        months = sorted({d[:2] for d in win if len(d) == 5})

        def with_extra(extra, drop_cluster=False):
            q = {k: list(v) for k, v in base.items()}
            if drop_cluster:
                q.pop("cluster", None)
            for k, v in extra.items():
                q[k] = v
            return self._photos(q, user)

        # Смысловая близость к «дню рождения» нужна всем ступеням: где точная
        # дата — она только сортирует, где рамка широкая — ещё и фильтрует.
        sem_text = rest or sem_birth
        alive = self._search_alive()
        cos = {}
        if alive and fold(sem_text):
            _ids, _scores, meta = self._sem_hits(sem_text, SEARCH_MAX_K)
            cos = (meta or {}).get("cos") or {}

        def ranked(part):
            """Список фото с cos; похожее на праздник идёт первым."""
            arr = []
            for it in part.get("items") or []:
                it["cos"] = cos.get(it.get("id"))
                arr.append(it)
            arr.sort(key=lambda d: (0, -(d.get("cos") or 0))
                     if d.get("cos") is not None else (1, 0))
            return arr

        # 1) человек в окне «дата … +неделя»: дата точная, ничего не режем
        exact_total = 0
        scope, filtered = "wide", False
        items = []
        if win:
            part = with_extra({"mmdd": [",".join(win)]})
            exact_total = part.get("total") or 0
            if exact_total:
                scope, items = "window", ranked(part)
        # 2) окно пустое — его фото за весь месяц рождения. Здесь смысл уже
        # фильтрует: если есть похожие на праздник, показываем только их.
        if not items and months:
            part = with_extra({"mmonly": [",".join(months)]})
            arr = ranked(part)
            likes = [d for d in arr if d.get("cos") is not None]
            if likes:
                scope, items, filtered = "month", likes, True
            elif arr:
                scope, items = "month", arr
        # 3) и в месяце пусто — снимки самих этих дней без лица: только те,
        # что похожи на праздник (иначе это чужие случайные кадры).
        if not items and win:
            part = with_extra({"mmdd": [",".join(win)]}, drop_cluster=True)
            likes = [d for d in ranked(part) if d.get("cos") is not None]
            if likes:
                scope, items, filtered = "day", likes, True
        # 4) даты в карточке нет — его фото, похожие на праздник
        if not items and not win:
            part = with_extra({})
            arr = ranked(part)
            likes = [d for d in arr if d.get("cos") is not None]
            if likes:
                scope, items, filtered = "wide", likes, True
            elif arr:
                scope, items = "wide", arr

        # Смысловая близость к «дню рождения» — для порядка, не для фильтра.
        similar = sum(1 for d in items if d.get("cos") is not None)

        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0

        page = items[offset:offset + limit]
        out = {
            "enabled": True, "semantic": alive, "truncated": False,
            "mode": "birthday_person",
            "total": len(items), "items": page, "photos": page,
            "limit": limit, "offset": offset,
            "birthdays": days,
            "birth_days": win,
            "birth_window": max(len(win) - len(days), 0),
            "birth_exact": exact_total,
            "birth_similar": similar,
            "birth_scope": scope,
            "birth_filtered": 1 if filtered else 0,
            "birth_sem": sem_text,
            "birth_months": months,
        }
        if not items:
            fb = {k: list(v) for k, v in query.items()}
            fb["q"] = [""]
            fb["cluster"] = base["cluster"]
            out = self._photos(fb, user)
            out["mode"] = "person"
            out["birth_missed"] = True
            out["birthdays"] = days
            out["birth_sem"] = sem_text
        return out

    def _merged_search(self, query, user, needle, sem_text=None):
        """Описание кадра: смысл + совпадения по названию файла в одном списке.

        Важно: фильтр по тексту сюда НЕ передаём. Иначе база оставит только
        файлы с этим словом в названии, а смысловые находки, у которых в имени
        ничего похожего нет, вылетят из выдачи. Поэтому берём только права,
        папку и дату, а текст обрабатываем отдельно.

        Порядок: сначала файлы, где слово в начале названия, потом прочие
        файловые совпадения, потом смысловые по убыванию близости.
        """
        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0

        # копия без q — _filters не должен добавлять условие по названию
        base_q = dict(query)
        base_q["q"] = [""]
        where, params = self._filters(base_q, user)
        if where is None:
            return {"total": 0, "photos": [], "mode": "semantic"}
        where, params = self._year_month_filters(where, params, query)
        base_where = " AND ".join(where)

        # 1) совпадения по имени файла, сильные — вперёд
        pat = "%" + like_prefix(needle) + "%"
        head = like_prefix(needle) + "%"
        # Место съёмки ищем наравне с именем файла: «Адлер» — это и папка
        # «Адлер 2017», и город в EXIF. Порядок: имя файла с начала, имя файла,
        # место съёмки — так точное совпадение названия остаётся выше.
        sql = ("SELECT id FROM photos WHERE " + base_where +
               " AND (name_fold LIKE ? ESCAPE '\\' OR place_fold LIKE ? ESCAPE '\\')"
               " ORDER BY CASE WHEN name_fold LIKE ? ESCAPE '\\' THEN 0"
               " WHEN name_fold LIKE ? ESCAPE '\\' THEN 1 ELSE 2 END,"
               " COALESCE(taken, mtime) DESC LIMIT ?")
        with db() as conn:
            file_ids = [r[0] for r in conn.execute(
                sql, params + [pat, pat, head, pat, SEARCH_MAX_K])]

        # 1б) заметки: свой текст, свои слова. Стоят после имён файлов (точное
        # совпадение названия всё-таки сильнее) и перед смысловыми: человек,
        # который сам написал «вкусняшки», ждёт эту фотографию выше соседей
        # по вектору.
        nsql, nparams = notes_match_sql(needle)
        note_ids = []
        if nsql:
            with db() as conn:
                note_ids = [r[0] for r in conn.execute(
                    "SELECT id FROM photos WHERE " + base_where + " AND " + nsql +
                    " ORDER BY COALESCE(taken, mtime) DESC LIMIT ?",
                    params + nparams + [SEARCH_MAX_K])]

        # 2) смысловые
        # 2) смысловые. В составном запросе текст описания приходит отдельно:
        # в query["q"] лежит пустая строка, а в name_fold ищется по rest.
        if sem_text is None:
            sem_text = (query.get("q", [""])[0] or "").strip()
        alive = self._search_alive()
        sem_ids, scores, meta = [], {}, {}
        if alive and fold(sem_text):
            sem_ids, scores, meta = self._sem_hits(sem_text, SEARCH_MAX_K)

        seen, pool = set(), []
        for pid in file_ids + note_ids + (sem_ids or []):
            if pid not in seen:
                seen.add(pid)
                pool.append(pid)

        if not pool:
            meta.pop("cos", None)
            return {"enabled": True, "semantic": alive, "mode": "semantic",
                    "total": 0, "items": [], "photos": [], **meta}

        # 3) одним запросом достаём только видимые фото из пула
        marks = ",".join("?" * len(pool))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE " + base_where +
                " AND id IN (" + marks + ")", params + pool).fetchall()
        by_id = {r["id"]: r for r in rows}
        ranked = [by_id[i] for i in pool if i in by_id]

        # Порядок. По умолчанию в поиске главное — релевантность (порядок
        # пула выше). Но если человек явно выбрал сортировку, уважаем её:
        # иначе иконка порядка в поиске меняет настройку и ничего не делает.
        # taken_desc не сортируем — это и есть «по релевантности» по умолчанию.
        sort = (query.get("sort", [""])[0] or "").strip()
        if sort == "taken_asc":
            ranked.sort(key=lambda r: r["ts"] or 0)
        elif sort == "name_asc":
            ranked.sort(key=lambda r: (r["name"] or "").lower())
        elif sort == "size_desc":
            ranked.sort(key=lambda r: r["size"] or 0, reverse=True)
        total = len(ranked)

        # у смысловой части нет честного «всего» — отдаём флаг усечения
        truncated = (len(file_ids) >= SEARCH_MAX_K or
                     (alive and len(sem_ids) >= SEARCH_MAX_K))
        page = ranked[offset:offset + limit]
        fc = self._face_counts([r["id"] for r in page])
        cos = meta.pop("cos", {}) or {}
        ns = self._note_snippets([r["id"] for r in page], needle)
        items = []
        for r in page:
            d = self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
            d["score"] = scores.get(r["id"], 0.0)
            d["cos"] = cos.get(r["id"])
            items.append(d)
        return {
            "enabled": True, "semantic": alive, "mode": "semantic",
            "truncated": truncated, "ranked": total, "total": total,
            "files": len(file_ids), "notes": len(note_ids),
            "limit": limit, "offset": offset,
            "items": items, "photos": items, **meta,
        }

    def _view_ids(self, query, user):
        """id всей текущей выборки, в том же порядке, что и лента.

        Нужно кнопке «Собрать альбом»: человек уже отобрал место или запрос,
        и хочет альбом ровно из этих снимков, а не выделять 300 плиток руками.
        """
        text = (query.get("q", [""])[0] or "").strip()
        if not text:
            return self._ids_sql(query, user)[:ID_MAX]
        base_q = dict(query)
        base_q["q"] = [""]
        where, params = self._filters(base_q, user)
        if where is None:
            return []
        where, params = self._year_month_filters(where, params, query)
        needle = fold(text)
        pat = "%" + like_prefix(needle) + "%"
        head = like_prefix(needle) + "%"
        sql = ("SELECT id FROM photos WHERE " + " AND ".join(where) +
               " AND (name_fold LIKE ? ESCAPE '\\' OR place_fold LIKE ? ESCAPE '\\')"
               " ORDER BY CASE WHEN name_fold LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END,"
               " COALESCE(taken, mtime) DESC LIMIT ?")
        with db() as conn:
            pool = [r[0] for r in conn.execute(sql, params + [pat, pat, head, ID_MAX])]
        seen = set(pool)
        # заметки идут сразу за именами файлов, как и в выдаче поиска
        nsql, nparams = notes_match_sql(text)
        if nsql:
            with db() as conn:
                for (pid,) in conn.execute(
                        "SELECT id FROM photos WHERE " + " AND ".join(where) +
                        " AND " + nsql + " ORDER BY COALESCE(taken, mtime) DESC"
                        " LIMIT ?", params + nparams + [ID_MAX]):
                    if pid not in seen:
                        seen.add(pid)
                        pool.append(pid)
        if self._search_alive():
            for pid in self._sem_hits(text, ID_MAX)[0] or []:
                if pid not in seen:
                    seen.add(pid)
                    pool.append(pid)
        return pool[:ID_MAX]

    def _ids(self, query, user):
        """GET /api/ids: что именно уйдёт в альбом, если нажать «Собрать»."""
        ids = self._view_ids(query, user)
        return {"ids": ids, "total": len(ids),
                "truncated": len(ids) >= ID_MAX}

    def _ids_sql(self, query, user):
        """Все id под фильтры, без лимита страницы. Для дерева годов."""
        q = dict(query)
        q["q"] = [""]
        where, params = self._filters(q, user)
        if where is None:
            return []
        where, params = self._year_month_filters(where, params, query)
        sql = ("SELECT id FROM photos WHERE " + " AND ".join(where) +
               " ORDER BY COALESCE(taken, mtime) DESC")
        with db() as conn:
            return [r[0] for r in conn.execute(sql, params)]

    def _birth_ids(self, query, user, clusters, days, sem_text):
        """Те же снимки, что отдаёт _birthday_search, но только id.

        Ступени обязаны совпадать с поиском, иначе «найдено 18», а в годах 0.
        """
        win = self._birth_window(days)
        months = sorted({d[:2] for d in win if len(d) == 5})
        cos = {}
        if fold(sem_text) and self._search_alive():
            meta = self._sem_hits(sem_text, SEARCH_MAX_K)[2] or {}
            cos = meta.get("cos") or {}

        def sql_ids(extra, drop_cluster=False):
            q = {k: list(v) for k, v in query.items()}
            q["q"] = [""]
            if drop_cluster:
                q.pop("cluster", None)
            else:
                q["cluster"] = [",".join(str(c) for c in clusters)]
            q.update(extra)
            return self._ids_sql(q, user)

        def likes(ids):
            return [i for i in ids if i in cos]

        if win:
            ids = sql_ids({"mmdd": [",".join(win)]})
            if ids:
                return ids
        if months:
            ids = sql_ids({"mmonly": [",".join(months)]})
            if likes(ids):
                return likes(ids)
            if ids:
                return ids
        if win:
            kept = likes(sql_ids({"mmdd": [",".join(win)]}, drop_cluster=True))
            if kept:
                return kept
        ids = sql_ids({})
        return likes(ids) or ids

    def _search_pool_ids(self, query, user, text):
        """Те же id, что вернёт /api/search по этому тексту: имя файла + смысл.

        Нужно дереву годов: текстовый фильтр `_filters` оставляет только
        совпадения по имени файла, поэтому «найдено 1021», а в годах 87 —
        расхождение, которое Вова заметил 27.12.
        """
        base_q = dict(query)
        base_q["q"] = [""]
        where, params = self._filters(base_q, user)
        if where is None:
            return None
        where, params = self._year_month_filters(where, params, query)
        needle = fold(text)
        file_ids = []
        if needle:
            pat = "%" + like_prefix(needle) + "%"
            head = like_prefix(needle) + "%"
            sql = ("SELECT id FROM photos WHERE " + " AND ".join(where) +
                   " AND name_fold LIKE ? ESCAPE '\\' ORDER BY CASE WHEN"
                   " name_fold LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END,"
                   " COALESCE(taken, mtime) DESC LIMIT ?")
            with db() as conn:
                file_ids = [r[0] for r in conn.execute(
                    sql, params + [pat, head, SEARCH_MAX_K])]
        sem_ids = []
        if needle and self._search_alive():
            sem_ids = self._sem_hits(text, SEARCH_MAX_K)[0] or []
        seen, pool = set(), []
        for pid in file_ids + list(sem_ids):
            if pid not in seen:
                seen.add(pid)
                pool.append(pid)
        return pool

    def _timeline(self, query, user):
        """Дерево год → 12 месяцев со счётчиками (с учётом прaв/папки/поиска)."""
        text = (query.get("q", [""])[0] or "").strip()
        tq = dict(query)
        if text:
            # Текстовый фильтр оставил бы только имена файлов — вместо него
            # подмешиваем весь пул поиска (файл + смысл), иначе счётчики
            # годов врут относительно «найдено N».
            tq["q"] = [""]
        where, params = self._filters(tq, user)
        if where is None:
            return {"years": [], "total": 0}
        where, params = self._year_month_filters(where, params, query, with_month=False)
        if text and fold(text):
            with db() as conn:
                parsed = self._parse_query(conn, text, user)
                clusters = parsed.get("clusters") or []
                days = []
                if clusters and parsed.get("birthday"):
                    for cid in clusters:
                        r = conn.execute(
                            "SELECT birth FROM face_cluster WHERE id = ?",
                            (cid,)).fetchone()
                        if r and r["birth"]:
                            days.append(r["birth"][-5:])
                    days = sorted(set(days))
            rest = (parsed.get("rest") or "").strip()
            if clusters and parsed.get("birthday"):
                # те же ступени, что в выдаче: окно → месяц → дни без лица
                pool = self._birth_ids(query, user, clusters, days,
                                       self._birth_sem(parsed))
            elif clusters and rest:
                # «Вова на даче»: смысл внутри фото человека
                pool = self._search_pool_ids(query, user, rest)
            elif clusters:
                cq = {k: list(v) for k, v in query.items()}
                cq["cluster"] = [",".join(str(c) for c in clusters)]
                pool = self._ids_sql(cq, user)
            elif (parsed.get("birthday") and rest
                  and any(w[:1].isupper() for w in rest.split())):
                # «день рождения Пети», а Пети нет: поиск отвечает «не нашёл»,
                # значит и в годах ничего быть не должно
                return {"years": [], "total": 0}
            else:
                pool = self._search_pool_ids(query, user, text)
            if clusters and rest:
                # пул смысловых id не знает про лицо — сужаем здесь же
                where.append(
                    "id IN (SELECT photo_id FROM face_member WHERE cluster_id IN ("
                    + ",".join("?" * len(clusters)) + "))")
                params.extend(clusters)
            if not pool:
                return {"years": [], "total": 0}
            chunks = [pool[i:i + 400] for i in range(0, len(pool), 400)]
            where.append("(" + " OR ".join(
                "id IN (" + ",".join("?" * len(c)) + ")" for c in chunks) + ")")
            for c in chunks:
                params.extend(c)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        ts = "COALESCE(taken, mtime)"
        tz = self._tz_mod(query)
        sql = ("SELECT CAST(strftime('%Y', " + ts + ", 'unixepoch', " + tz + ") AS INTEGER) AS y,"
               " CAST(strftime('%m', " + ts + ", 'unixepoch', " + tz + ") AS INTEGER) AS m,"
               " COUNT(*) AS n FROM photos" + clause +
               " GROUP BY y, m ORDER BY y DESC, m DESC")
        with db() as conn:
            rows = conn.execute(sql, params).fetchall()
        years = {}
        for r in rows:
            y, m, n = r[0], r[1], r[2]
            if y is None or m is None:
                continue
            ent = years.setdefault(y, {"count": 0, "months": {}})
            ent["count"] += n
            ent["months"][m] = ent["months"].get(m, 0) + n
        out = []
        for y in sorted(years, reverse=True):
            ent = years[y]
            out.append({
                "year": y,
                "count": ent["count"],
                "months": [{"month": mm, "count": ent["months"].get(mm, 0)}
                           for mm in range(1, 13)],
            })
        return {"years": out, "total": sum(e["count"] for e in out)}

    def _kind_counts(self, query, user):
        """Сколько файлов в каждом пункте воронки при текущих фильтрах.

        Зачем: человек должен видеть, что «Фото и видео» — это ровно сумма
        «Фото» + «Видео» без скрытых, а «Скрытые» живут отдельно. Без цифр
        приходится верить на слово, и любой пропавший файл выглядит дефектом.
        """
        base = {k: list(v) for k, v in query.items()}
        for k in ("kind", "hidden", "fav", "notes", "limit", "offset", "sem",
                  "sort", "scope"):
            base.pop(k, None)
        out = {}
        for code in ("all", "visible", "photo", "video", "fav", "notes", "hidden"):
            q = {k: list(v) for k, v in base.items()}
            if code == "all":
                # «Всё» — с тем, что спрятано; «visible» («Фото и видео») — без него
                q["scope"] = ["all"]
            elif code in ("photo", "video"):
                q["kind"] = [code]
            elif code == "fav":
                q["fav"] = ["1"]
            elif code == "notes":
                q["notes"] = ["1"]
            elif code == "hidden":
                # кому «Скрытые» недоступны — у того их и нет, а не «столько же,
                # сколько всего» (фильтр просто игнорируется правами)
                if not (user["is_admin"] or can_hide(user)):
                    with db() as conn:
                        if "hidden" not in funnel_kinds(conn):
                            out["hidden"] = 0
                            continue
                q["hidden"] = ["1"]
            where, params = self._filters(q, user)
            if where is None:
                out[code] = 0
                continue
            where, params = self._year_month_filters(where, params, q)
            clause = (" WHERE " + " AND ".join(where)) if where else ""
            with db() as conn:
                out[code] = conn.execute(
                    "SELECT COUNT(*) FROM photos" + clause, params).fetchone()[0]
        return {"counts": out}

    # ---------------------------------------------------------------- дубликаты
    def _dups_fetch(self, threshold):
        """Сырые группы от сервиса поиска. limit=0 — «все группы одним куском»."""
        if not SEARCH_URL:
            return None, "сервис поиска не настроен (SEARCH_URL)"
        body = {"threshold": threshold, "min_group": 2, "limit": 0}
        try:
            req = urllib.request.Request(
                SEARCH_URL + "/dups",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=SEARCH_TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8")), None
        except Exception as e:  # noqa: BLE001
            return None, "сервис поиска недоступен: %s" % type(e).__name__

    def _duplicates(self, query, user):
        """Группы почти одинаковых фото: копии файлов и кадры одной серии.

        Считает сервис поиска по векторам (косинус выше порога → одна группа).
        Здесь только обогащение: имя, размер, дата, миниатюра и «сколько
        освободится, если оставить по одному». Экран админский: удаление
        необратимо (файл уезжает в корзину), обычному человеку это не показываем.
        """
        try:
            t = float(query.get("t", ["0.999"])[0] or 0.999)
        except ValueError:
            t = 0.999
        t = min(max(t, 0.95), 0.9999)
        try:
            limit = min(int(query.get("limit", ["60"])[0] or 60), 300)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 60, 0

        # auto=1 — «отметить сразу все группы»: экран листает по 40 групп,
        # а лишних фото в библиотеке тысячи, поэтому набор для удаления
        # считает сервер по всему кэшу, а не клиент по загруженной странице.
        want_auto = (query.get("auto", ["0"])[0] or "0") not in ("", "0", "false")
        out = {"ok": True, "threshold": t, "total_groups": 0, "total_photos": 0,
               "extra": 0, "extra_bytes": 0, "groups": [], "limit": limit,
               "offset": offset, "semantic": False}
        now = time.time()
        cached = DUP_CACHE.get("data")
        if (cached and not DUP_CACHE.get("stale")
                and DUP_CACHE.get("key") == round(t, 4)
                and now - DUP_CACHE.get("ts", 0) < DUP_TTL):
            return self._dups_pack(cached, out, limit, offset, want_auto)

        payload, err = self._dups_fetch(t)
        if payload is None:
            out["error"] = err
            return out
        raw = payload.get("groups") or []
        if not raw:
            out["semantic"] = True
            return out

        # все id одним запросом: 7 тысяч строк — это мгновенно
        ids = []
        for g in raw:
            ids.extend(g.get("ids") or [])
        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, hidden,"
                " COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE id IN (" + marks + ")", ids).fetchall()
        by_id = {r["id"]: r for r in rows}

        groups = []
        for g in raw:
            members = [by_id[i] for i in (g.get("ids") or []) if i in by_id]
            if len(members) < 2:
                continue
            sizes = [int(m["size"] or 0) for m in members]
            # лишнее = всё, кроме самого большого файла группы
            extra_bytes = sum(sizes) - max(sizes)
            groups.append({
                "n": len(members),
                "extra_bytes": extra_bytes,
                "items": [{
                    "id": int(m["id"]),
                    "name": m["name"],
                    "path": m["path"],
                    "size": int(m["size"] or 0),
                    "w": m["w"],
                    "h": m["h"],
                    "kind": m["kind"],
                    # скрытые тоже в группе: их нечего удалять повторно,
                    # но админ должен видеть, что эта копия уже спрятана
                    "hidden": bool(m["hidden"]),
                    "ts": m["ts"],
                } for m in members],
            })
        # сначала те группы, где освободится больше всего места
        groups.sort(key=lambda x: (-x["extra_bytes"], -x["n"]))
        data = {
            "threshold": t,
            "groups": groups,
            "total_groups": len(groups),
            "total_photos": sum(g["n"] for g in groups),
            "extra": sum(g["n"] - 1 for g in groups),
            "extra_bytes": sum(g["extra_bytes"] for g in groups),
        }
        DUP_CACHE.update({"key": round(t, 4), "ts": now, "data": data, "stale": False})
        out["semantic"] = True
        return self._dups_pack(data, out, limit, offset, want_auto)

    def _dups_pack(self, data, out, limit, offset, auto=False):
        """Отдать страницу групп + общие цифры (одно место для кэша и расчёта)."""
        out["threshold"] = data["threshold"]
        out["total_groups"] = data["total_groups"]
        out["total_photos"] = data["total_photos"]
        out["extra"] = data["extra"]
        out["extra_bytes"] = data["extra_bytes"]
        page = data["groups"][offset:offset + limit]
        items = []
        for g in page:
            row = {"n": g["n"], "extra_bytes": g["extra_bytes"], "items": []}
            for m in g["items"]:
                thumb = "/img/tv/thumb/?p=" + urlquote(m["path"], safe="")
                row["items"].append({
                    "id": m["id"], "name": m["name"], "size": m["size"],
                    "w": m["w"], "h": m["h"], "kind": m["kind"],
                    "hidden": bool(m.get("hidden")),
                    "ts": m["ts"], "thumb": thumb,
                })
            items.append(row)
        out["groups"] = items
        if auto:
            # Параллельные списки вместо словаря: 6 тысяч пар «id — размер»
            # это ~120 КБ, а объект с ключами-строками вдвое дороже.
            ids, sizes, total = [], [], 0
            for g in data["groups"]:
                its = g["items"]
                best = 0
                for i in range(1, len(its)):
                    if its[i]["size"] > its[best]["size"]:
                        best = i
                for i, m in enumerate(its):
                    if i == best:
                        continue
                    ids.append(m["id"])
                    sizes.append(m["size"])
                    total += m["size"]
            out["auto"] = {"ids": ids, "sizes": sizes,
                           "count": len(ids), "bytes": total}
        return out

    def _memories(self, query, user):
        """«В этот день»: что снимали в это же число в прошлые годы.

        День считаем в поясе смотрящего: контейнер живёт в UTC, и снимок
        вечером 29 декабря по Омску лежит в базе как 29 декабря — без пояса
        он бы уехал в чужое число. Текущий год не показываем: «год назад» —
        это воспоминание, а сегодняшние снимки человек и так видел.
        """
        tz = self._tz_mod(query)
        vis, vparams = access_sql(user)
        if vis is None:
            return {"day": "", "years": [], "total": 0}
        with db() as conn:
            day = conn.execute(
                "SELECT strftime('%m-%d', 'now', " + tz + ")").fetchone()[0]
            now_year = int(conn.execute(
                "SELECT strftime('%Y', 'now', " + tz + ")").fetchone()[0])
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts,"
                " CAST(strftime('%Y', COALESCE(taken, mtime), 'unixepoch', "
                + tz + ") AS INTEGER) AS y"
                " FROM photos WHERE " + vis +
                " AND strftime('%m-%d', COALESCE(taken, mtime), 'unixepoch', "
                + tz + ") = ?"
                " AND hidden = 0"
                " ORDER BY COALESCE(taken, mtime) DESC", vparams + [day]).fetchall()
        by_year = {}
        for r in rows:
            y = r["y"]
            if y is None or y >= now_year:
                continue
            by_year.setdefault(y, []).append(r)
        years = []
        # Свежие годы первыми, старые — не больше восьми: полка не должна
        # превращаться во второй архив.
        for y in sorted(by_year, reverse=True)[:8]:
            group = by_year[y]
            years.append({
                "year": y,
                "ago": now_year - y,
                "count": len(group),
                "photos": [self._photo_out(r, 0, user) for r in group[:6]],
            })
        total = sum(e["count"] for e in years)
        return {"day": day, "years": years, "total": total}

    # ------------------------------------------------------------- события ---
    # «Собрать альбом из этого дня?» Событие считается на лету: нарезка по
    # паузам, склейка соседних кусков по месту, отсев мусора. В базе живут
    # только отклонения (event_skip) и связь «альбом ↔ событие» (album_events),
    # чтобы отклонённое не всплывало заново, а собранное не предлагалось дважды.
    def _ev_day(self, ts, off):
        """Дата съёмки в поясе смотрящего: контейнер живёт в UTC."""
        return datetime.utcfromtimestamp(ts + off * 60)

    def _ev_place_title(self, start, end, city, off):
        """«Санкт-Петербург, 10–14 августа 2022» — поездка, а не один день."""
        a, b = self._ev_day(start, off), self._ev_day(end, off)
        if (a.year, a.month, a.day) == (b.year, b.month, b.day):
            day = "%d %s %d" % (a.day, EV_MONTHS[a.month - 1], a.year)
        elif a.year == b.year and a.month == b.month:
            day = "%d–%d %s %d" % (a.day, b.day, EV_MONTHS[a.month - 1], a.year)
        elif a.year == b.year:
            day = "%d %s — %d %s %d" % (
                a.day, EV_MONTHS[a.month - 1],
                b.day, EV_MONTHS[b.month - 1], a.year)
        else:
            day = "%d %s %d — %d %s %d" % (
                a.day, EV_MONTHS[a.month - 1], a.year,
                b.day, EV_MONTHS[b.month - 1], b.year)
        return ("%s, %s" % (city, day)) if city else day

    @staticmethod
    def _ev_holiday(md):
        """Праздник по «ММ-ДД»; None, если день обычный."""
        for code, label, days in EV_HOLIDAYS:
            if md in days:
                return code, label
        return None

    # год в пути: «Мои старые фотки/Баня 2006», «2012/Нов год»
    _EV_PATH_YEAR = re.compile(r"(19\d\d|20\d\d)")

    def _ev_date_trusted(self, group, year):
        """Можно ли верить дате этой праздничной пачки.

        Камера без часов ставит всем снимкам одну и ту же дату — по ней
        «Новый год · 2005» набивался летними кадрами. Надёжных признаков
        два: год не доисторический (цифровых камер тогда не было) и папки
        не противоречат дате. Один-два кадра «не туда» — нормально (перенос
        файлов, чужие руки), а когда врёт каждый пятый из трёх разных папок,
        это дефолт камеры, и праздник из такого дня — выдумка.
        """
        if year < EV_HOL_YEAR_MIN:
            return False
        folders = set()
        wrong = 0
        for i in group:
            path = i["path"] or ""
            folders.add(path.rsplit("/", 1)[0])
            years = {int(m) for m in self._EV_PATH_YEAR.findall(path)}
            # Папку «Новый год 2009» заполняют и 31 декабря 2008, и 1 января
            # 2009 — соседний год прощаем только там, где он и правда
            # соседний по празднику. «Баня 2006» с датой 2005-01-01 — уже нет.
            ok = {year}
            if i["md"] == "12-31":
                ok.add(year + 1)
            if i["md"] in ("01-01", "01-02"):
                ok.add(year - 1)
            if years and not (years & ok):
                wrong += 1
        if len(folders) >= 3 and wrong * 5 >= len(group):
            return False
        return True

    def _events_compute(self, user, tz=None):
        """Разложить библиотеку на события. Возвращает список словарей.

        Предлагаем только то, что человек узнаёт по названию:
          • праздники — Новый год, Рождество, 23 февраля, 8 марта, 1 и 9 мая,
            День России, 4 ноября;
          • дни рождения людей, у которых в «Людях» записана дата;
          • поездки — место, где накопилось много снимков (≥ EV_PLACE_MIN).
        Обычный съёмочный день больше не предлагается: «2 сентября 2014»
        ни о чём не говорит, а альбом из случайного вторника — мусор.

        Считается в памяти: 28 тысяч строк, один проход по датам. Кэш на
        EV_TTL секунд на человека и пояс — иначе каждый заход «домой» заново
        перебирал бы весь архив.
        """
        now = time.time()
        cached = EV_CACHE["data"]
        if (cached is not None and not EV_CACHE["stale"]
                and EV_CACHE["user"] == user["id"]
                and EV_CACHE.get("tz") == tz
                and now - EV_CACHE["ts"] < EV_TTL):
            return cached
        vis, vparams = access_sql(user)
        if vis is None:
            return []
        with db() as conn:
            # пояс смотрящего в минутах: праздник и день рождения — это дата
            # на стене, а не UTC
            off = 0
            if tz:
                row = conn.execute(
                    "SELECT CAST((julianday('now', " + tz + ")"
                    " - julianday('now')) * 1440 AS INTEGER)").fetchone()
                off = int(row[0] or 0)
            # Только точная дата: из EXIF или поставленная человеком руками.
            # COALESCE(taken, mtime) тащил в события дату файла, а у сканов и
            # «восстановленных» папок это дата копирования (2005-01-01, день
            # переноса на диск) — праздник получался из ничего. Признак «EXIF
            # есть» — расхождение taken и mtime: скан пишет обоих из файла,
            # и они совпадают с точностью до секунды.
            rows = conn.execute(
                "SELECT id, path, name, kind, w, h, lat, lon, place, taken AS ts"
                " FROM photos WHERE " + vis +
                " AND taken IS NOT NULL AND taken >= 631152000"
                " AND (taken_fixed = 1 OR ABS(taken - mtime) > 1)"
                " ORDER BY ts", vparams).fetchall()
            # «Документы» исключаем тем же порогом, что и лента: иначе событие
            # из бумаг пролезет в чипсы.
            docs = {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_label WHERE label = 1")}
            docs |= {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_flags WHERE score >= ?",
                (docs_threshold(),))}
            in_album = {r[0] for r in conn.execute(
                "SELECT photo_id FROM album_photos")}
            skipped = {r[0] for r in conn.execute("SELECT key FROM event_skip")}
            # дни рождения: только люди с именем и датой — иначе подсказка
            # «день рождения безымянного кластера» бессмысленна
            birthdays = conn.execute(
                "SELECT id, name, birth FROM face_cluster"
                " WHERE birth IS NOT NULL AND birth != ''"
                " AND name IS NOT NULL AND name != ''").fetchall()
            members = {}
            if birthdays:
                marks = ",".join("?" * len(birthdays))
                for cid, pid in conn.execute(
                        "SELECT cluster_id, photo_id FROM face_member"
                        " WHERE cluster_id IN (" + marks + ")",
                        [b["id"] for b in birthdays]):
                    members.setdefault(cid, set()).add(pid)
            # Кадры с лицом самого человека: по ним решаем, какие события ему
            # вообще показывать. Нет размеченного лица (новый человек, детектор
            # ещё не прошёл) — фильтр не применяем, иначе полка опустеет.
            my_photos = set()
            my_cid = self._person_cluster_id(conn, user)
            if my_cid is not None:
                for (pid,) in conn.execute(
                        "SELECT photo_id FROM face_member WHERE cluster_id = ?",
                        (my_cid,)):
                    my_photos.add(pid)

        items = []
        for r in rows:
            pid = r["id"]
            if pid in docs:
                continue
            w, h = r["w"] or 0, r["h"] or 0
            # иконки интерфейса, превью кнопок, «сохранённые картинки» 30x20 px
            if w and h and min(w, h) < EV_TINY_PX:
                continue
            name = r["name"] or ""
            stem = name.rsplit(".", 1)[0] if "." in name else name
            # «1 (2).jpg» — так выглядит повторная закачка из браузера
            if stem.endswith(")") and " (" in stem:
                tail = stem.rsplit(" (", 1)[1].rstrip(")")
                if tail.isdigit():
                    continue
            t = time.gmtime(float(r["ts"]) + off * 60)
            items.append({
                "id": pid, "path": r["path"], "kind": r["kind"],
                "w": w, "h": h,
                "lat": r["lat"], "lon": r["lon"],
                "place": (r["place"] or "").split(",")[0].strip(),
                "ts": float(r["ts"]),
                "y": t.tm_year,
                "md": "%02d-%02d" % (t.tm_mon, t.tm_mday),
            })
        # пачки закачек: серия с шагом меньше секунды такой длины — это не
        # съёмка (камера физически не снимает по 20 кадров в секунду минутами)
        if items:
            keep, run = [], [items[0]]
            for prev, cur in zip(items, items[1:], strict=False):
                if cur["ts"] - prev["ts"] < EV_BATCH_GAP:
                    run.append(cur)
                else:
                    if len(run) < EV_BATCH_RUN:
                        keep.extend(run)
                    run = [cur]
            if len(run) < EV_BATCH_RUN:
                keep.extend(run)
            items = keep
        if not items:
            return []

        def cand_of(group):
            """Что осталось после «уже в альбоме» и «не надо»."""
            return [i for i in group if i["id"] not in in_album]

        def pack(kind, key, title, group, city=""):
            photos = [i for i in group if i["kind"] == "photo"]
            if not photos:
                return None
            cover = max(photos, key=lambda i: (i["w"] or 0) * (i["h"] or 0))
            return {
                "kind": kind, "key": key, "title": title,
                "start": min(i["ts"] for i in group),
                "end": max(i["ts"] for i in group),
                "place": city,
                "photos": len(photos),
                "videos": len(group) - len(photos),
                "count": len(group),
                "cover_id": cover["id"],
                "cover_path": cover["path"],
                "ids": [i["id"] for i in group],
            }

        events = []

        # --- праздники: один альбом на праздник в году ----------------------
        hol = {}
        for i in items:
            h = self._ev_holiday(i["md"])
            if h is None:
                continue
            code, label = h
            # Новогодье переходит через год: 31 декабря + 1–2 января — один
            # праздник, и год в названии — тот, в который он встречали
            if code == "ny":
                y = i["y"] + 1 if i["md"] == "12-31" else i["y"]
            else:
                y = i["y"]
            hol.setdefault((code, label, y), []).append(i)
        for (code, label, y), group in hol.items():
            group = cand_of(group)
            photos = [i for i in group if i["kind"] == "photo"]
            if len(photos) < EV_HOL_MIN:
                continue
            # Дата должна быть однозначной. Камера без часов пишет всем
            # снимкам один и тот же день (1980-01-01, 2005-01-01 и т. п.),
            # и «Новый год · 2005» собирался из летних кадров трёх разных
            # папок. Признак подделки — сам день: он один, а папок много,
            # и год в пути с ним не согласен.
            if not self._ev_date_trusted(group, y):
                continue
            key = "ph:%s:%d" % (code, y)
            if key in skipped:
                continue
            if code == "ny":
                # 31 декабря 2026 — это уже Новый год 2027: человек ищет
                # подборку по году праздника, а не по двум годам сразу.
                # «Новый год · 2007»: Вова попросил вернуть прежнее название
                # с точкой посередине — «Новый 2007 год» читалось как опечатка.
                title = "Новый год · %d" % y
            else:
                # «9 мая 2017», а не «9 мая · 2017»: точка читается как
                # разделитель рубрики, а это название альбома
                title = "%s %d" % (label, y)
            e = pack("holiday", key, title, group)
            if e:
                events.append(e)

        # --- дни рождения ---------------------------------------------------
        for b in birthdays:
            md, bname = (b["birth"] or "")[-5:], b["name"]
            if len(md) != 5:
                continue
            try:
                bm, bd = int(md[:2]), int(md[3:])
            except ValueError:
                continue
            have = members.get(b["id"]) or set()
            per_year = {}
            for i in items:
                # сам день — все кадры: это и есть праздник, и человек на них
                # не обязан быть пойман детектором лиц
                if i["md"] == md:
                    per_year.setdefault(i["y"], []).append(i)
                    continue
                # за два дня до и после — только кадры с этим человеком:
                # гуляли в субботу, а дата выпала на понедельник
                if i["id"] not in have:
                    continue
                dt = self._ev_day(i["ts"], off).date()
                try:
                    bdate = datetime(dt.year, bm, bd).date()
                except ValueError:
                    continue
                if abs((dt - bdate).days) <= 2:
                    per_year.setdefault(dt.year, []).append(i)
            for y, group in per_year.items():
                group = cand_of(group)
                photos = [i for i in group if i["kind"] == "photo"]
                if len(photos) < EV_BD_MIN:
                    continue
                key = "pb:%d:%d" % (b["id"], y)
                if key in skipped:
                    continue
                day = "%d %s" % (int(md[3:]), EV_MONTHS[int(md[:2]) - 1])
                e = pack("birthday", key,
                         "ДР: %s · %s %d" % (bname, day, y), group)
                if e:
                    # Свой день рождения виден всегда: детектор мог не поймать
                    # именинника, а «ДР Владимира» — это подсказка ему самому.
                    e["_own"] = my_cid is not None and b["id"] == my_cid
                    events.append(e)

        # --- поездки: место, где накопилось много снимков --------------------
        slices = []
        cur = [items[0]]
        for prev, i in zip(items, items[1:], strict=False):
            if i["ts"] - prev["ts"] <= EV_STEP_S:
                cur.append(i)
            else:
                slices.append(cur)
                cur = [i]
        slices.append(cur)

        def city_of(ev):
            cc = collections.Counter(i["place"] for i in ev if i["place"])
            return cc.most_common(1)[0][0] if cc else ""

        def centroid(ev):
            """Медиана координат: один кадр с битым GPS не должен утащить
            событие на 500 км и разорвать поездку."""
            pts = [(i["lat"], i["lon"]) for i in ev if i["lat"] is not None]
            if not pts:
                return None
            la = sorted(p[0] for p in pts)
            lo = sorted(p[1] for p in pts)
            return (la[len(la) // 2], lo[len(lo) // 2])

        def km(a, b, c, e):
            p1, p2 = math.radians(a), math.radians(c)
            dp, dl = p2 - p1, math.radians(e - b)
            x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
            return 2 * 6371.0 * math.asin(math.sqrt(x))

        merged = [slices[0]]
        for sl in slices[1:]:
            prev = merged[-1]
            gap = sl[0]["ts"] - prev[-1]["ts"]
            same = False
            a_city, b_city = city_of(prev), city_of(sl)
            if a_city and b_city and a_city == b_city:
                same = True
            else:
                a_c, b_c = centroid(prev), centroid(sl)
                if a_c and b_c:
                    same = km(a_c[0], a_c[1], b_c[0], b_c[1]) <= EV_MERGE_KM
            # Заодно не даём событию разрастись в многодневку: если после
            # склейки выходит больше 18 часов, это уже не «этот день».
            if same and gap <= EV_PAUSE_S and (sl[-1]["ts"] - prev[0]["ts"]) <= 18 * 3600:
                prev.extend(sl)
            else:
                merged.append(sl)

        # Домашний город: больше всего снимков. Там «скопление» бывает и в
        # обычный вторник, поэтому порог втрое выше — событием считаем только
        # большой праздник, а не прогулку по своему району.
        home = ""
        if items:
            pc = collections.Counter(i["place"] for i in items if i["place"])
            if pc:
                home = pc.most_common(1)[0][0]

        # Поездка: дни подряд в соседних городах — один альбом
        # «Санкт-Петербург, 5–9 августа 2022», а не пять кусков про Петергоф
        # и Кронштадт. Домашние дни не склеиваем: иначе весь отпуск у подъезда
        # превратится в один альбом на тысячу кадров.
        trips = []
        for day in merged:
            day_city = city_of(day)
            if not day_city or (home and day_city == home):
                # Снимок, залитый из дома посреди отпуска, — не повод резать
                # поездку на куски; домашние дни считаем отдельно.
                continue
            if not trips:
                trips.append([day])
                continue
            last = trips[-1]
            gap = day[0]["ts"] - last[-1][-1]["ts"]
            a_c, b_c = centroid(last[-1]), centroid(day)
            near = bool(a_c and b_c) and km(a_c[0], a_c[1], b_c[0], b_c[1]) <= EV_TRIP_KM
            both_home = bool(home) and city_of(last[-1]) == home and city_of(day) == home
            if (near and not both_home and gap <= EV_TRIP_GAP_S
                    and day[-1]["ts"] - last[0][0]["ts"] <= EV_TRIP_SPAN_S):
                last.append(day)
            else:
                trips.append([day])

        def city_title(ev):
            """Город для подписи: из справочника, а район — только за неимением."""
            cc = collections.Counter(i["place"] for i in ev if i["place"])
            if not cc:
                return ""
            best, best_pop = "", 0
            for nm in cc:
                pop = city_population(nm)
                if pop > best_pop:
                    best, best_pop = nm, pop
            return best or cc.most_common(1)[0][0]

        for ev in trips:
            flat = [i for day in ev for i in day]
            city = city_title(flat)
            if not city:
                # без места это «какой-то день» — такое больше не предлагаем
                continue
            dur = flat[-1]["ts"] - flat[0]["ts"]
            if dur < EV_MIN_DUR_S:
                continue
            group = cand_of(flat)
            photos = [i for i in group if i["kind"] == "photo"]
            need = EV_HOME_MIN if city == home else EV_PLACE_MIN
            if len(photos) < need:
                continue
            key = "pp:%s:%d" % (city, int(flat[0]["ts"]))
            if key in skipped:
                continue
            e = pack("place", key,
                     self._ev_place_title(flat[0]["ts"], flat[-1]["ts"], city, off),
                     group, city)
            if e:
                events.append(e)

        # Чужие события не предлагаем: в учётке сестры не должно быть подсказки
        # «собери альбом про поездку отца». Событие — это «где был я».
        if my_photos:
            keep = []
            for e in events:
                own = e.pop("_own", False)
                if own or sum(1 for i in e["ids"] if i in my_photos) >= EV_PERSON_MIN:
                    keep.append(e)
            events = keep

        # --- тематические подборки ------------------------------------------
        # Считаются после личного фильтра: тема — это содержимое кадра, а не
        # «где был я», и лицо владельца в ней не обязательно.
        theme_packed = []
        for th in self._theme_events(user, skipped):
            e = pack("theme", th["key"], th["title"], th["group"])
            if e:
                theme_packed.append(e)
        theme_packed.sort(key=lambda e: -e["photos"])
        events.extend(theme_packed[:TH_CHIPS])

        # Крупное вперёд, но по очереди: если сортировать только по размеру,
        # пять чипов забьют поездки, и праздники с днями рождения человек
        # вообще не увидит. Поэтому берём по одному из каждого вида.
        events.sort(key=lambda e: (-e["photos"], -e["start"]))
        buckets = {}
        for e in events:
            buckets.setdefault(e["kind"], []).append(e)
        order = sorted(buckets, key=lambda k: -max(
            [e["photos"] for e in buckets[k]] or [0]))
        mixed = []
        while any(buckets[k] for k in order):
            for k in order:
                if buckets[k]:
                    mixed.append(buckets[k].pop(0))
        events = mixed
        EV_CACHE.update({"ts": now, "user": user["id"], "tz": tz,
                         "data": events, "stale": False})
        return events

    def _theme_events(self, user, skipped):
        """Тематические подборки: «осенняя прогулка», «рыбалка» и прочее.

        Темы ищутся смысловым поиском, а не разметкой. Тема считается
        «есть в архиве», если верх выдачи заметно выделяется на фоне всей
        библиотеки: сервис отдаёт p99 (косинус, выше которого лишь процент
        фото), и порог берём от него. Без этого «рыбалка» набиралась бы из
        любых кадров у воды, а «цветы» — из всего, где есть зелень.

        Кэш отдельный и долгий: темы не про свежесть, а каждый промах — это
        десяток запросов к сервису поиска по 0.2 с.
        """
        if not SEARCH_URL:
            return []
        now = time.time()
        got = TH_CACHE.get(user["id"])
        if got and now - got[0] < TH_TTL:
            found = got[1]
        else:
            # Тем почти полсотни, а каждый запрос — обращение к сервису
            # поиска. За проход проверяем случайную горсть, найденное копим:
            # через несколько проходов в банке оказывается весь архив, а
            # человек каждый раз видит другие подборки.
            found = list(got[1]) if got else []
            have = {x[0] for x in found}
            pool = [x for x in EV_THEMES if x[0] not in have]
            for slug, title, query in random.sample(
                    pool, min(TH_SAMPLE, len(pool))):
                try:
                    body = json.dumps({"q": query, "k": TH_K}).encode("utf-8")
                    req = urllib.request.Request(
                        SEARCH_URL + "/search", body,
                        {"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=TH_TIMEOUT) as r:
                        data = json.load(r)
                except Exception:
                    # сервис поиска лежит — просто нет тематических подсказок,
                    # остальные события считаются как обычно
                    continue
                res = data.get("results") or []
                if not res:
                    continue
                try:
                    p99 = float(data.get("p99") or 0.0)
                    top1 = float(res[0].get("cos") or 0.0)
                except (TypeError, ValueError):
                    continue
                thr = max(p99 * 1.30, top1 * 0.70)
                ids = [int(x["photo_id"]) for x in res
                       if float(x.get("cos") or 0.0) >= thr]
                if len(ids) < TH_MIN:
                    continue
                found.append((slug, title, ids[:TH_MAX]))
            # старые темы не выбрасываем — они и есть банк; режем только
            # хвост, чтобы память не росла бесконечно
            found = found[-TH_BANK_MAX:]
            TH_CACHE[user["id"]] = (now, found)
        if not found:
            return []
        vis, vparams = access_sql(user)
        if vis is None:
            return []
        # «Документы» и мелочь отсекаем как в ленте: скан бумаги не «пикник»
        with db() as conn:
            docs = {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_label WHERE label = 1")}
            docs |= {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_flags WHERE score >= ?",
                (docs_threshold(),))}
            out = []
            # порядок в банке — порядок находок, а человеку нужны разные
            # подборки от захода к заходу: перемешиваем при каждом показе
            for slug, title, ids in random.sample(found, len(found)):
                key = "th:" + slug
                if key in skipped:
                    continue
                marks = ",".join("?" * len(ids))
                rows = conn.execute(
                    "SELECT id, path, kind, w, h, taken AS ts FROM photos"
                    " WHERE id IN (" + marks + ") AND " + vis,
                    list(ids) + vparams).fetchall()
                group = []
                for r in rows:
                    if r["id"] in docs or r["ts"] is None:
                        continue
                    w, h = r["w"] or 0, r["h"] or 0
                    if w and h and min(w, h) < EV_TINY_PX:
                        continue
                    group.append({"id": r["id"], "path": r["path"],
                                  "kind": r["kind"], "w": w, "h": h,
                                  "ts": float(r["ts"]), "y": 0, "md": ""})
                if len(group) < TH_MIN:
                    continue
                days = {time.strftime("%Y-%m-%d", time.gmtime(i["ts"]))
                        for i in group}
                if len(days) < TH_DAYS:
                    continue
                out.append({"kind": "theme", "key": key, "title": title,
                            "group": group})
            return out

    def _events_suggest(self, query, user):
        """Чипсы «Собрать?»: несколько крупнейших событий без альбома."""
        try:
            limit = min(max(int(query.get("limit", ["5"])[0] or 5), 1), 20)
        except ValueError:
            limit = 5
        events = self._events_compute(user, self._tz_mod(query))
        # Тем в кэше шесть, а показываем три: каждый заход в приложение —
        # другой набор. Сами события при этом не трогаем.
        themes = [e for e in events if e.get("kind") == "theme"]
        if len(themes) > TH_PICK:
            rest = [e for e in events if e.get("kind") != "theme"]
            events = rest + random.sample(themes, TH_PICK)
        out = []
        for e in events[:limit]:
            out.append({
                "key": e["key"],
                "kind": e["kind"],
                "title": e["title"],
                "date": datetime.fromtimestamp(e["start"]).strftime("%Y-%m-%d"),
                "start": e["start"], "end": e["end"],
                "place": e["place"],
                "photos": e["photos"], "videos": e["videos"],
                "count": e["count"],
                "cover_id": e["cover_id"],
                "cover": self._thumb_url(e["cover_path"]),
            })
        return {"events": out, "total": len(events)}

    def _events_accept(self, user):
        """Собрать альбом из события. {'key': 'ev:...'}"""
        data = self._read_json() or {}
        key = (data.get("key") or "").strip()
        if not key:
            self._json(400, {"error": "нужен key события"})
            return
        # Пояс берём тот же, с каким только что считали полку: у кадров около
        # полуночи 31 декабря год события зависит от пояса, и с другим поясом
        # ключ не нашёлся бы — человек получил бы «обновите страницу» на ровном
        # месте.
        tz = EV_CACHE.get("tz") if EV_CACHE.get("user") == user["id"] else None
        events = self._events_compute(user, tz)
        ev = next((e for e in events if e["key"] == key), None)
        if ev is None:
            # событие могло измениться после скана — честно говорим об этом
            self._json(404, {"error": "событие не найдено — обновите страницу"})
            return
        base = ev["title"]
        title, n = base, 1
        while self._album_title_taken(user, title) is not None:
            n += 1
            if n > 30:
                self._json(400, {"error": "не удалось подобрать имя альбома"})
                return
            title = "%s · %d" % (base, n)
        ids = ev["ids"]
        now = time.time()
        with db() as conn:
            cur = conn.execute(
                "INSERT INTO albums (title, owner_id, created_ts) VALUES (?,?,?)",
                (title, None if user["is_admin"] else user["id"], now))
            vid = cur.lastrowid
            vis, vparams = access_sql(user)
            allowed = set()
            if vis is not None:
                marks = ",".join("?" * len(ids))
                allowed = {r[0] for r in conn.execute(
                    "SELECT id FROM photos WHERE id IN (" + marks + ") AND " + vis,
                    list(ids) + list(vparams))}
            added = 0
            for pid in ids:
                if pid not in allowed:
                    continue
                cur2 = conn.execute(
                    "INSERT OR IGNORE INTO album_photos (album_id, photo_id, ts)"
                    " VALUES (?,?,?)", (vid, pid, now))
                added += cur2.rowcount
            conn.execute(
                "INSERT OR REPLACE INTO album_events"
                " (album_id, key, start_ts, end_ts, place, created)"
                " VALUES (?,?,?,?,?,?)",
                (vid, key, ev["start"], ev["end"], ev["place"], now))
            conn.commit()
        EV_CACHE["stale"] = True
        drop_caches()
        self._json(200, {"ok": True, "album_id": vid, "title": title,
                         "added": added})

    def _events_skip(self, user):
        """«Не надо»: запомнить отказ, чтобы событие не предлагалось снова."""
        data = self._read_json() or {}
        key = (data.get("key") or "").strip()
        if not key:
            self._json(400, {"error": "нужен key события"})
            return
        with db() as conn:
            conn.execute("INSERT OR IGNORE INTO event_skip (key, created)"
                         " VALUES (?,?)", (key, time.time()))
            conn.commit()
        EV_CACHE["stale"] = True
        self._json(200, {"ok": True})

    def _photos(self, query, user):
        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0
        where, params = self._filters(query, user)
        if where is None:
            return {"total": 0, "limit": 0, "offset": 0, "items": [], "photos": []}
        where, params = self._year_month_filters(where, params, query)
        order = {
            "taken_desc": "COALESCE(taken, mtime) DESC",
            "date_desc": "COALESCE(taken, mtime) DESC",
            "taken_asc": "COALESCE(taken, mtime) ASC",
            "date_asc": "COALESCE(taken, mtime) ASC",
            "name_asc": "name COLLATE NOCASE ASC",
            "size_desc": "size DESC",
        }.get(query.get("sort", ["taken_desc"])[0], "COALESCE(taken, mtime) DESC")
        # Фото идут человек за человеком, в порядке важности из разбора запроса:
        # «Юра» сначала показывает того, кто записан просто именем, и только
        # потом «Селюнин Юра». Внутри человека — по дате, как обычно (30.12).
        cids = [int(c) for c in (query.get("cluster", [""])[0] or "").split(",")
                if c.strip().isdigit()]
        if len(cids) > 1:
            cases = " ".join(
                "WHEN id IN (SELECT photo_id FROM face_member WHERE cluster_id = %d)"
                " THEN %d" % (cid, i) for i, cid in enumerate(cids))
            order = "CASE " + cases + " ELSE %d END, " % len(cids) + order
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with db() as conn:
            total = conn.execute("SELECT COUNT(*) FROM photos" + clause, params).fetchone()[0]
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos" + clause + " ORDER BY " + order + " LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
        fc = self._face_counts([r["id"] for r in rows])
        ns = self._note_snippets([r["id"] for r in rows])
        items = [self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
                 for r in rows]
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": items,
            "photos": items,
        }

    def _face_counts(self, ids):
        """Фото -> сколько лиц найдено. Один запрос на страницу, не на фото."""
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT photo_id, COUNT(*) AS n FROM face_member"
                " WHERE photo_id IN (" + marks + ") GROUP BY photo_id",
                list(ids)).fetchall()
        return {r["photo_id"]: r["n"] for r in rows}

    def _note_snippets(self, ids, text=None):
        """Фото -> фрагмент заметки. Один запрос на страницу, как с лицами.

        Если задан текст поиска, предпочитаем ту заметку, где он реально есть:
        иначе в выдаче «поездка» человек видит фрагмент совсем про другое.
        """
        if not ids:
            return {}
        needle = fold2(text) if text else ""
        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT photo_id, text, text_fold FROM photo_notes"
                " WHERE photo_id IN (" + marks + ") ORDER BY created",
                list(ids)).fetchall()
        out = {}
        for r in rows:
            pid = r["photo_id"]
            hit = bool(needle) and needle in (r["text_fold"] or "")
            if pid in out and not hit:
                continue
            out[pid] = self._snippet(r["text"], text)
        return out

    def _snippet(self, text, needle=None):
        """Короткий фрагмент заметки: ~60 символов, по возможности вокруг слова."""
        t = " ".join(str(text or "").split())
        if not t:
            return ""
        pos = -1
        if needle:
            low = t.lower()
            for probe in (str(needle).strip().lower(), fold2(needle)):
                if probe:
                    pos = low.find(probe)
                    if pos >= 0:
                        break
        if pos < 0:
            return t[:60] + ("…" if len(t) > 60 else "")
        start = max(0, pos - 20)
        frag = t[start:start + 60]
        return ("…" if start > 0 else "") + frag + \
            ("…" if start + 60 < len(t) else "")

    def _photo_one(self, pid, user):
        """Одна фотография по id — с учётом прав и скрытого мусора."""
        vis, vparams = access_sql(user)
        if vis is None:
            self._json(404, {"error": "not found"})
            return
        with db() as conn:
            row = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE id = ? AND " + vis, [pid] + list(vparams)
            ).fetchone()
        if row is None:
            self._json(404, {"error": "not found"})
            return
        faces = self._face_counts([row["id"]]).get(row["id"], 0)
        note = self._note_snippets([row["id"]]).get(row["id"])
        self._json(200, self._photo_out(row, faces, user, note))

    def _video_fix_row(self, user):
        """id из запроса → путь ролика, с проверкой прав. None — уже ответили."""
        raw = self.query.get("id", [""])[0]
        if not raw.isdigit():
            self._json(400, {"error": "bad id"})
            return None
        vis, vparams = access_sql(user)
        if vis is None:
            self._json(404, {"error": "not found"})
            return None
        with db() as conn:
            row = conn.execute(
                "SELECT path, kind FROM photos WHERE id = ? AND " + vis,
                [int(raw)] + list(vparams)).fetchone()
        if row is None:
            self._json(404, {"error": "not found"})
            return None
        if row["kind"] != "video":
            self._json(400, {"error": "not a video"})
            return None
        return row["path"]

    def _video_fix_state(self, user):
        real = self._video_fix_row(user)
        if real is None:
            return
        self._json(200, {"state": video_fix_state(real)})

    def _video_fix_start(self, user):
        real = self._video_fix_row(user)
        if real is None:
            return
        if not os.path.isfile(real):
            self._json(404, {"error": "file gone"})
            return
        self._json(200, {"state": video_fix_start(real)})

    def _image(self, path, query, user):
        raw = query.get("p", [""])[0]
        if not raw:
            self._json(400, {"error": "missing p"})
            return
        real = safe_path(raw)
        if not real or not os.path.isfile(real) or not allowed_path(real, user):
            self._json(404, {"error": "not found"})
            return
        # Скрытый мусор не отдаём по прямому пути — но админу отдаём, иначе
        # он не увидит, что именно скрыто, и не сможет снять ошибочную метку.
        # Спрятанное отдаём тому, кто вправе прятать: без картинки он не поймёт,
        # что именно скрыто, и не снимет ошибочную метку.
        if not (user["is_admin"] or can_hide(user)):
            if doc_hidden_path(real) or hidden_photo_path(real):
                self._json(404, {"error": "not found"})
                return
        if path.startswith("/img/full/"):
            self._serve_file(real)
            return
        if path.startswith("/img/tv/full/"):
            size = TV_FULL_SIZE
        elif path.startswith("/img/tv/thumb/"):
            size = TV_THUMB_SIZE
        elif path.startswith("/img/thumb/"):
            size = THUMB_SIZE
        else:
            size = PREVIEW_SIZE
        data = render(real, size)
        if data is None:
            # Заглушку не кэшируем: файл могут починить.
            data = placeholder(size)
            if data is None:
                self._json(500, {"error": "cannot render"})
                return
            self._send(200, data, "image/jpeg", cache=False)
            return
        self._send(200, data, "image/jpeg", cache=True)

    def _serve_file(self, real):
        # Есть перекодированная копия — отдаём её вместо оригинала. Клиент
        # просит старый AVI/MJPEG, а получает обычный H.264 и играет молча.
        alt = proxy_file(real)
        if os.path.isfile(alt):
            real = alt
        ext = os.path.splitext(real)[1].lower()
        ctype = CTYPES.get(ext, "application/octet-stream")
        try:
            size = os.path.getsize(real)
            fh = open(real, "rb")
        except OSError:
            self._json(404, {"error": "not found"})
            return
        start, end = 0, size - 1
        status = 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            part = rng[6:].split(",")[0]
            first, _, last = part.partition("-")
            try:
                if first:
                    start = int(first)
                    end = int(last) if last else size - 1
                elif last:
                    start = max(size - int(last), 0)
                if start > end or start >= size:
                    raise ValueError
                status = 206
            except ValueError:
                start, end, status = 0, size - 1, 200
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "public, max-age=604800")
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        if self.command == "HEAD":
            fh.close()
            return
        try:
            fh.seek(start)
            left = length
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
        except OSError:
            pass
        finally:
            fh.close()

    # ---- публичные ссылки на фото (без входа)
    def _abs(self, path):
        host = self.headers.get("Host") or ("%s:%d" % (self.server.server_address[0],
                                                        self.server.server_address[1]))
        proto = self.headers.get("X-Forwarded-Proto") or "http"
        return "%s://%s%s" % (proto, host, path)

    def _share_lookup(self, token):
        token = (token or "").strip()
        if not token or len(token) > 64:
            return None
        with db() as conn:
            row = conn.execute("SELECT token, path, name, created, expires, views"
                               " FROM shares WHERE token = ?", (token,)).fetchone()
        if row is None or row["expires"] < time.time():
            return None
        return row

    def _face_cover(self, path, user):
        """Обложка кластера: кроп лица из превью. Без входа не отдаём."""
        raw = path[len("/api/face/cover/"):].strip("/")
        try:
            cid = int(raw)
        except ValueError:
            self._json(404, {"error": "not found"})
            return
        size = THUMB_SIZE
        with db() as conn:
            row = conn.execute(
                "SELECT photo_id, x1, y1, x2, y2 FROM face_cluster WHERE id = ?",
                (cid,)).fetchone()
        if row is None:
            self._json(404, {"error": "not found"})
            return
        with db() as conn:
            rr = conn.execute("SELECT path FROM photos WHERE id = ?",
                              (row["photo_id"],)).fetchone()
        if rr is None:
            self._json(404, {"error": "not found"})
            return
        conn_path = rr["path"]
        real = safe_path(conn_path)
        if not real or not os.path.isfile(real) or not allowed_path(real, user):
            self._json(404, {"error": "not found"})
            return
        if doc_hidden_path(real):
            self._json(404, {"error": "not found"})
            return
        box = (row["x1"], row["y1"], row["x2"], row["y2"])
        data = render_crop(real, box, size)
        if data is None:
            data = placeholder(size)
            if data is None:
                self._json(500, {"error": "cannot render"})
                return
            self._send(200, data, "image/jpeg", cache=False)
            return
        self._send(200, data, "image/jpeg", cache=True)

    # ------------------------------------------------------------------ заметки
    #
    # Заметка — короткий текст к конкретному фото или видео («дачные каникулы,
    # 2019, бабушкин дом»). Заметки общие: архив семейный, и подпись одного
    # нужна остальным. Автора показываем, иначе непонятно, чья это версия.

    NOTE_MAX = 2000

    def _photo_visible(self, user, pid):
        """Есть ли у человека право видеть это фото. None — нет."""
        vis, vparams = access_sql(user)
        if vis is None:
            return None
        with db() as conn:
            row = conn.execute("SELECT id, kind FROM photos WHERE id = ? AND " + vis,
                               [pid] + list(vparams)).fetchone()
        return row

    def _notes_list(self, user):
        raw = (self.query.get("id", [""])[0] or "").strip()
        try:
            pid = int(raw)
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        if self._photo_visible(user, pid) is None:
            self._json(404, {"error": "not found"})
            return
        self._json(200, self._notes_out(user, pid))

    def _notes_out(self, user, pid):
        with db() as conn:
            rows = conn.execute(
                "SELECT n.id, n.text, n.created, n.updated, n.user_id,"
                " u.username, u.full_name, u.first_name"
                " FROM photo_notes n LEFT JOIN users u ON u.id = n.user_id"
                " WHERE n.photo_id = ? ORDER BY n.created",
                (pid,)).fetchall()
        out = []
        for r in rows:
            # Подпись автора: имя, если задано, иначе логин. Логин показываем
            # как есть — это внутренний архив, скрывать его незачем.
            author = (r["first_name"] or r["full_name"] or r["username"] or "").strip()
            mine = r["user_id"] == user["id"]
            out.append({
                "id": r["id"], "text": r["text"], "created": r["created"],
                "updated": r["updated"], "user_id": r["user_id"],
                "author": author or "—", "mine": mine,
                "can_delete": mine or bool(user.get("is_admin")),
            })
        return {"id": pid, "notes": out, "max": self.NOTE_MAX}

    def _notes_save(self, user):
        """Создать, изменить или удалить заметку.

        Тело: {"id": фото, "text": "…"} — новая заметка;
        {"id": фото, "note": N, "text": "…"} — правка своей;
        {"id": фото, "note": N, "delete": true} — удаление (своей или админ).
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        if self._photo_visible(user, pid) is None:
            self._json(404, {"error": "not found"})
            return
        note_id = data.get("note")
        try:
            note_id = int(note_id) if note_id not in (None, "", 0) else None
        except (TypeError, ValueError):
            note_id = None
        text = (data.get("text") or "").strip()
        if len(text) > self.NOTE_MAX:
            self._json(400, {"error": "заметка длиннее %d символов" % self.NOTE_MAX})
            return
        now = time.time()
        with db() as conn:
            if note_id is not None:
                row = conn.execute(
                    "SELECT id, user_id FROM photo_notes WHERE id = ? AND photo_id = ?",
                    (note_id, pid)).fetchone()
                if row is None:
                    self._json(404, {"error": "заметка не найдена"})
                    return
                if row["user_id"] != user["id"] and not user.get("is_admin"):
                    self._json(403, {"error": "чужая заметка"})
                    return
                if data.get("delete"):
                    conn.execute("DELETE FROM photo_notes WHERE id = ?", (note_id,))
                elif not text:
                    self._json(400, {"error": "пустая заметка"})
                    return
                else:
                    conn.execute("UPDATE photo_notes SET text = ?,"
                                 " text_fold = ?, updated = ?"
                                 " WHERE id = ?", (text, fold2(text), now, note_id))
            else:
                if not text:
                    self._json(400, {"error": "пустая заметка"})
                    return
                cur = conn.execute(
                    "INSERT INTO photo_notes (photo_id, user_id, text,"
                    " text_fold, created)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (pid, user["id"], text, fold2(text), now))
                note_id = cur.lastrowid
            conn.commit()
        self._json(200, self._notes_out(user, pid))

    def _favorite_toggle(self, user):
        """Сердечко: добавить файл в избранное или убрать оттуда.

        Тело: {"id": 123, "on": true|false}. Без "on" — просто переключить.
        Права те же, что и на просмотр: чужое фото в избранное не положить,
        иначе личный список стал бы обходным путём к чужим папкам.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        vis, vparams = access_sql(user)
        if vis is None:
            self._json(404, {"error": "not found"})
            return
        with db() as conn:
            row = conn.execute(
                "SELECT id FROM photos WHERE id = ? AND " + vis,
                [pid] + list(vparams)).fetchone()
            if row is None:
                self._json(404, {"error": "not found"})
                return
            cur = conn.execute(
                "SELECT 1 FROM favorites WHERE user_id = ? AND photo_id = ?",
                (user["id"], pid)).fetchone()
            on = data.get("on")
            want = (not bool(cur)) if on is None else bool(on)
            if want and not cur:
                conn.execute("INSERT OR IGNORE INTO favorites VALUES (?, ?, ?)",
                             (user["id"], pid, time.time()))
            elif not want and cur:
                conn.execute("DELETE FROM favorites WHERE user_id = ? AND photo_id = ?",
                             (user["id"], pid))
            conn.commit()
            count = conn.execute(
                "SELECT COUNT(*) FROM favorites WHERE user_id = ?",
                (user["id"],)).fetchone()[0]
        self._fav_cache = None
        self._json(200, {"id": pid, "fav": bool(want), "count": count})

    def _share_create(self, user):
        data = self._read_json() or {}
        revoke = (data.get("revoke") or "").strip()
        if revoke:
            with db() as conn:
                cur = conn.execute("DELETE FROM shares WHERE token = ? AND created_by = ?",
                                   (revoke, user["id"]))
                conn.commit()
                deleted = cur.rowcount
            self._json(200, {"revoked": bool(deleted), "deleted": deleted})
            return
        raw = (data.get("p") or "").strip()
        real = safe_path(raw)
        if not real or not os.path.isfile(real) or not allowed_path(real, user):
            self._json(404, {"error": "not found"})
            return
        if doc_hidden_path(real):
            self._json(404, {"error": "not found"})
            return
        # скрытое вручную не расшариваем никому, включая тех, у кого есть ссылка
        if hidden_photo_path(real):
            self._json(404, {"error": "not found"})
            return
        token = secrets.token_urlsafe(18)
        now = time.time()
        ttl = SHARE_TTL_DAYS * 86400 if SHARE_TTL_DAYS > 0 else 100 * 365 * 86400
        expires = now + ttl
        name = os.path.basename(real)
        with db() as conn:
            conn.execute("DELETE FROM shares WHERE expires <= ?", (now,))
            # Ссылки на тот же файл от того же пользователя переиспользуем.
            old = conn.execute(
                "SELECT token, expires FROM shares WHERE path = ? AND created_by = ? AND expires > ?"
                " ORDER BY created DESC LIMIT 1", (real, user["id"], now)).fetchone()
            if old:
                token, expires = old["token"], old["expires"]
            else:
                conn.execute(
                    "INSERT INTO shares (token, path, name, created, expires, created_by)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (token, real, name, now, expires, user["id"]))
                conn.commit()
        self._json(200, {"token": token, "name": name, "expires": expires,
                         "url": self._abs("/share/" + token)})

    def _share_info(self, raw, user):
        real = safe_path(raw)
        if not real or not allowed_path(real, user):
            self._json(200, {"shares": []})
            return
        now = time.time()
        with db() as conn:
            rows = conn.execute(
                "SELECT token, created, expires, views FROM shares"
                " WHERE path = ? AND expires > ? ORDER BY created DESC",
                (real, now)).fetchall()
        self._json(200, {"shares": [{"token": r["token"], "url": self._abs("/share/" + r["token"]),
                                     "created": r["created"], "expires": r["expires"],
                                     "views": r["views"]} for r in rows]})

    # ---- гостевые ссылки на альбом ----------------------------------------
    # Замысел: админ (или владелец альбома) делает ссылку вида /g/<токен>.
    # Человек без учётной записи открывает её, смотрит альбом и может дослать
    # свои снимки — они падают в папку «Гости» владельца и сразу в альбом.
    # Токен — единственный ключ: отозвали строку в базе, ссылка мертва.

    def _guest_new_token(self):
        """Токен ссылки: 22 символа без «-» и «_», чтобы жил в адресе как есть."""
        return secrets.token_urlsafe(24).replace("-", "").replace("_", "")[:22]

    def _guest_link_out(self, row):
        base = self._abs("/g/" + row["token"])
        return {
            "token": row["token"],
            "album_id": row["album_id"],
            "album": row["album_title"] if "album_title" in row.keys() else "",
            "url": base,
            "created": row["created"],
            "expires": row["expires"],
            "upload": bool(row["can_upload"]),
            "password": bool(row["password"]),
            "views": row["views"],
            "uploads": row["uploads"],
        }

    def _guest_lookup(self, token):
        """Строка ссылки или None: нет, отозвана, просрочена."""
        token = (token or "").strip()
        if not token or len(token) > 64:
            return None
        with db() as conn:
            row = conn.execute(
                "SELECT l.*, a.title AS album_title FROM album_links l"
                " JOIN albums a ON a.id = l.album_id"
                " WHERE l.token = ?", (token,)).fetchone()
        if row is None:
            return None
        if row["expires"] and float(row["expires"]) < time.time():
            return None
        return row

    def _guest_cookie_val(self, row):
        """Значение куки «пароль введён»: зависит от токена и хеша пароля.

        Отдельного секрета не нужно: хеш пароля и так никому не известен,
        а при смене пароля старая кука сама перестаёт подходить.
        """
        raw = (row["token"] + "|" + (row["password"] or "")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:40]

    def _guest_allowed(self, row):
        """Пускать ли к содержимому: без пароля — всегда, с паролем — по куке."""
        if not row["password"]:
            return True
        return secrets.compare_digest(self._cookie("gal_guest") or "",
                                      self._guest_cookie_val(row))

    def _guest_can_edit_album(self, user, album_id):
        """Право делать ссылку: админ или владелец альбома."""
        with db() as conn:
            row = conn.execute("SELECT owner_id FROM albums WHERE id = ?",
                               (album_id,)).fetchone()
        if row is None:
            return None
        if user["is_admin"] or (row["owner_id"] is not None and
                                int(row["owner_id"]) == int(user["id"])):
            return row
        return False

    def _guest_link_create(self, user):
        """POST /api/admin/album/link — новая ссылка на альбом."""
        data = self._read_json() or {}
        try:
            album_id = int(data.get("album_id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен album_id"})
            return
        own = self._guest_can_edit_album(user, album_id)
        if own is None:
            self._json(404, {"error": "альбом не найден"})
            return
        if own is False:
            self._json(403, {"error": "это не ваш альбом"})
            return
        days = data.get("days")
        expires = None
        if days is not None and str(days).strip() != "":
            try:
                days = int(days)
            except (TypeError, ValueError):
                self._json(400, {"error": "срок — целое число дней"})
                return
            if days < 0 or days > 3650:
                self._json(400, {"error": "срок от 0 до 3650 дней"})
                return
            if days > 0:
                expires = time.time() + days * 86400
        pwd = data.get("password")
        pwd = str(pwd).strip() if pwd is not None else ""
        hashed = auth.hash_password(pwd) if pwd else None
        can_upload = 1 if data.get("upload") in (None, True, 1, "1", "true") else 0
        token = self._guest_new_token()
        with db() as conn:
            conn.execute(
                "INSERT INTO album_links (token, album_id, created, expires, password,"
                " can_upload, created_by) VALUES (?,?,?,?,?,?,?)",
                (token, album_id, time.time(), expires, hashed, can_upload,
                 int(user["id"])))
            conn.commit()
            row = conn.execute(
                "SELECT l.*, a.title AS album_title FROM album_links l"
                " JOIN albums a ON a.id = l.album_id WHERE l.token = ?",
                (token,)).fetchone()
        out = self._guest_link_out(row)
        out["ok"] = True
        self._json(200, out)

    def _guest_link_list(self, user, query):
        """GET /api/admin/album/link?album_id=N — ссылки одного альбома."""
        try:
            album_id = int((query.get("album_id", ["0"])[0] or "0"))
        except ValueError:
            album_id = 0
        if not album_id:
            self._json(400, {"error": "нужен album_id"})
            return
        own = self._guest_can_edit_album(user, album_id)
        if own is None:
            self._json(404, {"error": "альбом не найден"})
            return
        if own is False:
            self._json(403, {"error": "это не ваш альбом"})
            return
        with db() as conn:
            rows = conn.execute(
                "SELECT l.*, a.title AS album_title FROM album_links l"
                " JOIN albums a ON a.id = l.album_id"
                " WHERE l.album_id = ? ORDER BY l.created DESC",
                (album_id,)).fetchall()
        items = [self._guest_link_out(r) for r in rows]
        self._json(200, {"ok": True, "album_id": album_id, "items": items,
                         "links": items})

    def _guest_link_revoke(self, user):
        """POST /api/admin/album/link/revoke — ссылка перестаёт работать."""
        data = self._read_json() or {}
        token = str(data.get("token") or "").strip()
        if not token:
            self._json(400, {"error": "нужен token"})
            return
        with db() as conn:
            row = conn.execute("SELECT album_id FROM album_links WHERE token = ?",
                               (token,)).fetchone()
            if row is None:
                self._json(404, {"error": "ссылка не найдена"})
                return
            own = self._guest_can_edit_album(user, int(row["album_id"]))
            if own is False:
                self._json(403, {"error": "это не ваш альбом"})
                return
            conn.execute("DELETE FROM album_links WHERE token = ?", (token,))
            conn.commit()
        self._json(200, {"ok": True, "token": token})

    def _guest_photos(self, album_id, limit, offset):
        with db() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM album_photos WHERE album_id = ?",
                (album_id,)).fetchone()[0]
            rows = conn.execute(
                "SELECT p.* FROM album_photos ap JOIN photos p ON p.id = ap.photo_id"
                " WHERE ap.album_id = ?"
                " ORDER BY COALESCE(p.taken, p.mtime) DESC LIMIT ? OFFSET ?",
                (album_id, limit, offset)).fetchall()
        return total, rows

    def _guest_item(self, token, row):
        pid = int(row["id"])
        kind = row["kind"] if "kind" in row.keys() else "photo"
        item = {
            "id": pid,
            "name": row["name"],
            "kind": kind or "photo",
            "ts": row["ts"] if "ts" in row.keys() else None,
            "thumb": "/g/%s/t/%d" % (token, pid),
            "full": "/g/%s/f/%d" % (token, pid),
            "date": self._iso(row["taken"] if "taken" in row.keys() else None),
        }
        if (kind or "photo") == "video":
            item["poster"] = "/g/%s/p/%d" % (token, pid)
        return item

    def _guest_json_lock(self, token):
        """Ответ «нужен пароль» — страница покажет форму."""
        self._json(401, {"error": "нужен пароль", "lock": True, "token": token})

    def _guest_list(self, token, query):
        """GET /api/guest/<токен>/list — фотографии альбома без входа."""
        row = self._guest_lookup(token)
        if row is None:
            self._json(404, {"error": "ссылка недействительна"})
            return
        if not self._guest_allowed(row):
            self._guest_json_lock(token)
            return
        try:
            limit = int((query.get("limit", ["120"])[0] or "120"))
        except ValueError:
            limit = 120
        limit = max(1, min(limit, 200))
        try:
            offset = int((query.get("offset", ["0"])[0] or "0"))
        except ValueError:
            offset = 0
        offset = max(0, offset)
        total, rows = self._guest_photos(int(row["album_id"]), limit, offset)
        items = [self._guest_item(token, r) for r in rows]
        self._json(200, {
            "ok": True,
            "album": {"id": row["album_id"], "title": row["album_title"]},
            "total": total, "limit": limit, "offset": offset,
            "items": items, "photos": items,
            "upload": bool(row["can_upload"]),
        })

    def _guest_unlock(self, token):
        """POST /api/guest/<токен>/unlock — проверка пароля ссылки."""
        row = self._guest_lookup(token)
        if row is None:
            self._json(404, {"error": "ссылка недействительна"})
            return
        data = self._read_json() or {}
        pwd = str(data.get("password") or "")
        if row["password"] and not auth.verify_password(pwd, row["password"]):
            self._json(403, {"error": "неверный пароль"})
            return
        val = self._guest_cookie_val(row)
        body = json.dumps({"ok": True}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Set-Cookie",
                         "gal_guest=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=%d"
                         % (val, 30 * 86400))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _guest_photo_for(self, token, pid):
        """(ссылка, фото) с проверкой, что фото действительно в этом альбоме."""
        row = self._guest_lookup(token)
        if row is None:
            return None, None
        if not self._guest_allowed(row):
            return row, None
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            return row, None
        with db() as conn:
            photo = conn.execute(
                "SELECT p.* FROM album_photos ap JOIN photos p ON p.id = ap.photo_id"
                " WHERE ap.album_id = ? AND p.id = ?",
                (int(row["album_id"]), pid)).fetchone()
        return row, photo

    def _guest_image(self, token, pid, full=False):
        """Картинка для гостевой страницы: превью или полный кадр."""
        row, photo = self._guest_photo_for(token, pid)
        if row is None:
            self._json(404, {"error": "ссылка недействительна"})
            return
        if photo is None:
            self._json(403 if not self._guest_allowed(row) else 404,
                       {"error": "нет доступа"})
            return
        real = photo["path"]
        if not os.path.isfile(real):
            self._json(404, {"error": "not found"})
            return
        if is_video(real):
            if full:
                # Видео отдаём целиком: браузер сам играет его потоком.
                self._serve_file(real)
                return
            data = render_poster(real, TV_THUMB_SIZE)
            if not data:
                # Бывает, что ffmpeg не смог снять кадр: пусть в сетке будет
                # заглушка, а не битая картинка.
                data = placeholder(TV_THUMB_SIZE)
            if data:
                self._send(200, data, "image/jpeg", cache=True)
                return
            self._json(404, {"error": "no poster"})
            return
        data = render(real, TV_FULL_SIZE if full else TV_THUMB_SIZE)
        if data is None:
            placeholder_img = placeholder(TV_THUMB_SIZE)
            if placeholder_img:
                self._send(200, placeholder_img, "image/jpeg", cache=False)
            else:
                self._json(500, {"error": "cannot render"})
            return
        self._send(200, data, "image/jpeg", cache=True)

    def _guest_poster(self, token, pid):
        """Обложка видео для сетки гостевой страницы."""
        row, photo = self._guest_photo_for(token, pid)
        if row is None or photo is None:
            self._json(404 if row is not None else 403, {"error": "нет доступа"})
            return
        data = render_poster(photo["path"], TV_FULL_SIZE)
        if not data:
            data = placeholder(TV_THUMB_SIZE)
        if not data:
            self._json(404, {"error": "no poster"})
            return
        self._send(200, data, "image/jpeg", cache=True)

    def _guest_target_dir(self, row):
        """Куда складывать гостевые файлы: <корень владельца>/Гости/<альбом>.

        Специально внутри личного корня владельца: он сразу видит их в папках,
        и никаких новых прав никому выдавать не нужно.
        """
        owner_id = row["created_by"]
        album_owner = None
        with db() as conn:
            a = conn.execute("SELECT owner_id, title FROM albums WHERE id = ?",
                             (int(row["album_id"]),)).fetchone()
            if a is not None:
                album_owner = a["owner_id"]
                title = a["title"] or "Альбом"
            else:
                title = "Альбом"
            if album_owner is not None:
                owner_id = album_owner
            owner = auth.get_user(conn, int(owner_id)) if owner_id else None
        if owner is None:
            return ""
        base = uploads._base_dir(owner)
        if not base:
            return ""
        home = os.path.dirname(base.rstrip("/")) or base
        safe = re.sub(r"[^\w .\-]+", "_", title, flags=re.UNICODE).strip(" .")[:60]
        return os.path.join(home, "Гости", safe or "Альбом")

    def _guest_upload(self, token):
        """POST /api/guest/<токен>/upload — файл целиком в теле запроса.

        Не multipart: у гостя браузер, а разбор multipart руками — это лишний
        источник ошибок на ровном месте. Имя файла приходит в X-File-Name.
        """
        row = self._guest_lookup(token)
        if row is None:
            self._json(404, {"error": "ссылка недействительна"})
            return
        if not row["can_upload"]:
            self._json(403, {"error": "по этой ссылке загружать нельзя"})
            return
        if not self._guest_allowed(row):
            self._guest_json_lock(token)
            return
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            self._json(400, {"error": "пустой файл"})
            return
        if size > GUEST_MAX_FILE:
            self._json(413, {"error": "файл больше %d МБ"
                                      % (GUEST_MAX_FILE // (1024 * 1024))})
            return
        name = uploads._safe_name(unquote(self.headers.get("X-File-Name") or ""))
        target = self._guest_target_dir(row)
        if not target:
            self._json(500, {"error": "некуда сохранять"})
            return
        try:
            os.makedirs(GUEST_TMP, exist_ok=True)
        except OSError as exc:
            self._json(500, {"error": "нет временной папки: %s" % exc})
            return
        tmp = os.path.join(GUEST_TMP, secrets.token_hex(8) + ".part")
        got = 0
        try:
            with open(tmp, "wb") as fh:
                while got < size:
                    chunk = self.rfile.read(min(1024 * 1024, size - got))
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
        except OSError as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._json(500, {"error": "не принялось: %s" % exc})
            return
        if got != size:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._json(400, {"error": "файл пришёл не целиком",
                             "received": got, "size": size})
            return
        taken = None
        if uploads.TAKEN:
            try:
                taken = uploads.TAKEN(tmp)
            except Exception:
                taken = None
        if not taken:
            taken = time.time()
        day = time.localtime(float(taken))
        dir_path = os.path.join(target, time.strftime("%Y", day),
                                time.strftime("%m", day))
        try:
            os.makedirs(dir_path, exist_ok=True)
            final = uploads._unique_path(dir_path, name)
            shutil.move(tmp, final)
        except OSError as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._json(500, {"error": "не смог положить файл: %s" % exc})
            return
        try:
            os.utime(final, (float(taken), float(taken)))
        except OSError:
            pass
        photo_id = 0
        try:
            with db() as conn:
                photo_id = uploads.UPSERT(conn, final)
                if photo_id:
                    exif_taken = None
                    if uploads.TAKEN:
                        try:
                            exif_taken = uploads.TAKEN(final)
                        except Exception:
                            exif_taken = None
                    if not exif_taken:
                        conn.execute(
                            "UPDATE photos SET taken = ?, taken_fixed = 1 WHERE id = ?",
                            (float(taken), int(photo_id)))
                    conn.execute(
                        "INSERT OR IGNORE INTO album_photos (album_id, photo_id, ts)"
                        " VALUES (?,?,?)",
                        (int(row["album_id"]), int(photo_id), time.time()))
                    conn.execute(
                        "UPDATE album_links SET uploads = uploads + 1 WHERE token = ?",
                        (row["token"],))
                conn.commit()
        except sqlite3.Error as exc:
            self._json(500, {"error": "файл лёг, но база не обновилась: %s" % exc})
            return
        FOLDER_CACHE["ts"] = 0.0
        FOLDER_CACHE["data"].clear()
        ALBUMS_CACHE["ts"] = 0.0
        ALBUMS_CACHE["data"].clear()
        photo = None
        if photo_id:
            with db() as conn:
                photo = conn.execute("SELECT * FROM photos WHERE id = ?",
                                     (int(photo_id),)).fetchone()
        out = {"ok": True, "id": photo_id, "name": name,
               "photo": self._guest_item(token, photo) if photo is not None else None}
        self._json(200, out)

    def _guest_page(self, token):
        """Публичная страница альбома: без входа, только по токену."""
        row = self._guest_lookup(token)
        if row is None:
            page = ("<!DOCTYPE html><html lang=\"ru\"><head><meta charset=\"utf-8\">"
                    "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                    "<title>Ссылка недоступна</title></head>"
                    "<body style=\"font-family:-apple-system,Segoe UI,Roboto,sans-serif;"
                    "background:#0b0d12;color:#e7ecf5;padding:40px;text-align:center\">"
                    "<h1>Ссылка недоступна</h1><p>Её отозвали или истёк срок действия.</p>"
                    "</body></html>")
            self._send(404, page, "text/html; charset=utf-8")
            return
        with db() as conn:
            conn.execute("UPDATE album_links SET views = views + 1 WHERE token = ?",
                         (row["token"],))
            conn.commit()
        title = html_mod.escape(row["album_title"] or "Альбом")
        locked = not self._guest_allowed(row)
        total = 0 if locked else self._guest_photos(int(row["album_id"]), 1, 0)[0]
        page = GUEST_PAGE
        page = page.replace("{{TITLE}}", title)
        page = page.replace("{{TOKEN}}", html_mod.escape(row["token"]))
        page = page.replace("{{COUNT}}", str(total))
        page = page.replace("{{UPLOAD}}", "1" if row["can_upload"] else "0")
        page = page.replace("{{LOCK}}", "1" if locked else "0")
        self._send(200, page, "text/html; charset=utf-8")

    def _share_page(self, token):
        row = self._share_lookup(token)
        if row is None:
            body = ("<!DOCTYPE html><html lang=\"ru\"><head><meta charset=\"utf-8\">"
                    "<title>Ссылка недоступна</title></head><body style=\"font-family:sans-serif;"
                    "padding:40px;background:#0b0d12;color:#e7ecf5\">"
                    "<h1>Ссылка недоступна</h1><p>Фото удалено или срок действия ссылки истёк.</p>"
                    "</body></html>").encode("utf-8")
            self._send(404, body, "text/html; charset=utf-8")
            return
        if not os.path.isfile(row["path"]):
            self._send(404, b"gone", "text/plain; charset=utf-8")
            return
        with db() as conn:
            conn.execute("UPDATE shares SET views = views + 1 WHERE token = ?", (row["token"],))
            conn.commit()
        name = html_mod.escape(row["name"])
        title = html_mod.escape(os.path.splitext(row["name"])[0])
        img = html_mod.escape(self._abs("/share/%s/raw" % row["token"]))
        is_vid = is_video(row["path"])
        media = ("<video src=\"%s\" controls playsinline preload=\"metadata\""
                 " poster=\"/share/%s/poster\"></video>" % (img, html_mod.escape(row["token"]))
                 if is_vid else "<img src=\"%s\" alt=\"%s\">" % (img, name))
        # Проценты одиночные: эта строка подставляется как значение, а не как
        # шаблон, и «100%%» доезжало до браузера буквально — картинка теряла
        # ограничение по высоте и разъезжалась на весь экран.
        css_media = ("video{max-width:100%;max-height:calc(100vh - 130px);"
                     "border-radius:8px;box-shadow:0 20px 60px rgba(0,0,0,.6)}"
                     if is_vid else
                     "img{max-width:100%;max-height:calc(100vh - 130px);object-fit:contain;"
                     "border-radius:8px;box-shadow:0 20px 60px rgba(0,0,0,.6)}")
        page = """<!DOCTYPE html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<meta property="og:type" content="website">
<meta property="og:title" content="%(title)s">
<meta property="og:description" content="Фотография · %(name)s">
<meta property="og:image" content="%(img)s">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="%(img)s">
<style>
 html,body{margin:0;height:100%%;background:#0b0d12;color:#e7ecf5;
   font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif}
 body{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:18px;box-sizing:border-box}
 %(css_media)s
 .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;justify-content:center}
 a.btn{color:#0b0d12;background:#8fb6ff;text-decoration:none;padding:9px 16px;border-radius:9px;font-size:14px;font-weight:600}
 a.ghost{color:#cfd6e4;text-decoration:none;font-size:13px;opacity:.75}
 .cap{font-size:13px;color:#93a0b8;text-align:center;word-break:break-word}
</style></head><body>
%(media)s
<div class="cap">%(name)s</div>
<div class="row">
  <a class="btn" href="/share/%(token)s/download">Скачать</a>
  <a class="ghost" id="openApp" href="/login">Открыть галерею</a>
</div>
<script>
// «Открыть галерею» на Android сначала пробует приложение: intent://
// понимает Chrome и большинство андроид-браузеров, а browser_fallback_url
// вернёт на веб, если приложения нет. На остальных платформах — обычная ссылка.
document.getElementById('openApp').addEventListener('click', function (e) {
  if (!/android/i.test(navigator.userAgent)) { return; }
  e.preventDefault();
  var fallback = location.origin + '/login';
  var intent = 'intent://open#Intent;scheme=gallerymobile;package=ru.volk.gallerymobile'
    + ';S.browser_fallback_url=' + encodeURIComponent(fallback) + ';end';
  var timer = setTimeout(function () { location.href = fallback; }, 1200);
  document.addEventListener('visibilitychange', function () { clearTimeout(timer); });
  location.href = intent;
});
</script>
</body></html>""" % {"title": title, "name": name, "img": img, "media": media,
                "css_media": css_media, "token": html_mod.escape(row["token"])}
        self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")

    def _share_poster(self, token):
        """Кадр-обложка видео для публичной страницы (не сам файл)."""
        row = self._share_lookup(token)
        if row is None or not os.path.isfile(row["path"]):
            self._send(404, b"gone", "text/plain; charset=utf-8")
            return
        data = render_poster(row["path"], PREVIEW_SIZE)
        if not data:
            data = b""
            self._send(404, b"no poster", "text/plain; charset=utf-8")
            return
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except OSError:
                pass

    def _share_image(self, token, download=False):
        row = self._share_lookup(token)
        if row is None or not os.path.isfile(row["path"]):
            self._json(404, {"error": "not found"})
            return
        if download:
            real = row["path"]
            name = os.path.basename(real)
            ext = os.path.splitext(real)[1].lower()
            ctype = CTYPES.get(ext, "application/octet-stream")
            if ctype.startswith("video/"):
                ctype = "application/octet-stream"
            try:
                size = os.path.getsize(real)
                fh = open(real, "rb")
            except OSError:
                self._json(404, {"error": "not found"})
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition",
                             "attachment; filename*=UTF-8''%s" % urlquote(name))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                try:
                    while True:
                        chunk = fh.read(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                except OSError:
                    pass
                finally:
                    fh.close()
            else:
                fh.close()
            return
        if not download and is_video(row["path"]):
            # Видео по публичной ссылке отдаём файлом: браузер сам его проиграет,
            # а обложка-кадр тут только мешала бы.
            self._serve_file(row["path"])
            return
        data = render(row["path"], PREVIEW_SIZE)
        if data is None:
            data = placeholder(PREVIEW_SIZE)
        if data is None:
            self._json(500, {"error": "cannot render"})
            return
        self._send(200, data, "image/jpeg", cache=True)

    def _tree(self, parent):
        """Список подпапок в корнях — для выбора прав в админке."""
        parent = parent or ""
        if parent:
            real = safe_path(parent)
            if not real or not os.path.isdir(real):
                return {"parent": parent, "folders": []}
            bases = [real]
        else:
            bases = list(ROOTS)
        out = []
        for base in bases:
            try:
                subs = sorted(d for d in os.listdir(base)
                              if os.path.isdir(os.path.join(base, d))
                              and d not in SKIP_DIRS and not d.startswith("."))
            except OSError:
                subs = []
            for name in subs:
                out.append(os.path.join(base, name))
        return {"parent": parent, "folders": out}

    def _admin_roots(self, admin):
        """Добавить/удалить путь из корней сканирования нельзя на лету (нужен рестарт),
        поэтому отдаём просто подтверждение — оставлено как заготовка."""
        self._json(200, {"all_roots": ROOTS})

    # ---- мобильное приложение
    @staticmethod
    def _app_path():
        return os.path.join(APP_DIR, APP_APK)

    def _app_version(self):
        """Паспорт APK: версия, размер, дата. Врать не умеем — нет файла, нет и версии."""
        full = self._app_path()
        if not os.path.isfile(full):
            return {"ok": False, "version": "", "size": 0, "url": "/app.apk"}
        meta = {}
        mpath = os.path.join(APP_DIR, APP_META)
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

    def _admin_app_upload(self, user):
        """Выложить новую сборку: тело запроса — сам APK, версия — в заголовках.

        Так публикация с ПК — один curl без ssh, base64 и docker cp:
        сокет на NAS, файл сразу там, где его читает /app.apk.
        """
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            self._json(400, {"error": "пустое тело: нужен .apk"})
            return
        if size > 200 * 1024 * 1024:
            self._json(413, {"error": "файл больше 200 МБ"})
            return
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = self._app_path() + ".part"
        left = size
        with open(tmp, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(256 * 1024, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left != 0:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._json(400, {"error": "файл оборвался на %d байт" % left})
            return
        os.replace(tmp, self._app_path())
        meta = {
            "version": (self.headers.get("X-App-Version") or "").strip()[:32],
            "versionCode": (self.headers.get("X-App-Code") or "").strip()[:12],
            "size": size,
            "uploaded": int(time.time()),
            "by": user.get("username", ""),
        }
        with open(os.path.join(APP_DIR, APP_META), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False)
        print("APK обновлён:", meta, flush=True)
        self._json(200, dict(ok=True, **meta))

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
        full = os.path.join(STATIC_DIR, name)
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
                   "/login": "login.html", "/login.html": "login.html"}
        name = mapping.get(path)
        if not name:
            self._json(404, {"error": "not found"})
            return
        full = os.path.join(STATIC_DIR, name)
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
    os.makedirs(CACHE_DIR, exist_ok=True)
    with db() as conn:
        auth.ensure_admin(conn, log=lambda m: print(m, flush=True))
    threading.Thread(target=scan_loop, daemon=True).start()
    if FRAME_WARM:
        threading.Thread(target=warm_frames, daemon=True).start()
    if POSTER_WARM:
        threading.Thread(target=warm_posters, daemon=True).start()
    if PROXY_WARM:
        threading.Thread(target=warm_proxies, daemon=True).start()
    if PRUNE_EVERY > 0:
        threading.Thread(target=prune_loop, daemon=True).start()
    threading.Thread(target=geo_loop, daemon=True).start()
    threading.Thread(target=trash_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("gallery listening on :%d, roots=%s" % (PORT, ROOTS), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
