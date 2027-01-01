"""Общая обвязка тестов галереи.

Идея: каждый прогон поднимает НАСТОЯЩИЙ app.py — тот же файл, что уезжает в
контейнер, — но на временной базе, временном дереве фото и свободном порту.
Ничего общего с боевыми данными: после теста каталог стирается.

Зачем так, а не «дёргать функции напрямую»: половина багов, которые мы ловили
руками в чате, жила в связке «маршрут + права + ответ». Юнит-тест на функцию
такое не поймает.
"""
import contextlib
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
sys.path.insert(0, SRC)

ADMIN_PASS = "adminpass1"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def make_photo(path, color, size=(64, 48), mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", size, color).save(path, "JPEG")
    if mtime:
        # Даты съёмки в EXIF нет — сканер возьмёт mtime, поэтому ставим его сами,
        # иначе все тестовые фото попадают в сегодняшний год.
        os.utime(path, (mtime, mtime))
    return path


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Редирект нужен как ответ, а не как переход: / и /admin отвечают 302."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    """Крошечный HTTP-клиент с cookie-сессией: без requests, только stdlib."""

    def __init__(self, base):
        self.base = base
        self.cookie = ""
        self._opener = urllib.request.build_opener(_NoRedirect)

    def raw(self, path, method="GET", body=None, headers=None, follow=True):
        url = self.base + path
        data = None
        hdrs = dict(headers or {})
        if body is not None:
            if isinstance(body, (bytes, bytearray)):
                # Сырое тело — для приёма кусков файла (application/octet-stream).
                data = bytes(body)
                hdrs.setdefault("Content-Type", "application/octet-stream")
            else:
                data = json.dumps(body).encode()
                hdrs["Content-Type"] = "application/json"
        if self.cookie:
            hdrs["Cookie"] = self.cookie
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            opener = urllib.request.urlopen if follow else self._opener.open
            with opener(req, timeout=15) as r:
                payload = r.read()
                for k, v in r.headers.items():
                    if k.lower() == "set-cookie":
                        self.cookie = v.split(";")[0]
                return r.status, payload, dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def get(self, path, **kw):
        return self.raw(path, **kw)

    def post(self, path, body=None, **kw):
        return self.raw(path, "POST", body if body is not None else {}, **kw)

    def json(self, path, method="GET", body=None):
        code, payload, _ = self.raw(path, method, body)
        try:
            return code, json.loads(payload.decode("utf-8"))
        except Exception:
            return code, None

    def login(self, user, password):
        code, data = self.json("/api/login", "POST", {"username": user, "password": password})
        return code, data


class Sql:
    """Прямой доступ к базе тестового сервера.

    Половина интересного в галерее случается не по HTTP: лица, события,
    дубликаты и заметки пишет индексатор на PC, а сервер только читает.
    Чтобы проверить чтение, данные надо положить самому — отсюда этот класс.
    """

    def __init__(self, path):
        self.path = path

    @contextlib.contextmanager
    def conn(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def run(self, sql, params=()):
        with self.conn() as conn:
            cur = conn.execute(sql, params)
            return cur.lastrowid

    def rows(self, sql, params=()):
        with self.conn() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def one(self, sql, params=()):
        rows = self.rows(sql, params)
        return rows[0] if rows else None

    def value(self, sql, params=()):
        row = self.one(sql, params)
        return None if row is None else list(row.values())[0]


class SearchStub:
    """Заглушка сервиса смыслового поиска (packages/search).

    Тот живёт на PC и в тестах недоступен, но именно вокруг него висят
    самые хитрые ветки: «нашлось мало — добираем соседями», «нет похожего —
    текстовый откат», «сервис молчит — предупреждение в ответе».
    Заглушка отвечает по протоколу и умеет быть сломанной по команде.
    """

    def __init__(self):
        self.port = free_port()
        self.url = "http://127.0.0.1:%d" % self.port
        self.healthy = True
        self.search = []        # [{photo_id, score, cos}] для /search
        self.similar = []       # то же для /similar
        self.dups = []          # [{ids: [...], score: 0.9}]
        self.scores = []        # [[photo_id, score]] — ответ /train_trash
        self.bodies = []        # что именно просили — для проверки разбора
        self.calls = []
        self.headers = []       # заголовки запросов: проверяем секрет сервиса
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, payload):
                body = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                stub.calls.append(("GET", self.path, None))
                stub.headers.append(dict(self.headers))
                if self.path == "/health":
                    if not stub.healthy:
                        return self._send(503, {"ok": False})
                    return self._send(200, {"ok": True, "photos": 6})
                return self._send(404, {"error": "нет такого"})

            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(size) if size else b"{}"
                try:
                    body = json.loads(raw.decode("utf-8"))
                except Exception:
                    body = {}
                stub.calls.append(("POST", self.path, body))
                stub.bodies.append(body)
                stub.headers.append(dict(self.headers))
                if not stub.healthy:
                    return self._send(503, {"error": "лежит"})
                if self.path == "/search":
                    hits = stub.search
                elif self.path == "/similar":
                    hits = stub.similar
                elif self.path == "/dups":
                    return self._send(200, {"groups": stub.dups})
                elif self.path == "/train_trash":
                    return self._send(200, {"ok": True, "trained": len(stub.search),
                                            "scores": stub.scores,
                                            "stats": {"pos": 3, "neg": 1},
                                            "ms": 11})
                else:
                    return self._send(404, {"error": "нет такого"})
                k = int(body.get("k") or 0)
                out = hits[:k] if k else hits
                top1 = max([h.get("score") or 0 for h in out]) if out else None
                return self._send(200, {"results": out, "top1": top1, "ms": 7})

        # класс обработчика запоминаем: up() поднимает сервер заново после down()
        self._handler_cls = Handler
        self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port), self._handler_cls)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def down(self):
        """Сервис выключен: порт закрыт, как будто PC уснул."""
        if self.httpd is None:
            return
        self.httpd.shutdown()
        self.httpd.server_close()
        self.httpd = None

    def up(self):
        """Поднять сервис обратно на тот же адрес (клиент уже смотрит туда)."""
        if self.httpd is not None:
            return
        # порт мог уйти другому процессу: тогда ищем свободный, но адрес
        # сервера неизменен — поэтому поднимаемся на прежнем, с повтором
        for _ in range(50):
            try:
                self.httpd = ThreadingHTTPServer(("127.0.0.1", self.port),
                                                self._handler_cls)
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("не удалось занять порт %d снова" % self.port)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        if self.httpd is None:
            return
        self.httpd.shutdown()
        self.httpd.server_close()
        self.httpd = None


@contextlib.contextmanager
def boot_server(search_url="", extra_env=None, extra_photos=None):
    """Поднять настоящий сервер на временной базе и дереве фото.

    `search_url` — адрес заглушки смыслового поиска; без него семантика
    выключена, как на машине без PC. `extra_photos` — дополнительные файлы
    в дереве фото: список пар (путь от корня photos, цвет или байты).
    """
    tmp = tempfile.mkdtemp(prefix="gallery-test-")
    photos = os.path.join(tmp, "photos")
    # Личный корень админа и второго пользователя: ACL проверять обязательно.
    admin_root = os.path.join(photos, "vova")
    other_root = os.path.join(photos, "ksusha")
    stamp = 1715300000  # 2024-05-10
    for i, color in enumerate([(200, 30, 30), (30, 200, 30), (30, 30, 200)]):
        make_photo(os.path.join(admin_root, "2024", "05", "p%d.jpg" % i), color, mtime=stamp)
        make_photo(os.path.join(other_root, "2024", "05", "k%d.jpg" % i), (120, 120, i), mtime=stamp)
    # Пустая папка и файл не-картинка: сканер не должен падать и не должен их есть.
    os.makedirs(os.path.join(admin_root, "пусто"), exist_ok=True)
    with open(os.path.join(admin_root, "note.txt"), "w") as f:
        f.write("не картинка")
    for rel, value in (extra_photos or []):
        full = os.path.join(photos, rel)
        if isinstance(value, (bytes, bytearray)):
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as fh:
                fh.write(bytes(value))
        else:
            make_photo(full, value)

    port = free_port()
    env = dict(os.environ)
    env.update({
        "PORT": str(port),
        "PHOTO_DB": os.path.join(tmp, "gallery.db"),
        "PHOTO_CACHE": os.path.join(tmp, "cache"),
        "PHOTO_TRASH": os.path.join(tmp, "trash"),
        "DATA_DIR": os.path.join(tmp, "data"),
        # Каждый каталог, куда сервер пишет, — внутри tmp: тест не должен
        # ни читать, ни тем более писать в /data рабочей машины.
        "UPLOAD_TMP": os.path.join(tmp, "upload"),
        "PROXY_DIR": os.path.join(tmp, "proxy"),
        "APP_DIR": os.path.join(tmp, "mobile"),
        "GUEST_TMP": os.path.join(tmp, "guest_tmp"),
        "PHOTO_ROOTS": "%s:%s" % (admin_root, other_root),
        "SEARCH_URL": search_url,   # пусто — семантика выключена, как без PC
        "SCAN_ON_START": "1",
        "PRUNE_EVERY": "0",
        "FRAME_WARM": "0",
        "POSTER_WARM": "0",
        "PROXY_WARM": "0",
        "PYTHONUNBUFFERED": "1",
    })
    env.update(extra_env or {})
    out = open(os.path.join(tmp, "server.log"), "wb")
    env["PYTHONPATH"] = SRC + (":" + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    cmd = [sys.executable, "-m", "gallery"]
    if os.environ.get("GALLERY_COVERAGE") == "1":
        # Honest coverage: the server runs in its own process, so coverage is
        # collected inside it, not in the test process.
        cmd = [sys.executable, "-m", "coverage", "run", "--parallel-mode",
               "--source=" + SRC, "-m", "gallery"]
    proc = subprocess.Popen(cmd, env=env, stdout=out, stderr=subprocess.STDOUT, cwd=ROOT)

    base = "http://127.0.0.1:%d" % port
    ready = False
    for _ in range(120):
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(base + "/health", timeout=2) as r:
                if r.status == 200:
                    ready = True
                    break
        except Exception:
            time.sleep(0.25)
    if not ready:
        proc.kill()
        with open(os.path.join(tmp, "server.log")) as f:
            raise RuntimeError("сервер не поднялся:\n" + f.read()[-3000:])

    # Пользователей заводим напрямую через auth: экран входа здесь не проверяем.
    from gallery import auth
    conn = sqlite3.connect(env["PHOTO_DB"])
    conn.row_factory = sqlite3.Row
    admin = auth.get_user_by_name(conn, "admin")
    auth.update_user(conn, admin["id"], password=ADMIN_PASS)
    other = auth.create_user(conn, "ksusha", "ksushapass1")
    auth.set_roots(conn, other["id"], [other_root]) if isinstance(other, dict) else \
        auth.set_roots(conn, other.id, [other_root])
    conn.commit()
    conn.close()

    srv = type("Srv", (), {})()
    srv.base, srv.tmp, srv.admin_root, srv.other_root = base, tmp, admin_root, other_root
    srv.env, srv.proc, srv.log = env, proc, out
    srv.sql = Sql(env["PHOTO_DB"])
    # Сканер стартует сразу; ждём, пока он увидит шесть картинок.
    client = Client(base)
    client.login("admin", ADMIN_PASS)
    deadline = time.time() + 60
    while time.time() < deadline:
        code, data = client.json("/api/photos?limit=1")
        if code == 200 and (data or {}).get("total", 0) >= 6:
            break
        time.sleep(0.5)
    time.sleep(0.5)

    try:
        yield srv
    finally:
        # Именно SIGINT, а не SIGTERM: по SIGTERM процесс умирает без обработчиков,
        # и coverage не успевает записать данные на диск.
        proc.send_signal(signal.SIGINT)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        out.close()
        if os.environ.get("GALLERY_TEST_KEEP"):
            print("\nвременный каталог оставлен: %s\n" % tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture(scope="module")
def server():
    """Сервер на модуль тестов, а не на весь прогон.

    Половина проверок тут — про удаление, скрытие и правку дат: на общем
    сервере они меняли бы дерево фото соседним файлам, и падал бы не тот
    тест, который сломал. Модуль — цена в пару секунд, зато честные цифры.
    """
    with boot_server() as srv:
        yield srv


@pytest.fixture(scope="module")
def search_stub():
    """Заглушка сервиса поиска на модуль тестов."""
    stub = SearchStub()
    try:
        yield stub
    finally:
        stub.stop()


@pytest.fixture(scope="module")
def sem_server(search_stub):
    """Сервер, у которого есть «PC»: семантика включена и отвечает заглушка.

    Отдельный сервер, а не флаг у общего: включённый поиск меняет форму ответа
    /api/search и /api/me, и старые тесты про выключенную семантику должны
    остаться правдой.
    """
    with boot_server(search_url=search_stub.url) as srv:
        yield srv


@pytest.fixture
def boot_extra():
    """Поднять отдельный сервер с доп. настройками и вернуть (сервер, админ).

    Нужен там, где важна именно настройка окружения (лимиты, секреты): общий
    сервер поднимается один раз на модуль и переопределять её в нём нельзя.
    Серверы гасятся сами в конце теста.
    """
    started = []

    def _boot(**kw):
        cm = boot_server(**kw)
        srv = cm.__enter__()
        started.append(cm)
        return srv, login_admin(srv)

    yield _boot
    for cm in reversed(started):
        cm.__exit__(None, None, None)


@pytest.fixture(scope="module")
def token_sem_server(search_stub):
    """Сервер, у которого сервис поиска закрыт секретом (SEARCH_TOKEN).

    Отдельный сервер: включённый секрет меняет заголовки всех запросов к поиску,
    и проверять это на общем сервере значило бы гадать, кто что послал.
    """
    with boot_server(search_url=search_stub.url,
                     extra_env={"SEARCH_TOKEN": "s3cret"}) as srv:
        yield srv


@pytest.fixture(scope="module")
def token_sem_admin(token_sem_server):
    return login_admin(token_sem_server)


@pytest.fixture(scope="session")
def client_cls():
    """Класс клиента без импорта из conftest: имя модуля не уникально."""
    return Client


def login_admin(srv):
    c = Client(srv.base)
    code, data = c.login("admin", ADMIN_PASS)
    assert code == 200, data
    return c


@pytest.fixture(scope="module")
def admin(server):
    return login_admin(server)


@pytest.fixture(scope="module")
def sem_admin(sem_server):
    return login_admin(sem_server)


@pytest.fixture(scope="module")
def anon(server):
    """Клиент без входа: публичные маршруты и отказы 401/403."""
    return Client(server.base)


@pytest.fixture
def guest(server):
    """Клиент без входа и клиент второго пользователя.

    Не на весь модуль: `logout_all` в соседних тестах гасит сессии
    пользователя, и старая кука уводила бы тест в 401 вместо ответа.
    """
    anon = Client(server.base)
    user = Client(server.base)
    code, data = user.login("ksusha", "ksushapass1")
    assert code == 200, data
    return anon, user
