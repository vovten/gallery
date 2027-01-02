"""Images, shares, guest links and albums over real HTTP.

These are the routes where permissions and file paths meet: a mistake here
either leaks a photo or breaks a link that Вова already sent to someone.
"""
import os
import struct
import urllib.parse

JPEG = (b"\xff\xd8", b"\xff\xd9")


def photo_path(server, admin=True, index=0):
    root = server.admin_root if admin else server.other_root
    return os.path.join(root, "2024", "05", ("p%d.jpg" if admin else "k%d.jpg") % index)


def img(client, route, path):
    return client.raw(route + "?p=" + urllib.parse.quote(path))


# ---- картинки

def test_thumb_and_preview_are_jpeg(admin, server):
    src = photo_path(server)
    for route in ("/img/thumb/", "/img/preview/", "/img/tv/thumb/", "/img/tv/full/"):
        code, payload, headers = img(admin, route, src)
        assert code == 200, route
        assert headers["Content-Type"].startswith("image/"), route
        assert payload.startswith(JPEG[0]), route


def test_full_image_is_the_file_itself(admin, server):
    src = photo_path(server)
    code, payload, _ = img(admin, "/img/full/", src)
    assert code == 200
    with open(src, "rb") as f:
        assert payload == f.read()


def test_video_with_late_moov_is_served_as_a_faststart_copy(admin, server):
    """Камера кладёт оглавление MP4 в конец — такой ролик не играет, пока не
    скачается целиком. Сервер отдаёт готовую копию с moov в начале.

    Сервер живёт в отдельном процессе, а ffmpeg на машине тестов нет, поэтому
    копия кладётся в кэш заранее: проверяется сама подмена файла на выдаче.
    """
    import hashlib

    def atom(kind, payload=b""):
        return struct.pack(">I", 8 + len(payload)) + kind + payload

    src = os.path.join(server.admin_root, "2024", "05", "clip.mp4")
    late = atom(b"ftyp", b"isom") + atom(b"mdat", b"\0" * 4096) + atom(b"moov", b"\0" * 2048)
    with open(src, "wb") as fh:
        fh.write(late)
    fixed = atom(b"ftyp", b"isom") + atom(b"moov", b"\0" * 2048) + atom(b"mdat", b"\0" * 4096)

    # тем же ключом, что считает fast_file(): sha1 от пути, путь — уже realpath
    key = hashlib.sha1(os.path.realpath(src).encode("utf-8", "replace")).hexdigest()
    cache = os.path.join(server.tmp, "cache", "faststart", key[:2])
    os.makedirs(cache, exist_ok=True)
    with open(os.path.join(cache, key + ".mp4"), "wb") as fh:
        fh.write(fixed)

    code, payload, headers = img(admin, "/img/full/", src)
    assert code == 200
    assert payload == fixed
    assert headers["Content-Type"] == "video/mp4"

    # и только запрошенная часть файла, как при обычном воспроизведении
    code, part, headers = admin.raw(
        "/img/full/?p=" + urllib.parse.quote(src), headers={"Range": "bytes=0-99"})
    assert code == 206
    assert part == fixed[:100]
    assert headers["Content-Range"] == "bytes 0-99/%d" % len(fixed)

    # оригинал в архиве не тронут
    with open(src, "rb") as fh:
        assert fh.read() == late


def test_images_need_a_path_and_rights(admin, guest, server):
    assert admin.json("/img/thumb/")[0] == 400
    assert img(admin, "/img/thumb/", "/etc/passwd")[0] == 404
    assert img(admin, "/img/thumb/", os.path.join(server.tmp, "нет.jpg"))[0] == 404
    _, other = guest
    # Чужой корень не отдаём даже по точному пути.
    assert img(other, "/img/thumb/", photo_path(server))[0] == 404
    assert img(other, "/img/thumb/", photo_path(server, admin=False))[0] == 200


def test_image_without_login_is_not_served(anon, server):
    # Без сессии /img/ уходит в статику и отвечает 404: файл не утекает и
    # не подтверждает, что он вообще есть.
    assert img(anon, "/img/thumb/", photo_path(server))[0] == 404


def test_non_image_file_falls_back_to_a_stub(admin, server):
    # note.txt лежит в корне и не картинка: заглушка вместо 500.
    code, payload, headers = img(admin, "/img/thumb/", os.path.join(server.admin_root, "note.txt"))
    assert code in (200, 404)
    if code == 200:
        assert headers["Content-Type"].startswith("image/")


# ---- «поделиться» одной фотографией

def test_share_create_page_and_raw(admin, anon, server):
    src = photo_path(server)
    code, data = admin.json("/api/share", "POST", {"p": src})
    assert code == 200 and data.get("token")
    token = data["token"]
    # Страница без входа, картинка по токену.
    assert anon.raw("/share/" + token)[0] == 200
    assert anon.raw("/share/%s/raw" % token)[0] == 200
    code, payload, headers = anon.raw("/share/%s/download" % token)
    assert code == 200 and "attachment" in headers.get("Content-Disposition", "")
    # Повторный запрос переиспользует ссылку, а не плодит новую.
    _, again = admin.json("/api/share", "POST", {"p": src})
    assert again["token"] == token


def test_share_info_lists_the_link(admin, server):
    src = photo_path(server, index=1)
    _, created = admin.json("/api/share", "POST", {"p": src})
    code, data = admin.json("/api/share?p=" + urllib.parse.quote(src))
    assert code == 200
    assert created["token"] in [s["token"] for s in data["shares"]]


def test_share_tokens_do_not_collide_with_foreign_paths(admin, guest, server):
    _, other = guest
    src = photo_path(server)
    # Ксюша не может расшарить чужое фото и не видит чужие ссылки.
    assert other.json("/api/share", "POST", {"p": src})[0] == 404
    assert other.json("/api/share?p=" + urllib.parse.quote(src))[1]["shares"] == []


def test_share_revoke_kills_the_link(admin, anon, server):
    src = photo_path(server, index=2)
    _, created = admin.json("/api/share", "POST", {"p": src})
    token = created["token"]
    code, data = admin.json("/api/share", "POST", {"revoke": token})
    assert code == 200 and data["revoked"] is True
    assert anon.raw("/share/" + token)[0] in (404, 410)
    assert admin.json("/api/share", "POST", {"revoke": token})[1]["revoked"] is False


def test_share_of_a_missing_file_is_404(admin):
    assert admin.json("/api/share", "POST", {"p": "/нет/такого.jpg"})[0] == 404


# ---- гостевая ссылка на альбом

def make_album(client, title, shared=False):
    code, data = client.json("/api/valbums/create", "POST", {"title": title, "shared": shared})
    assert code == 200, data
    return data["id"] if "id" in data else data["album"]["id"]


def test_guest_link_full_cycle(admin, anon, server):
    album = make_album(admin, "Гостевая ссылка")
    pid = admin.json("/api/photos?limit=1")[1]["items"][0]["id"]
    assert admin.json("/api/valbums/add", "POST", {"id": album, "ids": [pid]})[0] == 200

    code, link = admin.json("/api/admin/album/link", "POST", {"album_id": album, "days": 7})
    assert code == 200 and link["token"]
    token = link["token"]

    # Страница и список — без входа.
    assert anon.raw("/g/" + token)[0] == 200
    code, data = anon.json("/api/guest/%s/list" % token)
    assert code == 200
    items = data.get("items") or data.get("photos") or []
    assert items and items[0]["id"] == pid, data
    # Картинка гостя идёт через тот же токен и номер фото.
    code, payload, headers = anon.raw(items[0]["thumb"])
    assert code == 200 and headers["Content-Type"].startswith("image/")
    assert payload.startswith(JPEG[0])
    assert anon.raw("/g/%s/t/999999" % token)[0] == 404

    # Список ссылок и отзыв.
    code, links = admin.json("/api/admin/album/link?album_id=%d" % album)
    assert code == 200 and token in str(links)
    assert admin.json("/api/admin/album/link/revoke", "POST", {"token": token})[0] == 200
    assert anon.json("/api/guest/%s/list" % token)[0] in (404, 410)


def test_guest_link_with_password(admin, anon):
    album = make_album(admin, "Под паролем")
    _, link = admin.json("/api/admin/album/link", "POST",
                         {"album_id": album, "password": "gost12345"})
    token = link["token"]
    code, data = anon.json("/api/guest/%s/list" % token)
    assert code == 401 and data.get("lock") is True
    assert anon.json("/api/guest/%s/unlock" % token, "POST", {"password": "ne-tot"})[0] == 403
    code, data = anon.json("/api/guest/%s/unlock" % token, "POST", {"password": "gost12345"})
    assert code == 200
    assert anon.json("/api/guest/%s/list" % token)[0] == 200


def test_guest_link_rejects_a_foreign_album(guest):
    _, other = guest
    # У Ксюши нет чужого альбома — 404, а не «сделали ссылку на всё».
    assert other.json("/api/admin/album/link", "POST", {"album_id": 9999})[0] in (403, 404)


def test_unknown_guest_token_is_404(anon):
    assert anon.json("/api/guest/" + urllib.parse.quote("нет-такого") + "/list")[0] == 404
    assert anon.raw("/g/" + urllib.parse.quote("нет-такого"))[0] in (404, 410)


# ---- альбомы

def test_album_lifecycle(admin):
    album = make_album(admin, "Жизненный цикл")
    _, feed = admin.json("/api/photos?limit=2")
    ids = [i["id"] for i in feed["items"]]

    assert admin.json("/api/valbums/add", "POST", {"id": album, "ids": ids})[0] == 200
    code, listed = admin.json("/api/valbums")
    entry = [a for a in listed["albums"] if a["id"] == album][0]
    assert entry["count"] == 2 and entry["can_edit"] is True

    # Содержимое альбома — тем же фильтром, что и лента.
    code, photos = admin.json("/api/photos?valbum=%d" % album)
    assert code == 200 and photos["total"] == 2

    assert admin.json("/api/valbums/rename", "POST",
                      {"id": album, "title": "Переименован"})[0] == 200
    assert admin.json("/api/valbums/remove", "POST",
                      {"id": album, "ids": [ids[0]]})[0] == 200
    assert admin.json("/api/photos?valbum=%d" % album)[1]["total"] == 1
    assert admin.json("/api/valbums/delete", "POST", {"id": album})[0] == 200
    assert album not in [a["id"] for a in admin.json("/api/valbums")[1]["albums"]]


def test_album_titles_are_unique_case_insensitively(admin):
    make_album(admin, "Рыбки")
    assert admin.json("/api/valbums/create", "POST", {"title": "  рыбки "})[0] in (400, 409)
    assert admin.json("/api/valbums/create", "POST", {"title": ""})[0] == 400
    assert admin.json("/api/valbums/create", "POST", {"title": "я" * 61})[0] == 400


def test_album_hide_is_per_user(admin, guest):
    _, other = guest
    album = make_album(admin, "Спрятанный", shared=True)
    assert other.json("/api/valbums/hide", "POST", {"id": album, "on": True})[0] == 200
    _, mine = other.json("/api/valbums")
    assert album not in [a["id"] for a in mine["albums"]]
    assert album in [a["id"] for a in mine["hidden"]]        # вернуть из настроек
    assert album in [a["id"] for a in admin.json("/api/valbums")[1]["albums"]]
    other.json("/api/valbums/hide", "POST", {"id": album, "on": False})
    assert album in [a["id"] for a in other.json("/api/valbums")[1]["albums"]]


def test_album_access_is_admin_only(admin, guest):
    _, other = guest
    album = make_album(admin, "Доступ")
    assert other.json("/api/valbums/access", "POST",
                      {"id": album, "user_id": 1, "on": True})[0] == 403
    kid = other_id(admin, "ksusha")
    code, _ = admin.json("/api/valbums/access", "POST", {"id": album, "user_id": kid, "on": True})
    assert code == 200
    assert other_id(admin, "ksusha") == kid
    # Выданный доступ виден в карточке альбома у админа.
    entry = [a for a in admin.json("/api/valbums")[1]["albums"] if a["id"] == album][0]
    assert kid in entry["user_ids"]


def other_id(client, name):
    _, data = client.json("/api/admin/users")
    return [u for u in data["users"] if u["username"] == name][0]["id"]


def test_album_share_flag_and_visibility(admin, guest):
    _, other = guest
    # Личный альбом: пока флаг не поднят, Ксюша его не видит.
    album = make_album(admin, "Личный на всех")
    assert album not in [a["id"] for a in other.json("/api/valbums")[1]["albums"]]
    assert admin.json("/api/valbums/share", "POST", {"id": album, "on": True})[0] == 200
    assert album in [a["id"] for a in other.json("/api/valbums")[1]["albums"]]
    # Снять флаг — и альбом снова видит только владелец.
    assert admin.json("/api/valbums/share", "POST", {"id": album, "on": False})[0] == 200
    assert album not in [a["id"] for a in other.json("/api/valbums")[1]["albums"]]
    assert album in [a["id"] for a in admin.json("/api/valbums")[1]["albums"]]


def test_album_add_without_ids_is_a_clear_error(admin, guest):
    album = make_album(admin, "Пустой")
    assert admin.json("/api/valbums/add", "POST", {"id": album, "ids": []})[0] == 400
    assert admin.json("/api/valbums/add", "POST", {"id": album, "ids": [999999]})[0] in (200, 400)
    # Чужой (несуществующий для него) альбом — отказ на уровне прав.
    _, other = guest
    assert other.json("/api/valbums/add", "POST", {"id": 99999, "ids": [1]})[0] in (403, 404)


def test_plain_user_cannot_touch_someone_elses_album(admin, guest):
    _, other = guest
    album = make_album(admin, "Чужой")
    for path, body in (
        ("/api/valbums/rename", {"id": album, "title": "Мой"}),
        ("/api/valbums/delete", {"id": album}),
        ("/api/valbums/add", {"id": album, "ids": [1]}),
        ("/api/valbums/share", {"id": album, "on": True}),
    ):
        assert other.json(path, "POST", body)[0] in (403, 404), path
