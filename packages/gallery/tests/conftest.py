"""Общая обвязка тестов галереи.

Идея: каждый прогон поднимает НАСТОЯЩИЙ app.py — тот же файл, что уезжает в
контейнер, — но на временной базе, временном дереве фото и свободном порту.
Ничего общего с боевыми данными: после теста каталог стирается.

Зачем так, а не «дёргать функции напрямую»: половина багов, которые мы ловили
руками в чате, жила в связке «маршрут + права + ответ». Юнит-тест на функцию
такое не поймает.
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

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


class Client:
    """Крошечный HTTP-клиент с cookie-сессией: без requests, только stdlib."""

    def __init__(self, base):
        self.base = base
        self.cookie = ""

    def raw(self, path, method="GET", body=None, headers=None):
        url = self.base + path
        data = None
        hdrs = dict(headers or {})
        if body is not None:
            data = json.dumps(body).encode()
            hdrs["Content-Type"] = "application/json"
        if self.cookie:
            hdrs["Cookie"] = self.cookie
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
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


@pytest.fixture(scope="session")
def server():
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

    port = free_port()
    env = dict(os.environ)
    env.update({
        "PORT": str(port),
        "PHOTO_DB": os.path.join(tmp, "gallery.db"),
        "PHOTO_CACHE": os.path.join(tmp, "cache"),
        "PHOTO_TRASH": os.path.join(tmp, "trash"),
        "APP_DIR": os.path.join(tmp, "mobile"),
        "GUEST_TMP": os.path.join(tmp, "guest_tmp"),
        "PHOTO_ROOTS": "%s:%s" % (admin_root, other_root),
        "SEARCH_URL": "",          # семантика выключена: тесты не должны ждать PC
        "SCAN_ON_START": "1",
        "PRUNE_EVERY": "0",
        "FRAME_WARM": "0",
        "POSTER_WARM": "0",
        "PROXY_WARM": "0",
        "PYTHONUNBUFFERED": "1",
    })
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
    import sqlite3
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

    yield srv

    # Именно SIGINT, а не SIGTERM: по SIGTERM процесс умирает без обработчиков,
    # и coverage не успевает записать данные на диск.
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    out.close()
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture(scope="session")
def client_cls():
    """Класс клиента без импорта из conftest: имя модуля не уникально."""
    return Client


@pytest.fixture(scope="session")
def admin(server):
    c = Client(server.base)
    code, data = c.login("admin", ADMIN_PASS)
    assert code == 200, data
    return c


@pytest.fixture(scope="session")
def guest(server):
    """Клиент без входа и клиент второго пользователя."""
    anon = Client(server.base)
    user = Client(server.base)
    code, data = user.login("ksusha", "ksushapass1")
    assert code == 200, data
    return anon, user
