"""Сканер архива: обход дерева, разбор EXIF, записи в базу.

Сканер ничего не знает про HTTP: его можно запустить из обработчика,
из таймера или из консоли. Всё, что ему нужно, — корни из `runtime`
и соединение с базой, которое он открывает сам на время прохода.
"""

import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timezone

from . import runtime as rt, uploads
from .runtime import (
    GEO,
    SCAN_AT_DEFAULT,
    SCAN_EVERY,
    SCAN_EVERY_DEFAULT,
    SCAN_EVERY_MIN,
    SCAN_MODES,
    SCAN_TZ_DEFAULT,
)
from .db import db
from . import geo as geo_mod
from .geo import _exif_gps
from .settings_store import get_setting, set_setting
from .textutil import fold

try:  # EXIF читаем через PIL; без него остаются дата файла и размеры 0
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

def read_meta(path):
    if is_video(path):
        return probe_video(path)
    if not rt.HAVE_PIL:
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
    root = next((r for r in rt.ROOTS if path.startswith(r + "/")), "")
    rel = os.path.relpath(os.path.dirname(path), root) if root else ""
    meta = read_meta(path)
    kind = "video" if is_video(path) else "photo"
    place = geo_mod.nearest_city(meta.get("lat"), meta.get("lon"))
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
uploads.ROOTS = rt.ROOTS
uploads.TAKEN = lambda p: (read_meta(p) or {}).get("taken")
uploads.UPSERT = upsert_photo


def scan():
    with rt.SCAN_LOCK:
        if rt.SCAN["running"]:
            return False
        rt.SCAN.update(running=True, seen=0, added=0, updated=0, removed=0, errors=0,
                    started=time.time(), finished=None, current="", last_error="")
    try:
        conn = db()
        set_setting(conn, "scan_last", "%.0f" % time.time())
        # Ожидаемый объём — сколько строк уже знаем: новый файл сдвинет счётчик
        # вперёд, поэтому процент подрезаем в [1, 99], а не ждём ровно 100.
        try:
            rt.SCAN["expect"] = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        except sqlite3.Error:
            rt.SCAN["expect"] = 0
        existing = {}
        for row in conn.execute("SELECT path, size, mtime, err FROM photos"):
            existing[row["path"]] = (row["size"], row["mtime"], row["err"])
        seen = set()
        roots = [r for r in rt.ROOTS if os.path.isdir(r)]
        for path in walk_images():
            rt.SCAN["seen"] += 1
            rt.SCAN["current"] = path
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
                rt.SCAN["errors"] += 1
            kind = "video" if is_video(path) else "photo"
            place = geo_mod.nearest_city(meta.get("lat"), meta.get("lon"))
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
                    rt.SCAN["updated"] += 1
                else:
                    rt.SCAN["added"] += 1
            except sqlite3.Error as exc:
                rt.SCAN["last_error"] = str(exc)[:200]
            if rt.SCAN["seen"] % 200 == 0:
                conn.commit()
        conn.commit()
        stale = [p for p in existing if p not in seen]
        for i in range(0, len(stale), 500):
            chunk = stale[i:i + 500]
            rt.SCAN["removed"] += forget_paths(conn, chunk)
        conn.commit()
        conn.close()
    except Exception as exc:  # pragma: no cover
        rt.SCAN["last_error"] = str(exc)[:300]
    finally:
        with rt.SCAN_LOCK:
            rt.SCAN.update(running=False, finished=time.time(), current="")
            rt.drop_caches()
    return True


# Досчёт места съёмки для строк, которые появились до этой фичи. Идёт фоном
# и не мешает никому: EXIF читается по одному файлу, потом пауза. Статус виден
# в админке рядом с расписанием скана.


def geo_loop():
    if not os.path.isfile(geo_mod.CITIES_FILE):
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
            place = geo_mod.nearest_city(lat, lon)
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
    rt.drop_caches()
    return len(ids)


# Полный скан раз в столько секунд (0 — только по кнопке). Уборка сирот дешевле,
# но не замечает новых файлов и не обновляет метаданные.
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


# ----------------------------------------------------------------- scanner ---
def walk_images():
    for root in rt.ROOTS:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d not in rt.SKIP_DIRS and not d.startswith("."))
            for fn in filenames:
                if fn in rt.SKIP_FILE_NAMES or fn.startswith(rt.SKIP_FILE_PREFIXES):
                    continue
                if os.path.splitext(fn)[1].lower() in rt.MEDIA_EXTS:
                    yield os.path.join(dirpath, fn)


def is_video(path):
    return os.path.splitext(path)[1].lower() in rt.VID_EXTS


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
