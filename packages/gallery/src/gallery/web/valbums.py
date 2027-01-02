"""Виртуальные альбомы: выборки, которыми делятся."""

from .. import runtime as rt
from ..rights import access_sql
from ..db import db
from ..rights import parse_ids
import time
from ..rights import valbum_can_edit


class ValbumsMixin:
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
        rt.drop_caches()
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
