"""Приём фото и видео с телефонов.

Идея: телефон — источник, сервер — хранилище, PC — индексатор. Клиент читает
MediaStore, отсеивает уже залитое по хешу и шлёт файл кусками; сервер проверяет
права и квоту, дедуплицирует по sha256, раскладывает по дате съёмки в личный
каталог пользователя и заводит строку в `photos` — дальше обычный скан/индексатор.

Куда кладём: `<корень пользователя>/phone/<ГГГГ>/<ММ>/<имя>`. Внутри корня —
значит ACL, фильтры, поиск и альбомы работают без отдельной ветки.

Ручки (все POST, кроме state):
    GET  /api/upload/state   — включено ли, сколько занято, куда льётся
    POST /api/upload/check   — {hashes: []} → что уже есть на сервере
    POST /api/upload/begin   — {name, size, hash, taken?} → id сессии
    POST /api/upload/part    — сырое тело, X-Upload-Id и X-Offset
    POST /api/upload/done    — {id} → проверка хеша, перенос, строка в photos
    POST /api/upload/abort   — {id} → выбросить недоделанное

Почему кусками: обрыв на 500-м фото не должен начинать всё заново, а мобильная
сеть умирает регулярно.
"""
import hashlib
import os
import re
import shutil
import sqlite3
import time
import uuid

# Заполняется из app.py: список корней, читалка метаданных и вставка в photos.
ROOTS = []
TAKEN = None
UPSERT = None

from .config import settings

TMP_DIR = settings.upload_tmp
DEFAULT_QUOTA = 20 * 1024 ** 3          # 20 ГБ на человека, пока не сказано иное
MAX_FILE = 8 * 1024 ** 3                # больше 8 ГБ с телефона не бывает
MAX_PART = 64 * 1024 ** 2               # один кусок — не больше 64 МБ
SESSION_TTL = 6 * 3600                  # брошенная сессия живёт 6 часов


def ensure_schema(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS upload_files (
               hash TEXT PRIMARY KEY,
               path TEXT NOT NULL,
               size INTEGER NOT NULL,
               photo_id INTEGER,
               created REAL NOT NULL
           )"""
    )
    # Кто из пользователей «владеет» файлом. Одно и то же фото с двух телефонов
    # лежит на диске один раз, а владельцев у него два — как закладки, только
    # наоборот. Отдельная таблица, потому что владельцев много.
    conn.execute(
        """CREATE TABLE IF NOT EXISTS upload_owners (
               hash TEXT NOT NULL,
               user_id INTEGER NOT NULL,
               created REAL NOT NULL,
               PRIMARY KEY (hash, user_id)
           )"""
    )
    # Начатые загрузки. В базе, а не в памяти: рестарт контейнера не должен
    # терять начатые куски.
    conn.execute(
        """CREATE TABLE IF NOT EXISTS upload_sessions (
               id TEXT PRIMARY KEY,
               user_id INTEGER NOT NULL,
               name TEXT NOT NULL,
               size INTEGER NOT NULL,
               hash TEXT NOT NULL,
               taken REAL,
               dir TEXT NOT NULL,
               received INTEGER NOT NULL DEFAULT 0,
               created REAL NOT NULL,
               done INTEGER NOT NULL DEFAULT 0
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_upload_owners_user"
                 " ON upload_owners(user_id)")
    conn.commit()


# ------------------------------------------------------------------ пути ---
def _safe_name(name):
    base = os.path.basename(str(name or "")).replace("\x00", "")
    base = re.sub(r"[\\/:*?\"<>|\r\n\t]+", "_", base).strip(" .")
    if not base:
        base = "file"
    stem, ext = os.path.splitext(base)
    stem = stem[:80] or "file"
    ext = ext[:12].lower()
    return stem + ext


def _base_dir(user):
    """Личный каталог для загрузок: внутри первого корня пользователя."""
    name = re.sub(r"[^\w.\-]+", "_", user.get("username") or "")[:40]
    if not name:
        name = "u%d" % int(user.get("id") or 0)
    # Корень годится, если лежит внутри разрешённой точки монтирования:
    # /photos/user/test7 — это не отдельный ROOT, но он внутри /photos/user.
    roots = [r for r in (user.get("roots") or [])
             if any(r == base or r.startswith(base + "/") for base in ROOTS)]
    if not roots:
        # Корней нет (новый человек) — кладём в общий пользовательский корень,
        # в подпапку по логину: дальше админ выдаст доступ на неё.
        roots = [r for r in ROOTS if r.rstrip("/").endswith("/user")] or ROOTS[:1]
    if not roots:
        return ""
    root = roots[0]
    parts = [p.lower() for p in root.split("/") if p]
    if name.lower() in parts:
        return os.path.join(root, "phone")
    return os.path.join(root, name, "phone")


def ensure_root(conn, user):
    """Выдать человеку доступ к его личной папке выгрузок.

    Без этого получается обидно: фото уехали на сервер, а в галерее их нет —
    у нового пользователя вообще нет ни одного корня. Даём ровно ту папку,
    куда льём (родителя `phone`), и только её.
    """
    if not _enabled(user):
        return None
    if user.get("roots"):
        # Доступ уже есть — лишних прав не выдаём: внутрь своего корня
        # выгрузка и так попадает.
        return None
    base = _base_dir(user)
    if not base:
        return None
    root = os.path.dirname(base.rstrip("/")) or base
    try:
        from . import auth
        auth.add_root(conn, int(user["id"]), root)
    except Exception:
        return None
    return root


def _display(path):
    """Путь для интерфейса. Оставляем как есть.

    Дерево и фильтр папок работают с настоящими путями (`/photos/...`),
    поэтому «красивый» укороченный путь в карточке админа только путал бы:
    по нему нельзя было бы перейти.
    """
    return path or ""


def _used(conn, user_id):
    row = conn.execute(
        "SELECT COALESCE(SUM(f.size), 0) FROM upload_files f"
        " JOIN upload_owners o ON o.hash = f.hash WHERE o.user_id = ?",
        (user_id,)).fetchone()
    return int(row[0] or 0)


def _enabled(user):
    # Админ может проверять фичу на себе, не выпрашивая галочку у себя же.
    return bool(user.get("phone_upload")) or bool(user.get("is_admin"))


def _quota(user):
    return int(user.get("phone_quota") or 0) or DEFAULT_QUOTA


def _purge(conn):
    """Недоделанные сессии и их куски старше суток — на выброс."""
    old = conn.execute("SELECT id FROM upload_sessions WHERE created < ?",
                       (time.time() - SESSION_TTL,)).fetchall()
    for row in old:
        _drop_part(row["id"])
    conn.execute("DELETE FROM upload_sessions WHERE created < ?",
                 (time.time() - SESSION_TTL,))
    conn.commit()


def _part_path(sid):
    return os.path.join(TMP_DIR, "%s.part" % re.sub(r"[^\w-]+", "", sid))


def _drop_part(sid):
    try:
        os.unlink(_part_path(sid))
    except OSError:
        pass


# ---------------------------------------------------------------- ручки ---
def state(conn, user):
    # Открыл настройки — и доступ к своей папке уже есть: иначе человек
    # включит выгрузку и не найдёт, куда всё это легло.
    ensure_root(conn, user)
    base = _base_dir(user)
    return {
        "enabled": _enabled(user),
        "used": _used(conn, user["id"]),
        "quota": _quota(user),
        "files": conn.execute("SELECT COUNT(*) FROM upload_owners WHERE user_id = ?",
                              (user["id"],)).fetchone()[0],
        "folder": _display(base),
    }


def check(conn, user, data):
    """Что из присланного уже лежит на сервере. Заодно записываем владение."""
    if not _enabled(user):
        return 403, {"error": "Загрузка с телефона выключена"}
    hashes = [str(h or "").lower() for h in (data.get("hashes") or [])][:500]
    hashes = [h for h in hashes if re.match(r"^[0-9a-f]{64}$", h)]
    known = []
    now = time.time()
    for h in hashes:
        row = conn.execute("SELECT path FROM upload_files WHERE hash = ?", (h,)).fetchone()
        if row and os.path.exists(row["path"]):
            known.append(h)
            conn.execute("INSERT OR IGNORE INTO upload_owners (hash, user_id, created)"
                         " VALUES (?,?,?)", (h, user["id"], now))
    conn.commit()
    return 200, {"known": known, "enabled": True}


def begin(conn, user, data):
    if not _enabled(user):
        return 403, {"error": "Загрузка с телефона выключена"}
    # Первый файл — значит пора открыть человеку его папку в галерее.
    ensure_root(conn, user)
    name = _safe_name(data.get("name"))
    try:
        size = int(data.get("size") or 0)
    except (TypeError, ValueError):
        size = 0
    digest = str(data.get("hash") or "").lower()
    if not re.match(r"^[0-9a-f]{64}$", digest):
        raise ValueError("Хеш файла не распознан")
    if size <= 0 or size > MAX_FILE:
        raise ValueError("Размер файла вне допустимого")
    # Уже есть — второй раз не льём.
    row = conn.execute("SELECT photo_id, path FROM upload_files WHERE hash = ?",
                       (digest,)).fetchone()
    if row and os.path.exists(row["path"]):
        conn.execute("INSERT OR IGNORE INTO upload_owners (hash, user_id, created)"
                     " VALUES (?,?,?)", (digest, user["id"], time.time()))
        conn.commit()
        return 200, {"exists": True, "hash": digest, "photo_id": row["photo_id"]}
    free = _quota(user) - _used(conn, user["id"])
    if size > free:
        return 413, {"error": "Не хватает места: осталось %d МБ" % (max(free, 0) // (1024 * 1024)),
                     "used": _used(conn, user["id"]), "quota": _quota(user)}
    _purge(conn)
    # Прошлые попытки этого же файла (обрыв, перезапуск) — на выброс, иначе
    # недолитые куски копятся гигабайтами и место на NAS кончается молча.
    for old in conn.execute(
            "SELECT id FROM upload_sessions WHERE user_id = ? AND hash = ? AND done = 0",
            (user["id"], digest)).fetchall():
        _drop_part(old["id"])
        conn.execute("DELETE FROM upload_sessions WHERE id = ?", (old["id"],))
    conn.commit()
    os.makedirs(TMP_DIR, exist_ok=True)
    sid = uuid.uuid4().hex
    base = _base_dir(user)
    if not base:
        raise ValueError("Некуда сохранять: у пользователя нет каталога")
    taken = None
    try:
        if data.get("taken"):
            taken = float(data.get("taken"))
    except (TypeError, ValueError):
        taken = None
    conn.execute(
        "INSERT INTO upload_sessions (id, user_id, name, size, hash, taken, dir,"
        " received, created) VALUES (?,?,?,?,?,?,?,0,?)",
        (sid, user["id"], name, size, digest, taken, base, time.time()))
    conn.commit()
    _drop_part(sid)
    return 200, {"id": sid, "offset": 0, "name": name, "size": size}


def _ulog(msg):
    """Журнал приёма кусков: без него «файл не доехал» — это гадание.

    Пишем только отказы и обрывы, иначе журнал распухнет на первой же тысяче.
    """
    try:
        with open("/data/upload_log.txt", "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
        if os.path.getsize("/data/upload_log.txt") > 512 * 1024:
            with open("/data/upload_log.txt", "r", encoding="utf-8") as fh:
                tail = fh.read()[-256 * 1024:]
            with open("/data/upload_log.txt", "w", encoding="utf-8") as fh:
                fh.write(tail)
    except OSError:
        pass


def part(handler, conn, user):
    """Приём куска: сырое тело, смещение — в заголовке X-Offset."""
    sid = (handler.headers.get("X-Upload-Id") or "").strip()
    row = conn.execute("SELECT * FROM upload_sessions WHERE id = ?", (sid,)).fetchone()
    if not row or int(row["user_id"]) != int(user["id"]) or row["done"]:
        _ulog("part 404 sid=%s user=%s" % (sid, user["id"]))
        return 404, {"error": "Загрузка не найдена"}
    try:
        length = int(handler.headers.get("Content-Length") or 0)
        offset = int(handler.headers.get("X-Offset") or -1)
    except ValueError:
        return 400, {"error": "Плохие заголовки"}
    if length <= 0 or length > MAX_PART:
        _ulog("part 400 len=%s max=%s sid=%s" % (length, MAX_PART, sid))
        return 400, {"error": "Кусок пустой или слишком большой"}
    if offset != int(row["received"]):
        _ulog("part 409 offset=%s have=%s sid=%s" % (offset, row["received"], sid))
        return 409, {"error": "Смещение не совпало", "received": int(row["received"])}
    if int(row["received"]) + length > int(row["size"]):
        _ulog("part 400 за размером name=%s len=%s received=%s size=%s"
              % (row["name"], length, row["received"], row["size"]))
        return 400, {"error": "Кусок вылезает за размер файла"}
    os.makedirs(TMP_DIR, exist_ok=True)
    path = _part_path(sid)
    before = int(row["received"])
    left = length
    with open(path, "ab") as fh:
        while left > 0:
            chunk = handler.rfile.read(min(left, 1 << 20))
            if not chunk:
                break
            fh.write(chunk)
            left -= len(chunk)
    got = length - left
    if got != length:
        # Недопринятый кусок отрезаем и смещение не двигаем: в файле должны
        # лежать только целиком принятые куски. Раньше хвост оставался, клиент
        # продолжал с чужого смещения — и файл приезжал с другим hash
        # («Файл побился при передаче»).
        try:
            os.truncate(path, before)
        except OSError:
            pass
        conn.execute("UPDATE upload_sessions SET received = ? WHERE id = ?",
                     (before, sid))
        conn.commit()
        _ulog("part 400 обрыв len=%s got=%s sid=%s ua=%s te=%s conn=%s"
              % (length, got, sid,
                 (handler.headers.get("User-Agent") or "")[:40],
                 handler.headers.get("Transfer-Encoding") or "-",
                 handler.headers.get("Connection") or "-"))
        return 400, {"error": "Соединение оборвалось", "received": before}
    conn.execute("UPDATE upload_sessions SET received = received + ? WHERE id = ?",
                 (got, sid))
    conn.commit()
    return 200, {"received": before + got}


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _unique_path(dir_path, name):
    path = os.path.join(dir_path, name)
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(name)
    for i in range(1, 1000):
        cand = os.path.join(dir_path, "%s_%d%s" % (stem, i, ext))
        if not os.path.exists(cand):
            return cand
    return os.path.join(dir_path, "%s_%s%s" % (stem, uuid.uuid4().hex[:6], ext))


def done(conn, user, data):
    sid = str(data.get("id") or "")
    row = conn.execute("SELECT * FROM upload_sessions WHERE id = ?", (sid,)).fetchone()
    if not row or int(row["user_id"]) != int(user["id"]):
        return 404, {"error": "Загрузка не найдена"}
    if row["done"]:
        return 200, {"ok": True, "hash": row["hash"], "exists": True}
    if int(row["received"]) != int(row["size"]):
        _ulog("done 400 не целиком name=%s recv=%s size=%s" % (row["name"], row["received"], row["size"]))
        return 400, {"error": "Файл пришёл не целиком",
                     "received": int(row["received"]), "size": int(row["size"])}
    tmp = _part_path(sid)
    if not os.path.exists(tmp):
        _ulog("done 400 куски потерялись name=%s" % row["name"])
        return 400, {"error": "Куски потерялись, начните заново"}
    digest = _sha256_file(tmp)
    if digest != row["hash"]:
        _ulog("done 400 побился name=%s size=%s hash_файла=%s hash_телефона=%s"
              % (row["name"], row["size"], digest[:12], str(row["hash"])[:12]))
        _drop_part(sid)
        conn.execute("DELETE FROM upload_sessions WHERE id = ?", (sid,))
        conn.commit()
        return 400, {"error": "Файл побился при передаче"}
    # Пока лили, такой файл мог приехать с другого телефона — проверяем ещё раз.
    dup = conn.execute("SELECT photo_id, path FROM upload_files WHERE hash = ?",
                       (digest,)).fetchone()
    if dup and os.path.exists(dup["path"]):
        conn.execute("INSERT OR IGNORE INTO upload_owners (hash, user_id, created)"
                     " VALUES (?,?,?)", (digest, user["id"], time.time()))
        conn.execute("UPDATE upload_sessions SET done = 1 WHERE id = ?", (sid,))
        conn.commit()
        _drop_part(sid)
        return 200, {"ok": True, "exists": True, "hash": digest,
                     "photo_id": dup["photo_id"]}
    taken = row["taken"]
    if not taken and TAKEN:
        try:
            taken = TAKEN(tmp)
        except Exception:
            taken = None
    if not taken:
        taken = os.path.getmtime(tmp)
    day = time.localtime(float(taken))
    dir_path = os.path.join(row["dir"], time.strftime("%Y", day), time.strftime("%m", day))
    os.makedirs(dir_path, exist_ok=True)
    final = _unique_path(dir_path, row["name"])
    try:
        shutil.move(tmp, final)
    except OSError as exc:
        return 500, {"error": "Не смог положить файл: %s" % exc}
    # Дата съёмки должна остаться датой съёмки. Файл, переложенный с телефона,
    # иначе получает mtime «сейчас», и галерея показывает «создано только что»,
    # а лента и полоса годов ставят снимок не на своё место.
    # utime — ДО индексации: строка photos берёт mtime из os.stat.
    try:
        os.utime(final, (float(taken), float(taken)))
    except OSError as exc:
        _ulog("utime не вышел path=%s: %s" % (final, exc))
    photo_id = 0
    try:
        if UPSERT:
            photo_id = UPSERT(conn, final)
        # В самом файле даты нет (скриншот, мессенджер, часть видео). Тогда
        # берём дату с телефона и защищаем её от следующего скана: без EXIF
        # скан записал бы NULL, и в галерее снова всплыла бы дата загрузки.
        if photo_id:
            exif_taken = None
            if TAKEN:
                try:
                    exif_taken = TAKEN(final)
                except Exception:
                    exif_taken = None
            if not exif_taken:
                conn.execute("UPDATE photos SET taken = ?, taken_fixed = 1 WHERE id = ?",
                             (float(taken), photo_id))
        conn.execute("INSERT OR REPLACE INTO upload_files (hash, path, size, photo_id, created)"
                     " VALUES (?,?,?,?,?)",
                     (digest, final, int(row["size"]), photo_id, time.time()))
        conn.execute("INSERT OR IGNORE INTO upload_owners (hash, user_id, created)"
                     " VALUES (?,?,?)", (digest, user["id"], time.time()))
        conn.execute("UPDATE upload_sessions SET done = 1 WHERE id = ?", (sid,))
        conn.commit()
    except sqlite3.Error as exc:
        return 500, {"error": "Файл лёг, но база не обновилась: %s" % exc}
    if os.path.getsize(final) != int(row["size"]):
        return 500, {"error": "Размер после переноса не совпал"}
    return 200, {"ok": True, "hash": digest, "photo_id": photo_id,
                 "path": _display(final), "used": _used(conn, user["id"])}


def abort(conn, user, data):
    sid = str(data.get("id") or "")
    row = conn.execute("SELECT user_id FROM upload_sessions WHERE id = ?", (sid,)).fetchone()
    if row and int(row["user_id"]) == int(user["id"]):
        conn.execute("DELETE FROM upload_sessions WHERE id = ?", (sid,))
        conn.commit()
        _drop_part(sid)
    return 200, {"ok": True}


def handle(handler, conn, user, path):
    """Разводящая для do_POST: путь → функция, ошибки → аккуратный JSON."""
    routes = {
        "/api/upload/check": check,
        "/api/upload/begin": begin,
        "/api/upload/done": done,
        "/api/upload/abort": abort,
    }
    try:
        if path == "/api/upload/part":
            code, payload = part(handler, conn, user)
        elif path in routes:
            data = handler._read_json() or {}
            code, payload = routes[path](conn, user, data)
        else:
            code, payload = 404, {"error": "Нет такой ручки"}
    except ValueError as exc:
        # Без записи такие отказы невидимы: клиент показывает только «HTTP 400».
        _ulog("400 %s: %s" % (path, exc))
        code, payload = 400, {"error": str(exc)}
    except sqlite3.Error as exc:
        code, payload = 500, {"error": "База: %s" % str(exc)[:200]}
    handler._json(code, payload)
