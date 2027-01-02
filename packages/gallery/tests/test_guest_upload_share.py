"""Гостевые ссылки с загрузкой и публичные ссылки на файл — сквозные проверки.

Здесь самый дорогой для ошибки участок: файл приходит от человека без учётной
записи, ложится на диск и должен появиться в альбоме владельца. Проверяем весь
путь целиком — от POST до строки в базе и открывающейся картинки.
"""
import io
import json
import os
import urllib.parse

from PIL import Image

JPEG = (b"\xff\xd8", b"\xff\xd9")


def make_jpeg(color=(90, 140, 200), size=(80, 60)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


def make_album(client, title, shared=True):
    code, data = client.json("/api/valbums/create", "POST",
                             {"title": title, "shared": shared})
    assert code == 200, data
    return data["id"] if "id" in data else data["album"]["id"]


def make_link(admin, album, **kw):
    body = {"album_id": album}
    body.update(kw)
    code, data = admin.json("/api/admin/album/link", "POST", body)
    assert code == 200, data
    return data


def upload(client, token, name, payload):
    # Имя файла едет в заголовке, а заголовки — только latin-1: сервер сам
    # раскодирует процентную запись, как это делает браузер.
    code, body, _ = client.raw("/api/guest/%s/upload" % token, "POST", payload,
                               headers={"X-File-Name": urllib.parse.quote(name)})
    try:
        return code, json.loads(body.decode("utf-8"))
    except Exception:
        return code, {}


def rescan(admin, server, expect_path=None):
    """Скан идёт в фоне: дожидаемся, пока файл появится в базе."""
    import time
    admin.json("/api/scan", "POST", {})
    deadline = time.time() + 30
    while time.time() < deadline:
        if expect_path is None:
            return
        if server.sql.value("SELECT id FROM photos WHERE path = ?", (expect_path,)):
            return
        time.sleep(0.2)
    raise AssertionError("сканер не увидел %s" % expect_path)


def one_photo_id(admin, album):
    _, feed = admin.json("/api/photos?valbum=%d&limit=5" % album)
    items = feed.get("items") or []
    assert items, feed
    return items[0]["id"]


# --------------------------------------------------- загрузка гостем альбома ---
def test_guest_upload_full_chain(admin, anon, server):
    """Файл гостя: на диск, в базу, в альбом и обратно картинкой."""
    album = make_album(admin, "Гости-загрузка")
    link = make_link(admin, album)
    token = link["token"]
    assert link["upload"] is True

    payload = make_jpeg()
    code, data = upload(anon, token, "с балкона.jpg", payload)
    assert code == 200, data
    assert data["id"] and data["name"] == "с балкона.jpg"

    # Файл лежит в личном корне владельца, в «Гости/<альбом>/ГГГГ/ММ».
    pid = data["id"]
    row = server.sql.one("SELECT path, taken, kind FROM photos WHERE id = ?", (pid,))
    assert row["kind"] == "photo"
    assert "/Гости/" in row["path"] and row["path"].endswith(".jpg")
    assert os.path.isfile(row["path"])
    with open(row["path"], "rb") as fh:
        assert fh.read().startswith(JPEG[0])

    # Он сразу в альбоме и отдаётся гостю по токену.
    code, listed = anon.json("/api/guest/%s/list" % token)
    assert code == 200
    items = listed.get("items") or listed.get("photos") or []
    assert [i["id"] for i in items] == [pid]
    code, raw, headers = anon.raw(items[0]["thumb"])
    assert code == 200 and headers["Content-Type"].startswith("image/")
    assert raw.startswith(JPEG[0])
    assert anon.raw(items[0]["full"])[0] == 200

    # Счётчик загрузок ссылки вырос, страница считает просмотры.
    assert server.sql.value("SELECT uploads FROM album_links WHERE token = ?",
                            (token,)) == 1
    before = server.sql.value("SELECT views FROM album_links WHERE token = ?", (token,))
    assert anon.raw("/g/" + token)[0] == 200
    assert server.sql.value("SELECT views FROM album_links WHERE token = ?",
                            (token,)) > before


def test_guest_upload_same_name_twice_keeps_both(admin, anon, server):
    album = make_album(admin, "Гости-дубли")
    token = make_link(admin, album)["token"]
    first = upload(anon, token, "IMG_0001.JPG", make_jpeg((10, 20, 30)))
    second = upload(anon, token, "IMG_0001.JPG", make_jpeg((200, 20, 30)))
    assert first[0] == 200 and second[0] == 200
    assert first[1]["id"] != second[1]["id"]
    paths = [r["path"] for r in server.sql.rows(
        "SELECT path FROM photos WHERE id IN (?, ?)",
        (first[1]["id"], second[1]["id"]))]
    assert len(set(paths)) == 2 and all(os.path.isfile(p) for p in paths)


def test_guest_upload_cleans_the_file_name(admin, anon, server):
    """Имя приходит из браузера: путь и управляющие символы недопустимы."""
    album = make_album(admin, "Гости-имена")
    token = make_link(admin, album)["token"]
    code, data = upload(anon, token, "../../etc/снимок?.jpg", make_jpeg())
    assert code == 200, data
    assert "/" not in data["name"] and "?" not in data["name"]
    assert data["name"].endswith(".jpg")
    path = server.sql.value("SELECT path FROM photos WHERE id = ?", (data["id"],))
    assert os.path.commonpath([path, server.admin_root]) == server.admin_root


def test_guest_upload_is_refused_when_link_forbids_it(admin, anon, server):
    album = make_album(admin, "Гости-только смотреть")
    token = make_link(admin, album, upload=False)["token"]
    code, data = upload(anon, token, "x.jpg", make_jpeg())
    assert code == 403 and "загружать" in (data.get("error") or "")


def test_guest_upload_rejects_empty_body_and_unknown_token(admin, anon):
    album = make_album(admin, "Гости-пусто")
    token = make_link(admin, album)["token"]
    assert upload(anon, token, "x.jpg", b"")[0] == 400
    assert upload(anon, urllib.parse.quote("нет-такого-токена"), "x.jpg", make_jpeg())[0] == 404


def test_guest_upload_behind_password(admin, anon, server):
    """Пока пароль не введён — загрузка закрыта, после — открыта."""
    album = make_album(admin, "Гости-пароль")
    token = make_link(admin, album, password="gost12345")["token"]
    code, data = upload(anon, token, "x.jpg", make_jpeg())
    assert code == 401 and data.get("lock") is True

    assert anon.json("/api/guest/%s/unlock" % token, "POST",
                     {"password": "gost12345"})[0] == 200
    code, data = upload(anon, token, "x.jpg", make_jpeg())
    assert code == 200, data


def test_guest_page_shows_lock_and_upload_flags(admin, anon):
    locked = make_link(admin, make_album(admin, "Флаги-1"), password="gost12345")
    opened = make_link(admin, make_album(admin, "Флаги-2"), upload=False)
    # Флаги едут в data-атрибутах <body>: инлайнового скрипта в странице нет
    # (CSP `script-src 'self'`), скрипт читает их из dataset.
    page = anon.raw("/g/" + locked["token"])[1].decode("utf-8")
    assert 'data-lock="1"' in page and 'data-upload="1"' in page
    page = anon.raw("/g/" + opened["token"])[1].decode("utf-8")
    assert 'data-lock="0"' in page and 'data-upload="0"' in page
    assert "Флаги-2" in page


def test_guest_item_of_a_video_has_a_poster_url(admin, anon, server):
    """Ролик в гостевом альбоме: превью — кадр, полный — сам файл."""
    clip = os.path.join(server.admin_root, "2024", "05", "гость.mp4")
    with open(clip, "wb") as fh:
        fh.write(b"\x00\x00\x00\x18ftypmp42" + b"\0" * 4096)
    rescan(admin, server, clip)
    pid = server.sql.value("SELECT id FROM photos WHERE path = ?", (clip,))

    album = make_album(admin, "Гости-видео")
    assert admin.json("/api/valbums/add", "POST",
                      {"id": album, "ids": [int(pid)]})[0] == 200
    token = make_link(admin, album)["token"]

    code, listed = anon.json("/api/guest/%s/list" % token)
    assert code == 200
    item = (listed.get("items") or [])[0]
    assert item["kind"] == "video" and item["poster"] == "/g/%s/p/%s" % (token, pid)
    # ffmpeg на этой машине нет — обложки не будет, но и 500 быть не должно.
    assert anon.raw(item["poster"])[0] in (200, 404)
    # Полный кадр ролика — это сам файл.
    code, payload, headers = anon.raw(item["full"])
    assert code == 200 and len(payload) > 100


# -------------------------------------------------- ссылка на один файл ---
def test_share_info_and_revoke(admin, server):
    src = os.path.join(server.admin_root, "2024", "05", "p0.jpg")
    _, data = admin.json("/api/share", "POST", {"p": src})
    token = data["token"]
    code, info = admin.json("/api/share?p=" + urllib.parse.quote(src))
    assert code == 200
    tokens = [s["token"] for s in info["shares"]]
    assert token in tokens
    assert info["shares"][tokens.index(token)]["views"] >= 0

    code, out = admin.json("/api/share", "POST", {"revoke": token})
    assert code == 200 and out["revoked"] is True
    assert admin.json("/api/share", "POST", {"revoke": token})[1]["revoked"] is False
    # После отзыва страница мертва.
    code, page, _ = admin.raw("/share/" + token)
    assert code == 404


def test_share_info_silent_about_foreign_paths(admin, guest, server):
    _, other = guest
    code, info = other.json("/api/share?p="
                            + urllib.parse.quote(os.path.join(server.admin_root,
                                                             "2024", "05", "p0.jpg")))
    assert code == 200 and info["shares"] == []


def test_share_video_page_uses_video_tag(admin, anon, server):
    clip = os.path.join(server.admin_root, "2024", "05", "ролик.mp4")
    with open(clip, "wb") as fh:
        fh.write(b"\x00\x00\x00\x18ftypmp42" + b"\0" * 2048)
    rescan(admin, server, clip)
    _, data = admin.json("/api/share", "POST", {"p": clip})
    token = data["token"]
    page = anon.raw("/share/" + token)[1].decode("utf-8")
    assert "<video" in page and "/share/%s/poster" % token in page
    # Голый файл: is_video → _serve_file, без перекодирования в jpeg.
    code, payload, headers = anon.raw("/share/%s/raw" % token)
    assert code == 200 and len(payload) > 1000
    # Обложки нет (нет ffmpeg) — честный 404, а не пустой 200.
    assert anon.raw("/share/%s/poster" % token)[0] == 404
    # Скачивание видео отдаётся как поток байт, а не как image/*.
    code, payload, headers = anon.raw("/share/%s/download" % token)
    assert code == 200
    assert headers["Content-Type"] not in ("image/jpeg",)


def test_share_of_a_removed_file_says_gone(admin, anon, server):
    src = os.path.join(server.admin_root, "2024", "05", "исчезнет.jpg")
    Image.new("RGB", (40, 40), (7, 7, 7)).save(src, "JPEG")
    _, data = admin.json("/api/share", "POST", {"p": src})
    os.unlink(src)
    assert anon.raw("/share/%s/raw" % data["token"])[0] == 404
    assert anon.raw("/share/" + data["token"])[0] == 404


def test_shared_photo_needs_a_visible_file(admin, anon, guest, server):
    _, other = guest
    # Чужое фото по ссылке не создаётся.
    assert other.json("/api/share", "POST",
                      {"p": os.path.join(server.admin_root, "2024", "05", "p0.jpg")})[0] == 404
    assert admin.json("/api/share", "POST", {"p": "/etc/passwd"})[0] == 404
    assert admin.json("/api/share", "POST", {"p": ""})[0] == 404
    # Неизвестный токен — 404 и на странице, и на файле.
    assert anon.raw("/share/" + urllib.parse.quote("неттакого"))[0] == 404
    assert anon.raw("/share/" + urllib.parse.quote("неттакого") + "/raw")[0] == 404
    assert anon.raw("/share/" + urllib.parse.quote("неттакого") + "/download")[0] == 404
    assert anon.raw("/share/" + urllib.parse.quote("неттакого") + "/poster")[0] == 404
    assert anon.raw("/share/x/" + urllib.parse.quote("чтото"))[0] == 404


def test_guest_upload_is_capped_per_link(client_cls, boot_extra):
    """Ссылку нельзя превратить в насос: за час — не больше горстки файлов."""
    srv, admin = boot_extra(extra_env={"GUEST_UP_FILES": "2"})
    album = make_album(admin, "Дача в августе")
    token = make_link(admin, album, can_upload=True)["token"]
    guest = client_cls(srv.base)
    codes = [upload(guest, token, "g%d.jpg" % i, make_jpeg())[0]
             for i in range(3)]
    assert codes[:2] == [200, 200]
    assert codes[2] == 429
    # По второй ссылке счёт свой: лимит не общий на всех гостей.
    other = make_link(admin, album, can_upload=True)["token"]
    assert upload(guest, other, "ok.jpg", make_jpeg())[0] == 200
