"""Заметки, избранное и дерево папок."""

from .. import runtime as rt
from ..rights import access_sql
from ..db import db
from ..textutil import fold2
import os
from ..textutil import safe_path
import time


class NotesMixin:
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

    def _tree(self, parent):
        """Список подпапок в корнях — для выбора прав в админке."""
        parent = parent or ""
        if parent:
            real = safe_path(parent)
            if not real or not os.path.isdir(real):
                return {"parent": parent, "folders": []}
            bases = [real]
        else:
            bases = list(rt.ROOTS)
        out = []
        for base in bases:
            try:
                subs = sorted(d for d in os.listdir(base)
                              if os.path.isdir(os.path.join(base, d))
                              and d not in rt.SKIP_DIRS and not d.startswith("."))
            except OSError:
                subs = []
            for name in subs:
                out.append(os.path.join(base, name))
        return {"parent": parent, "folders": out}
