"""Похожие фото, папка как альбом и «событие → альбом».

Три маршрута, до которых человек добирается редко: похожие открываются
долгим тапом на снимке, папка — переходом внутрь альбома, а «принять
событие» — кнопкой в полке «События». Поэтому проверяем их отдельно и
целиком: и пустой ответ без сервиса, и настоящие соседи с ним.
"""
import urllib.parse

from test_admin_more import photo_ids, put_photo, ts


# ------------------------------------------------------ папка как альбом ---
def test_album_folder_route_lists_photos(admin):
    # id альбома — это настоящий путь папки; мобилка шлёт его в URL как есть.
    _, shelf = admin.json("/api/albums")
    album = [a for a in shelf["albums"] if a["title"] == "2024"][0]
    enc = urllib.parse.quote(album["path"], safe="")
    code, data = admin.json("/api/albums/" + enc)
    assert code == 200 and data["items"], data
    assert all(i["path"].startswith(album["path"]) for i in data["items"])
    # Второй формат пути — тот, что зовёт мобилка: /api/albums/<id>/photos.
    code, again = admin.json("/api/albums/" + enc + "/photos")
    assert code == 200 and again["total"] == data["total"]
    # Пустой идентификатор — не падение, а понятная ошибка.
    assert admin.json("/api/albums/")[0] == 400


# ------------------------------------------------------------ похожие ---
def test_similar_without_id_or_service_is_empty(admin, server):
    # id не передан — пустая лента, а не 500.
    code, data = admin.json("/api/similar")
    assert code == 200 and data["items"] == [] and data["mode"] == "similar"
    pid = photo_ids(admin, 1)[0]
    # Сервиса поиска нет: источник называем, соседей не выдумываем.
    code, data = admin.json("/api/similar?id=%d" % pid)
    assert code == 200 and data["source"]["id"] == pid
    assert data["items"] == [] and data["semantic"] is False


def test_similar_returns_neighbours_from_service(sem_admin, sem_server, search_stub):
    ids = photo_ids(sem_admin, 3)
    src, near = ids[0], ids[1]
    search_stub.similar = [{"photo_id": near, "score": 0.91, "cos": 0.91},
                           {"photo_id": src, "score": 0.80, "cos": 0.80}]
    code, data = sem_admin.json("/api/similar?id=%d" % src)
    assert code == 200, data
    assert data["semantic"] is True and data["mode"] == "similar"
    got = [i["id"] for i in data["items"]]
    assert near in got
    # Порядок задаёт сервис: первый в ответе — самый близкий.
    assert got[0] == near
    # В сервис ушёл именно id исходного кадра.
    body = [b for b in search_stub.bodies if b.get("id") == src]
    assert body, search_stub.bodies


def test_similar_excludes_hidden_and_foreign(sem_admin, sem_server, search_stub):
    ids = photo_ids(sem_admin, 3)
    src, near = ids[0], ids[1]
    # Спрятанное автооценкой не должно всплывать в «похожих».
    hidden = put_photo(sem_server, "2024/07", "junk.jpg", ts(2024, 7, 1))
    with sem_server.sql.conn() as conn:
        conn.execute("INSERT OR REPLACE INTO trash_flags (photo_id, score)"
                     " VALUES (?, 0.99)", (hidden,))
    search_stub.similar = [{"photo_id": near, "score": 0.9, "cos": 0.9},
                           {"photo_id": hidden, "score": 0.95, "cos": 0.95}]
    _, data = sem_admin.json("/api/similar?id=%d" % src)
    got = [i["id"] for i in data["items"]]
    assert near in got and hidden not in got


# ------------------------------------------------------------- события ---
def test_event_accept_and_skip_validate_key(admin, server):
    # Без ключа обе кнопки отвечают одной и той же понятной ошибкой.
    assert admin.json("/api/events/accept", "POST", {})[0] == 400
    assert admin.json("/api/events/skip", "POST", {})[0] == 400

    # Ключа нет в текущих событиях — честное «обновите страницу», а не 500.
    code, data = admin.json("/api/events/accept", "POST", {"key": "ev:нет-такого"})
    assert code == 404 and "обновите" in data["error"]

    # Отказ запоминается: второе нажатие не плодит строк и тоже 200.
    for _ in range(2):
        assert admin.json("/api/events/skip", "POST", {"key": "ev:skip-me"})[0] == 200
    keys = [r["key"] for r in server.sql.rows("SELECT key FROM event_skip")]
    assert keys.count("ev:skip-me") == 1


def test_event_accept_creates_album_from_real_event(sem_admin, sem_server):
    """Событие из настоящих фото: поездка в другой город на несколько дней.

    Домашний город — тот, где снимков больше всего; «скопление» в нём
    событием не считается, иначе альбом собирался бы из прогулки у подъезда.
    """
    far = (55.75, 37.61)          # Москва: далеко от домашних координат
    base = ts(2021, 5, 1)

    def seed(rel, name, start, step, place, lat, lon, n):
        # Шаг 10 минут: серия кадров с шагом в секунду считается «закачкой» и
        # в события не идёт — так отсекают восстановленные папки.
        for i in range(n):
            pid = put_photo(sem_server, rel, "%s%d.jpg" % (name, i), start + i * step)
            with sem_server.sql.conn() as conn:
                conn.execute("UPDATE photos SET lat = ?, lon = ?, place = ?,"
                             " taken_fixed = 1 WHERE id = ?",
                             (lat, lon, place, pid))

    seed("2021/05", "home", base, 600, "Омск", 54.99, 73.37, 120)
    seed("2022/08", "trip", base + 400 * 86400, 600, "Москва", far[0], far[1], 60)

    _, shelf = sem_admin.json("/api/events/suggest?limit=20")
    events = shelf.get("events") or []
    assert events, shelf
    ev = events[0]
    code, data = sem_admin.json("/api/events/accept", "POST", {"key": ev["key"]})
    assert code == 200, data
    assert data["added"] >= 1
    row = sem_server.sql.one("SELECT title, owner_id FROM albums WHERE id = ?",
                             (data["album_id"],))
    # Владелец — тот, кто собрал, даже если это админ. Раньше писался None,
    # а None значит «общий, виден всем» — и вся полка админа утекала людям.
    admin_id = sem_server.sql.one("SELECT id FROM users WHERE username = 'admin'")["id"]
    assert row["title"] and row["owner_id"] == admin_id
    # Фото уехали в альбом, поэтому событие больше не предлагается:
    # второе «принять» честно отвечает «обновите страницу».
    code, again = sem_admin.json("/api/events/accept", "POST", {"key": ev["key"]})
    assert code == 404, again


def test_event_album_is_not_shared_with_everyone(sem_admin, sem_server, client_cls):
    """Собранный админом альбом не должен появляться у других пользователей."""
    base = ts(2023, 9, 10)

    def seed(rel, name, start, place, lat, lon, n):
        for i in range(n):
            pid = put_photo(sem_server, rel, "%s%d.jpg" % (name, i), start + i * 600)
            with sem_server.sql.conn() as conn:
                conn.execute("UPDATE photos SET lat = ?, lon = ?, place = ?,"
                             " taken_fixed = 1 WHERE id = ?", (lat, lon, place, pid))

    seed("2023/09", "home2", base, "Омск", 54.99, 73.37, 120)
    seed("2023/10", "trip2", base + 30 * 86400, "Казань", 55.79, 49.12, 60)

    _, shelf = sem_admin.json("/api/events/suggest?limit=20")
    ev = (shelf.get("events") or [])[0]
    code, data = sem_admin.json("/api/events/accept", "POST", {"key": ev["key"]})
    assert code == 200, data
    album = data["album_id"]

    ksusha = client_cls(sem_server.base)
    assert ksusha.login("ksusha", "ksushapass1")[0] == 200
    ids = [a["id"] for a in ksusha.json("/api/valbums")[1]["albums"]]
    assert album not in ids
    # и содержимое альбома ей тоже не отдаётся — пустая выборка, без ошибки
    code, photos = ksusha.json("/api/photos?valbum=%d" % album)
    assert code == 200 and photos.get("total", 0) == 0, photos
    # а админ свой альбом видит
    assert album in [a["id"] for a in sem_admin.json("/api/valbums")[1]["albums"]]
