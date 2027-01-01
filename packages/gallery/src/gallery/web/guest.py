"""Гостевые ссылки: просмотр и загрузка без учётной записи."""

import html as html_mod
from urllib.parse import unquote

from .. import runtime as rt
from ..pages import GUEST_PAGE
from .. import auth
from ..db import db
import hashlib
from ..scanner import is_video
import json
import os
from ..media import placeholder
import re
from ..media import render
from ..media import render_poster
import secrets
import shutil
import sqlite3
import threading
import time
from .. import uploads


# Сколько можно залить по одной ссылке за окно. Раньше ограничение было только
# на размер файла: гость с правом загрузки заливал диск гигабайтами за вечер.
# Счёт в памяти — ссылки живут днями, а точность до секунды здесь не нужна;
# перезапуск сервиса счётчик обнуляет, и это осознанно дёшево.
GUEST_UP_FILES = int(os.environ.get("GUEST_UP_FILES") or 100)
GUEST_UP_BYTES = int(os.environ.get("GUEST_UP_BYTES") or 8 * 1024 ** 3)
GUEST_UP_WINDOW = 3600.0
_GUEST_UP = {}
_GUEST_UP_LOCK = threading.Lock()


class GuestMixin:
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
        # Счётчик по паре «токен + адрес»: без него пароль ссылки перебирался
        # со сколь угодно большой скоростью (у входа лимит есть, здесь не было).
        key = "guest:%s:%s" % (row["token"], self._client_ip())
        if not self._throttle(key):
            return
        if row["password"] and not auth.verify_password(pwd, row["password"]):
            self._throttle_fail(key)
            time.sleep(0.4)
            self._json(403, {"error": "неверный пароль"})
            return
        self._throttle_ok(key)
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
            data = render_poster(real, rt.TV_THUMB_SIZE)
            if not data:
                # Бывает, что ffmpeg не смог снять кадр: пусть в сетке будет
                # заглушка, а не битая картинка.
                data = placeholder(rt.TV_THUMB_SIZE)
            if data:
                self._send(200, data, "image/jpeg", cache=True)
                return
            self._json(404, {"error": "no poster"})
            return
        data = render(real, rt.TV_FULL_SIZE if full else rt.TV_THUMB_SIZE)
        if data is None:
            placeholder_img = placeholder(rt.TV_THUMB_SIZE)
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
        data = render_poster(photo["path"], rt.TV_FULL_SIZE)
        if not data:
            data = placeholder(rt.TV_THUMB_SIZE)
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

    def _guest_up_check(self, token, size):
        """(пускать?, сколько минут ждать). Окно — час на ссылку."""
        now = time.time()
        with _GUEST_UP_LOCK:
            if len(_GUEST_UP) > 500:
                for k in [k for k, v in _GUEST_UP.items()
                          if now - v["ts"] > GUEST_UP_WINDOW]:
                    _GUEST_UP.pop(k, None)
            st = _GUEST_UP.get(token)
            if not st or now - st["ts"] > GUEST_UP_WINDOW:
                st = {"ts": now, "files": 0, "bytes": 0}
                _GUEST_UP[token] = st
            if st["files"] >= GUEST_UP_FILES or st["bytes"] + size > GUEST_UP_BYTES:
                left = int((GUEST_UP_WINDOW - (now - st["ts"])) / 60) + 1
                return False, left
            st["files"] += 1
            st["bytes"] += size
            return True, 0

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
        if size > rt.GUEST_MAX_FILE:
            self._json(413, {"error": "файл больше %d МБ"
                                      % (rt.GUEST_MAX_FILE // (1024 * 1024))})
            return
        ok, wait = self._guest_up_check(token, size)
        if not ok:
            self._json(429, {"error": "по этой ссылке загружено слишком много, "
                                      "попробуйте через %d мин" % wait})
            return
        name = uploads._safe_name(unquote(self.headers.get("X-File-Name") or ""))
        target = self._guest_target_dir(row)
        if not target:
            self._json(500, {"error": "некуда сохранять"})
            return
        try:
            os.makedirs(rt.GUEST_TMP, exist_ok=True)
        except OSError as exc:
            self._json(500, {"error": "нет временной папки: %s" % exc})
            return
        tmp = os.path.join(rt.GUEST_TMP, secrets.token_hex(8) + ".part")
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
        rt.FOLDER_CACHE["ts"] = 0.0
        rt.FOLDER_CACHE["data"].clear()
        rt.ALBUMS_CACHE["ts"] = 0.0
        rt.ALBUMS_CACHE["data"].clear()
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
