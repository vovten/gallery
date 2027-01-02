"""Настройки в базе и пороги, которые из них следуют.

Настройки живут в таблице `settings`, но читать их на каждый запрос из SQL
нельзя: экран листается быстрее, чем SQLite отвечает. Поэтому значения
кэшируются на несколько секунд, а запись сразу сбрасывает кэш.
"""

import sqlite3
import time

from .db import db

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
