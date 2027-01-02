"""Выдача файлов: картинки, видео, обложки."""

from .. import runtime as rt
from ..rights import access_sql
from ..rights import allowed_path
from ..rights import can_hide
from ..db import db
from ..rights import doc_hidden_path
from ..rights import hidden_photo_path
import os
import time
from ..media import fast_copy
from ..media import placeholder
from ..media import fix_wait_seconds
from ..media import heavy_info
from ..media import proxy_file
from ..media import video_fix_wait
from ..media import render
from ..media import render_crop
from ..textutil import safe_path
from ..media import video_fix_start
from ..media import video_fix_state


class MediaMixin:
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
            size = rt.TV_FULL_SIZE
        elif path.startswith("/img/tv/thumb/"):
            size = rt.TV_THUMB_SIZE
        elif path.startswith("/img/thumb/"):
            size = rt.THUMB_SIZE
        else:
            size = rt.PREVIEW_SIZE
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
        else:
            heavy, dur = heavy_info(real)
            if heavy:
                # Ролик тяжелее канала телефона: в оригинале он не играет —
                # канал занят целиком, буфер не набирается и клиент висит на
                # «крутилке». Короткий ролик успеваем перекодировать, пока
                # клиент ждёт первый кадр, и отдаём сразу лёгкую копию.
                if video_fix_wait(real, fix_wait_seconds(dur)):
                    real = proxy_file(real)
                else:
                    video_fix_start(real)
        # Ролик с оглавлением в конце иначе не начнёт играть, пока не скачается
        # целиком: отдаём копию с moov в начале (при первом обращении она
        # собирается, потом лежит в кэше).
        fast = fast_copy(real)
        if fast:
            real = fast
        ext = os.path.splitext(real)[1].lower()
        ctype = rt.CTYPES.get(ext, "application/octet-stream")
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
                # Конец за пределами файла — не ошибка клиента, а обычный
                # «дай до конца». Без зажима Content-Length обещал больше
                # байт, чем есть, и плеер ждал их до таймаута.
                end = min(end, size - 1)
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
        # private: файл отдаётся по правам человека, общий кэш (прокси)
        # не должен хранить его и показывать другому.
        self.send_header("Cache-Control", "private, max-age=604800")
        if status == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        if self.command == "HEAD":
            fh.close()
            return
        sent = 0
        began = time.time()
        try:
            fh.seek(start)
            left = length
            while left > 0:
                chunk = fh.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)
                sent += len(chunk)
        except OSError:
            pass
        finally:
            fh.close()
            # Диагностика скорости: сколько байт реально ушло клиенту и за какое
            # время. По этой строке видно, упирается ли телефон в канал или в
            # битрейт ролика.
            if ctype.startswith("video/"):
                took = time.time() - began
                print("video %s -> %s bytes=%d of %d in %.2fs (%.2f MB/s)"
                      % (os.path.basename(real)[:48], self.client_address[0], sent,
                         length, took, sent / 1e6 / took if took > 0 else 0.0),
                      flush=True)

    def _abs(self, path):
        host = self.headers.get("Host") or ("%s:%d" % (self.server.server_address[0],
                                                        self.server.server_address[1]))
        proto = self.headers.get("X-Forwarded-Proto") or "http"
        return "%s://%s%s" % (proto, host, path)

    def _face_cover(self, path, user):
        """Обложка кластера: кроп лица из превью. Без входа не отдаём."""
        raw = path[len("/api/face/cover/"):].strip("/")
        try:
            cid = int(raw)
        except ValueError:
            self._json(404, {"error": "not found"})
            return
        size = rt.THUMB_SIZE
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
