"""Фоновое обслуживание: срок жизни корзины, расписание сканов, чистка.

Всё это работает без HTTP: таймеры зовут те же функции, что и кнопки в
админке, поэтому поведение одинаковое, а тесты не ждут таймер.
"""

import os
import re
import threading
import time

from . import runtime as rt
from .db import db
from .runtime import GEO, PRUNE_EVERY, SCAN_EVERY_MIN, SCAN_TICK, SCAN_TZ_DEFAULT
from .scanner import forget_ids, scan, scan_config, scan_due
from .settings_store import get_setting, set_setting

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
    root = os.path.realpath(rt.TRASH_DIR)
    if not os.path.isdir(root):
        return 0, 0
    for r in rt.ROOTS:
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
    out["scan"] = {k: rt.SCAN.get(k) for k in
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
            if not all(os.path.isdir(r) for r in rt.ROOTS):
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
    with rt.SCAN_LOCK:
        if rt.SCAN["running"]:
            return False
    threading.Thread(target=scan, daemon=True).start()
    return True


def scan_loop():
    if rt.SCAN_ON_START:
        scan()
    if rt.RESCAN_SECONDS > 0:
        while True:
            time.sleep(rt.RESCAN_SECONDS)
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
                if scan_due(cfg) and not rt.SCAN["running"]:
                    scan()
            except Exception as exc:  # pragma: no cover
                print("scan_loop: %s" % exc, flush=True)
            time.sleep(SCAN_TICK)
