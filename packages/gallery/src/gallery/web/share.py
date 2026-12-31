"""Публичные ссылки на альбомы."""

import html as html_mod
from urllib.parse import quote as urlquote

from .. import runtime as rt
from ..rights import allowed_path
from ..db import db
from ..rights import doc_hidden_path
from ..rights import hidden_photo_path
from ..scanner import is_video
import os
from ..media import placeholder
from ..media import render
from ..media import render_poster
from ..textutil import safe_path
import secrets
import time


class ShareMixin:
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
        ttl = rt.SHARE_TTL_DAYS * 86400 if rt.SHARE_TTL_DAYS > 0 else 100 * 365 * 86400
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
        data = render_poster(row["path"], rt.PREVIEW_SIZE)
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
            ctype = rt.CTYPES.get(ext, "application/octet-stream")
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
        data = render(row["path"], rt.PREVIEW_SIZE)
        if data is None:
            data = placeholder(rt.PREVIEW_SIZE)
        if data is None:
            self._json(500, {"error": "cannot render"})
            return
        self._send(200, data, "image/jpeg", cache=True)
