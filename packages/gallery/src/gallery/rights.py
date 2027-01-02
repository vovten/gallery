"""Права: кому какие фото видны и что с ними можно делать.

Правило одно: путь считается своим, если он внутри личного корня человека
или в общей папке, которую ему открыли. Всё остальное — чужое, и запрос
в базу просто не должен таких строк находить (`visible_sql`, `access_sql`).
Проверки на файловой системе (`allowed_path`) — вторая линия: они ловят
симлинки и «..», которые SQL пропустил бы.
"""

import errno
import os
import shutil
import sqlite3
import time
from datetime import datetime

from . import runtime as rt, uploads
from .db import db
from .textutil import like_prefix
from .settings_store import doc_sql, doc_threshold, docs_hidden, docs_threshold, junk_hidden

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
    if rt.SCAN["running"]:
        exp = int(rt.SCAN.get("expect") or 0)
        if exp <= 0:
            return 0
        return max(1, min(99, int(rt.SCAN["seen"] * 100 / exp)))
    return 100 if rt.SCAN.get("finished") else 0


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
        return list(rt.ROOTS)
    out = []
    for p in user["roots"]:
        for root in rt.ROOTS:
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
        dest_dir = os.path.join(rt.TRASH_DIR, datetime.now().strftime("%Y-%m-%d"))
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
    rt.drop_caches()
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
    """Путь допускается, если это корень или его потомок.

    Сравнение по нормализованному пути: `/photos/user/../чужое` пролетало мимо
    прежней проверки `startswith`, потому что строка формально начиналась с корня.
    Симлинки здесь не разворачиваем — на них своя проверка там, где файл читается.
    """
    if not isinstance(path, str) or not path:
        return False
    norm = os.path.normpath(path)
    if ".." in norm.split(os.sep):
        return False
    for root in rt.ROOTS:
        root = os.path.normpath(root)
        if norm == root or norm.startswith(root.rstrip(os.sep) + os.sep):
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
        if root in rt.ROOTS:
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
