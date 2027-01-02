"""Вход, выход и своя учётная запись."""

from .. import auth

from .. import runtime as rt











from ..db import db
import json
import os
from ..config import settings
import time
from ..rights import user_roots


class AuthMixin:
    # --------------------------------------------------------- антиперебор ---
    def _throttle(self, key):
        """Можно ли продолжать попытки. False — уже ответили 429.

        Ключ — обычно IP. У гостевых ссылок в него примешивается токен: иначе
        один человек, выбивший себя из лимита, блокировал бы вход соседям
        с того же адреса (а из дома у всех один).
        """
        now = time.time()
        with rt.LOGIN_LOCK:
            hits = [t for t in rt.LOGIN_FAILS.get(key, []) if now - t < rt.LOGIN_WINDOW]
            rt.LOGIN_FAILS[key] = hits
            if len(hits) >= rt.LOGIN_MAX_FAILS:
                wait = int(rt.LOGIN_WINDOW - (now - hits[0])) + 1
                self._json(429, {"error": "Слишком много попыток. Подождите %d с." % wait})
                return False
        return True

    @staticmethod
    def _throttle_fail(key):
        with rt.LOGIN_LOCK:
            rt.LOGIN_FAILS.setdefault(key, []).append(time.time())

    @staticmethod
    def _throttle_ok(key):
        with rt.LOGIN_LOCK:
            rt.LOGIN_FAILS.pop(key, None)

    def _login(self):
        data = self._read_json() or {}
        username = (data.get("username") or "").strip()
        password = data.get("password") or ""
        remember = bool(data.get("remember"))

        ip = self._client_ip()
        if not self._throttle(ip):
            return

        def failed():
            self._throttle_fail(ip)
            time.sleep(0.4)  # ровный темп на перебор паролей
            self._json(401, {"error": "Неверный логин или пароль"})

        with db() as conn:
            user = auth.get_user_by_name(conn, username)
            stored = conn.execute(
                "SELECT pass_hash FROM users WHERE username = ? COLLATE NOCASE",
                (username,)).fetchone()
            ok = bool(stored) and auth.verify_password(password, stored[0])
            if not ok or user is None or user["disabled"]:
                failed()
                return
            self._throttle_ok(ip)
            token, ttl = auth.create_session(
                conn, user["id"], remember=remember,
                ua=self.headers.get("User-Agent", ""),
                ip=ip)
            payload = {"user": user, "roots": user_roots(user),
                       "all_roots": rt.ROOTS if user["is_admin"] else [],
                       "can_scan": user["is_admin"],
                       "must_change": bool(user.get("must_change")),
                       # нативному клиенту кука неудобна — отдаём сам токен
                       "token": token, "expires_in": ttl}
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", self._set_cookie(token, ttl, remember))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _save_prefs(self, user):
        """Личные настройки: пока только режим поиска."""
        data = self._read_json() or {}
        mode = data.get("search_mode")
        if mode not in ("auto", "button"):
            self._json(400, {"error": "search_mode: auto или button"})
            return
        with db() as conn:
            auth.update_user(conn, user["id"], search_mode=mode)
        self._json(200, {"ok": True, "search_mode": mode})

    def _client_log(self, user):
        """Принять текст ошибки с телефона и дописать его в файл на сервере."""
        log_path = os.path.join(settings.data_dir, "client_log.txt")
        try:
            data = self._read_json()
        except Exception:
            data = None
        if not isinstance(data, dict):
            return self._json(400, {"error": "нет данных"})
        text = str(data.get("text") or "")[:20000]
        if not text.strip():
            return self._json(400, {"error": "пусто"})
        line = "\n===== %s · %s (id %s) =====\n%s\n" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), user.get("username"),
            user.get("id"), text)
        try:
            os.makedirs(settings.data_dir, exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line)
            # файл не должен расти бесконечно: держим последние ~512 КБ
            if os.path.getsize(log_path) > 512 * 1024:
                with open(log_path, "r", encoding="utf-8",
                          errors="replace") as f:
                    tail = f.read()[-262144:]
                with open(log_path, "w", encoding="utf-8") as f:
                    f.write(tail)
        except OSError as exc:
            return self._json(500, {"error": "не записалось: %s" % exc})
        self._json(200, {"ok": True})

    def _client_log_read(self, query):
        """Последние строки журнала с телефонов (?tail=8000, максимум 64 КБ)."""
        try:
            tail = int(query.get("tail", ["8000"])[0])
        except (TypeError, ValueError):
            tail = 8000
        tail = max(500, min(tail, 65536))
        log_path = os.path.join(settings.data_dir, "client_log.txt")
        try:
            with open(log_path, "r", encoding="utf-8",
                      errors="replace") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - tail))
                text = f.read()
        except OSError:
            text = ""
        self._json(200, {"text": text, "bytes": len(text)})

    def _change_password(self, user):
        data = self._read_json() or {}
        old = data.get("old") or ""
        new = data.get("new") or ""
        # Старый пароль здесь проверяется, значит его тоже можно перебирать.
        # Лимит по адресу и учётке: восемь попыток в минуту, как у входа.
        key = "passwd:%s:%s" % (self._client_ip(), user["id"])
        if not self._throttle(key):
            return
        with db() as conn:
            row = conn.execute("SELECT pass_hash FROM users WHERE id = ?",
                               (user["id"],)).fetchone()
            if not row or not auth.verify_password(old, row[0]):
                self._throttle_fail(key)
                time.sleep(0.4)
                self._json(400, {"error": "Текущий пароль неверен"})
                return
            self._throttle_ok(key)
            try:
                auth.update_user(conn, user["id"], password=new)
            except ValueError as exc:
                self._json(400, {"error": str(exc)})
                return
            # Пароль сменился — временный больше не нужен.
            auth.update_user(conn, user["id"], must_change=False)
            # сессии сброшены — выдаём новую, чтобы текущий браузер не вылетел
            token, ttl = auth.create_session(
                conn, user["id"], remember=True,
                ua=self.headers.get("User-Agent", ""),
                ip=self._client_ip())
        body = json.dumps({"ok": True, "token": token, "expires_in": ttl},
                          ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Set-Cookie", self._set_cookie(token, ttl, True))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
