"""Админка: разметка мусора, обучение фильтра, даты папками, родня, альбомы, APK.

Почти всё здесь — «редкие, но дорогие» кнопки: ими пользуются раз в месяц,
и именно поэтому они ломаются незаметно. Проверяем не только ответ 200, а что
именно поменялось в базе и что увидит человек на следующем экране.
"""
import json
import os
import time
from datetime import datetime, timezone


def photo_ids(admin, n=3, q="p"):
    _, feed = admin.json("/api/photos?limit=50")
    items = [i for i in feed["items"] if q in i["name"]]
    assert len(items) >= n, feed
    return [i["id"] for i in items[:n]]


def put_photo(server, rel, name, taken, size=1000):
    """Строка фото без файла на диске — для проверок, которым нужна только база."""
    with server.sql.conn() as conn:
        cur = conn.execute(
            "INSERT INTO photos(path, root, rel, name, name_fold, ext, size, mtime,"
            " taken, kind) VALUES (?,?,?,?,?,?,?,?,?,'photo')",
            (os.path.join(server.admin_root, rel, name), server.admin_root, rel,
             name, name.lower(), os.path.splitext(name)[1], size, taken, taken))
        return cur.lastrowid


def ts(y, m, d, hh=12, mm=0):
    """Эпоха для настенного времени в UTC, а не в зоне прогона.

    Раньше здесь было наивное `datetime(...)`: тест проходил на машине в UTC+6
    и падал в CI, где раннер живёт в UTC — «9:30 по местному» превращалось в
    другой час, и проверка «время суток сохранилось» врала.
    """
    return float(datetime(y, m, d, hh, mm, tzinfo=timezone.utc).timestamp())


# ------------------------------------------------------------ даты папками ---
def test_dates_suspect_finds_wrong_and_stub_folders(admin, server):
    # В имени папки написана дата, а в базе — январь 2024 (потерянный EXIF).
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        put_photo(server, "Отпуск 15-16.07.06", name, ts(2024, 1, 1))
    put_photo(server, "Отпуск 15-16.07.06", "d.jpg", ts(2024, 1, 2))
    # «Заглушка»: вся папка на 1 января, даты в имени нет.
    for i in range(4):
        put_photo(server, "Разное", "r%d.jpg" % i, ts(2024, 1, 1))
    # Правильная папка: имя совпадает с датой — не трогаем.
    for i in range(3):
        put_photo(server, "2010-08-02 выпускной", "v%d.jpg" % i, ts(2010, 8, 2))
    # Одиночный снимок: статистики нет, не предлагаем.
    put_photo(server, "Поездка 01.02.03", "one.jpg", ts(2024, 5, 5))

    code, data = admin.json("/api/admin/dates/suspect?tz=0")
    assert code == 200
    by_rel = {g["rel"]: g for g in data["groups"]}
    trip = by_rel["Отпуск 15-16.07.06"]
    assert trip["kind"] == "name"
    assert trip["suggest"] == "2006-07-15" and trip["days"] == 2
    assert trip["count"] == 4 and trip["mismatch"] == 1
    assert by_rel["Разное"]["kind"] == "stub" and by_rel["Разное"]["suggest"] == ""
    assert "2010-08-02 выпускной" not in by_rel
    assert "Поездка 01.02.03" not in by_rel
    # Сортировка: сначала там, где больше снимков с неверной датой.
    assert data["groups"][0]["rel"] == "Отпуск 15-16.07.06"


def test_dates_suspect_survives_broken_timezone(admin, server):
    put_photo(server, "Кривой пояс", "a.jpg", ts(2024, 1, 1))
    put_photo(server, "Кривой пояс", "b.jpg", ts(2024, 1, 1))
    assert admin.json("/api/admin/dates/suspect?tz=abc")[0] == 200
    assert admin.json("/api/admin/dates/suspect?tz=9999")[0] == 200


def test_dates_apply_spreads_photos_over_days(admin, server):
    for i in range(4):
        put_photo(server, "ДР 15-16.07.06", "p%d.jpg" % i, ts(2024, 3, 3, 9, 30 + i))
    code, data = admin.json("/api/admin/dates/apply", "POST",
                            {"root": server.admin_root, "rel": "ДР 15-16.07.06",
                             "date": "2006-07-15", "days": 2, "tz": 0})
    assert code == 200 and data["count"] == 4 and data["days"] == 2

    rows = server.sql.rows("SELECT taken, taken_fixed FROM photos"
                           " WHERE rel = ? ORDER BY taken", ("ДР 15-16.07.06",))
    # Сравниваем в UTC: локальная зона в 2006-м жила с летним временем, и
    # «9 утра» тогдашнего часа уже не тот, что сейчас.
    days = [datetime.fromtimestamp(r["taken"], timezone.utc).day for r in rows]
    assert days == [15, 15, 16, 16]
    assert all(r["taken_fixed"] == 1 for r in rows)
    # Время суток сохранилось: правим календарь, а не часы. Ожидаемый час
    # считаем от исходного снимка, а не числом: прогон в UTC и прогон в UTC+6
    # дают разные эпохи для «9:30 по местному», и жёсткая «3» роняла CI.
    want = datetime.fromtimestamp(ts(2024, 3, 3, 9, 30), timezone.utc).hour
    hours = {datetime.fromtimestamp(r["taken"], timezone.utc).hour for r in rows}
    assert hours == {want}
    # Исправленное больше не предлагается.
    _, again = admin.json("/api/admin/dates/suspect?tz=0")
    assert "ДР 15-16.07.06" not in [g["rel"] for g in again["groups"]]


def test_dates_apply_without_date_gives_noon(admin, server):
    put_photo(server, "Без даты", "a.jpg", 0)
    code, _ = admin.json("/api/admin/dates/apply", "POST",
                         {"root": server.admin_root, "rel": "Без даты",
                          "date": "2011-02-03"})
    assert code == 200
    taken = server.sql.value("SELECT taken FROM photos WHERE rel = 'Без даты'")
    assert datetime.fromtimestamp(taken, timezone.utc).hour == 12


def test_dates_apply_validates_input(admin, guest, server):
    assert admin.json("/api/admin/dates/apply", "POST", {"rel": "x", "date": "2011-01-01"})[0] == 400
    assert admin.json("/api/admin/dates/apply", "POST",
                      {"root": server.admin_root, "date": "2011-01-01"})[0] == 400
    assert admin.json("/api/admin/dates/apply", "POST",
                      {"root": server.admin_root, "rel": "x", "date": "вчера"})[0] == 400
    assert admin.json("/api/admin/dates/apply", "POST",
                      {"root": server.admin_root, "rel": "нет такой",
                       "date": "2011-01-01"})[0] == 404
    # Дни зажимаются в разумные рамки, а не роняют запрос.
    put_photo(server, "Много дней", "a.jpg", ts(2024, 2, 2))
    code, data = admin.json("/api/admin/dates/apply", "POST",
                            {"root": server.admin_root, "rel": "Много дней",
                             "date": "2011-01-01", "days": "999", "tz": "abc"})
    assert code == 200 and data["days"] == 31
    code, _ = guest[1].json("/api/admin/dates/apply", "POST",
                            {"root": server.admin_root, "rel": "Много дней",
                             "date": "2011-01-01"})
    assert code == 403


# -------------------------------------------------------- разметка мусора ---
def test_trash_grid_views_labels_and_search(admin, server):
    ids = photo_ids(admin, 3)
    assert admin.json("/api/admin/trash?limit=5")[0] == 200
    _, grid = admin.json("/api/admin/trash")
    assert grid["total"] >= 3
    first = grid["photos"][0]
    assert {"id", "name", "path", "label", "score", "hidden", "by"} <= set(first)

    # Ставим метку «мусор» — фото пропадает из видимого и попадает в hidden.
    code, out = admin.json("/api/admin/trash", "POST", {"id": ids[0], "label": 1})
    assert code == 200 and out["label"] == 1 and out["counts"]["trash"] >= 1
    assert out["score"] is None
    _, hidden = admin.json("/api/admin/trash?view=hidden")
    assert ids[0] in [p["id"] for p in hidden["photos"]]
    assert all(p["by"] == "manual" for p in hidden["photos"] if p["id"] == ids[0])
    _, visible = admin.json("/api/admin/trash?view=visible")
    assert ids[0] not in [p["id"] for p in visible["photos"]]
    _, marked = admin.json("/api/admin/trash?view=marked")
    assert [p["id"] for p in marked["photos"]] == [ids[0]]
    _, unmarked = admin.json("/api/admin/trash?view=unmarked")
    assert ids[1] in [p["id"] for p in unmarked["photos"]]

    # Метка «оставить» перекрывает автооценку — файл возвращается.
    assert admin.json("/api/admin/trash", "POST", {"id": ids[0], "label": 0})[1]["label"] == 0
    _, visible = admin.json("/api/admin/trash?view=visible")
    assert ids[0] in [p["id"] for p in visible["photos"]]

    # null снимает метку совсем.
    out = admin.json("/api/admin/trash", "POST", {"id": ids[0], "label": None})[1]
    assert out["label"] is None and out["counts"]["trash"] == 0

    # Поиск по имени и ограничение выдачи.
    _, found = admin.json("/api/admin/trash?q=p0&limit=1")
    assert len(found["photos"]) <= 1
    if found["photos"]:
        assert "p0" in found["photos"][0]["name"].lower()
    _, bad = admin.json("/api/admin/trash?limit=abc&offset=-5")
    assert bad["limit"] == 120 and bad["offset"] == 0


def test_trash_label_refuses_nonsense(admin, server):
    assert admin.json("/api/admin/trash", "POST", {"label": 1})[0] == 400
    assert admin.json("/api/admin/trash", "POST", {"id": 1, "label": 5})[0] == 400
    assert admin.json("/api/admin/trash", "POST", {"id": 1, "label": "мусор"})[0] == 400
    assert admin.json("/api/admin/trash", "POST", {"id": 999999, "label": 1})[0] == 404


def test_trash_train_needs_marks_scores_and_service(sem_admin, sem_server, search_stub):
    ids = photo_ids(sem_admin, 3)
    # Меньше трёх меток «мусор» — обучать нечему.
    sem_admin.json("/api/admin/trash", "POST", {"id": ids[0], "label": 1})
    code, data = sem_admin.json("/api/admin/trash/train", "POST", {})
    assert code == 400 and "минимум 3" in data["error"]

    for pid in ids[1:]:
        sem_admin.json("/api/admin/trash", "POST", {"id": pid, "label": 1})
    # Сервис отвечает ошибкой — текст уходит в ответ админке как есть.
    search_stub.healthy = False
    code, data = sem_admin.json("/api/admin/trash/train", "POST", {})
    assert code == 502 and "отказал" in data["error"]
    search_stub.healthy = True
    # Сервис вообще не отвечает (порт закрыт) — другая ветка, 503.
    search_stub.down()
    code, data = sem_admin.json("/api/admin/trash/train", "POST", {})
    assert code == 503 and "недоступен" in data["error"]
    search_stub.up()

    # Сервис ответил, но без оценок — 502 и старые флаги не трогаем.
    search_stub.scores = []
    code, data = sem_admin.json("/api/admin/trash/train", "POST", {})
    assert code == 502 and "пустой" in data["error"]

    # Четвёртое фото без ручной метки: только оно и может быть «мусором
    # по автооценке» — у размеченных в сетке честно написано «вручную».
    extra = put_photo(sem_server, "2024/06", "auto.jpg", ts(2024, 6, 1))
    search_stub.scores = [[ids[0], 0.93], [ids[1], 0.12], [ids[2], 0.5],
                          [extra, 0.91]]
    code, data = sem_admin.json("/api/admin/trash/train", "POST", {})
    assert code == 200, data
    stats = data["stats"]
    assert stats["total"] == 4 and stats["pos"] == 3
    assert stats["threshold"] == data["stats"]["threshold"]
    flags = {r["photo_id"]: r["score"] for r in sem_server.sql.rows(
        "SELECT photo_id, score FROM trash_flags")}
    assert flags[ids[0]] == 0.93 and flags[ids[1]] == 0.12
    # Порог скрытия по умолчанию 0.6: спрятаны два снимка с высокой оценкой.
    assert stats["hidden_now"] == 2
    # Тело запроса ушло в сервис вместе с метками и порогом.
    body = [b for b in search_stub.bodies if "labels" in b][-1]
    assert len(body["labels"]) >= 3 and isinstance(body["threshold"], float)

    # В сетке такое фото помечено как скрытое автооценкой.
    _, grid = sem_admin.json("/api/admin/trash?view=hidden")
    mine = [p for p in grid["photos"] if p["id"] == extra]
    assert mine and mine[0]["by"] == "junk" and mine[0]["hidden"] is True
    marked = [p for p in grid["photos"] if p["id"] == ids[0]]
    assert marked and marked[0]["by"] == "manual"


def test_trash_train_without_search_service(admin):
    """Сервер без PC: кнопка обучения отвечает 503, а не падает."""
    code, data = admin.json("/api/admin/trash/train", "POST", {})
    assert code == 503 and "не настроен" in data["error"]


# ------------------------------------------------------------------ родня ---
def test_kin_terms_are_split_and_bad_rows_reported(admin, server):
    uid = server.sql.value("SELECT id FROM users WHERE username = 'ksusha'")
    with server.sql.conn() as conn:
        # face_cluster — это ещё и рамка лица: photo_id обязателен.
        conn.execute("INSERT OR REPLACE INTO face_cluster(id, name, size, photo_id)"
                     " VALUES (501, 'Вова', 3, 1)")
        conn.execute("INSERT OR REPLACE INTO face_cluster(id, name, size, photo_id)"
                     " VALUES (502, 'Ксюша', 2, 1)")
        conn.execute("INSERT OR REPLACE INTO face_alias(cluster_id, alias, alias_fold)"
                     " VALUES (501, 'Вова', 'вова')")
        conn.execute("INSERT OR REPLACE INTO face_alias(cluster_id, alias, alias_fold)"
                     " VALUES (502, 'Ксюша', 'ксюша')")
        conn.execute("DELETE FROM user_kin WHERE user_id = ?", (uid,))

    kin = [
        {"cluster_id": 501, "term": "брат, друг"},
        {"cluster_id": 502, "term": "  жена  "},
        {"cluster_id": 501, "term": "брат"},            # повтор пары — молча
        {"cluster_id": 999, "term": "сосед"},           # человека нет
        {"cluster_id": 501, "term": "о" * 40},          # слишком длинно
        {"cluster_id": "abc", "term": "пёс"},           # cluster_id не число
        "просто строка",                                # не словарь
        {"cluster_id": 502, "term": ""},                # пустой термин
    ]
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "update", "id": uid, "kin": kin})
    assert code == 200, data
    dropped = data["kin_dropped"]
    assert any("сосед" in d for d in dropped)
    assert any("слишком длинно" in d for d in dropped)
    assert len(dropped) == 2

    rows = server.sql.rows("SELECT term, term_fold, cluster_id FROM user_kin"
                           " WHERE user_id = ? ORDER BY term", (uid,))
    terms = {r["term"]: r["cluster_id"] for r in rows}
    assert terms == {"брат": 501, "друг": 501, "жена": 502}
    assert all(r["term_fold"] == r["term"] for r in rows)

    # В списке учёток родня видна — иначе редактор откроется пустым.
    _, users = admin.json("/api/admin/users")
    me = [u for u in users["users"] if u["id"] == uid][0]
    assert me["kin"] and {k["term"] for k in me["kin"]} == {"брат", "друг", "жена"}


def test_users_update_refuses_dangerous_edits(admin, server):
    me = server.sql.value("SELECT id FROM users WHERE username = 'admin'")
    assert admin.json("/api/admin/users", "POST",
                      {"action": "update", "id": me, "is_admin": False})[0] == 400
    assert admin.json("/api/admin/users", "POST",
                      {"action": "update", "id": me, "albums_only": True})[0] == 400
    assert admin.json("/api/admin/users", "POST",
                      {"action": "delete", "id": me})[0] == 400
    assert admin.json("/api/admin/users", "POST", {"action": "полёт"})[0] == 400
    assert admin.json("/api/admin/users", "POST",
                      {"action": "update", "id": 123456})[0] == 400


def test_user_can_be_created_and_logged_in_once(admin, server, client_cls):
    """Новая учётка: пароль показывается один раз и сразу требует смены."""
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "create", "username": "petya",
                             "first_name": "Петя", "last_name": "Иванов",
                             "birth": "2010-05-06", "can_hide": True})
    assert code == 200, data
    pwd = data["created_password"]
    assert pwd and data["created_username"] == "petya"

    fresh = client_cls(server.base)
    code, login = fresh.login("petya", pwd)
    assert code == 200, login
    # До смены пароля галерея закрыта, но смена доступна.
    code, blocked = fresh.json("/api/photos")
    assert code == 403 and blocked.get("must_change") is True
    code, out = fresh.json("/api/password", "POST",
                           {"old": pwd, "new": "petyapass9"})
    assert code == 200 and out.get("token")
    assert fresh.json("/api/photos")[0] == 200
    # Старый временный пароль больше не работает.
    assert client_cls(server.base).login("petya", pwd)[0] == 401


def test_user_update_can_rename_and_disable(admin, server):
    uid = server.sql.value("SELECT id FROM users WHERE username = 'ksusha'")
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "update", "id": uid,
                             "full_name": "Ксения Алешкова", "search_mode": "button"})
    assert code == 200
    row = server.sql.one("SELECT full_name, search_mode FROM users WHERE id = ?", (uid,))
    assert row["full_name"] == "Ксения Алешкова" and row["search_mode"] == "button"
    assert admin.json("/api/admin/users", "POST",
                      {"action": "logout_all", "id": uid})[0] == 200


# ----------------------------------------------------------------- альбомы ---
def test_albums_list_has_covers_and_is_cached(admin, guest, server):
    _, data = admin.json("/api/albums")
    albums = data["albums"]
    assert albums, data
    year = [a for a in albums if a["title"] == "2024"][0]
    assert year["count"] >= 3 and year["cover"].startswith("/img/")
    # Второй заход — из кэша: тот же объект по смыслу, без пересчёта.
    assert admin.json("/api/albums")[1]["albums"] == albums
    # Гостю видно только своё дерево.
    _, other = guest[1].json("/api/albums")
    assert [a["title"] for a in other["albums"]] == ["2024"]
    assert other["albums"][0]["count"] >= 3
    assert other["albums"][0]["id"] != year["id"]


def test_valbums_hide_rules(admin, guest, server):
    # Свой альбом прятать нечего.
    _, created = admin.json("/api/valbums/create", "POST",
                            {"title": "Свой", "shared": False})
    mine = created["id"] if "id" in created else created["album"]["id"]
    _, own = admin.json("/api/valbums")
    assert mine in [a["id"] for a in own["albums"]]
    assert admin.json("/api/valbums/hide", "POST", {"id": mine, "on": True})[0] == 400
    assert admin.json("/api/valbums/hide", "POST", {"id": 999999})[0] == 404
    assert admin.json("/api/valbums/hide", "POST", {})[0] == 400

    # Чужой, но невидимый — 403: нельзя спрятать то, чего не видно.
    with server.sql.conn() as conn:
        conn.execute("INSERT INTO albums(title, owner_id, created_ts, visible_all)"
                     " VALUES ('Чужой', ?, ?, 0)",
                     (server.sql.value("SELECT id FROM users WHERE username='admin'"),
                      time.time()))
    hidden_album = server.sql.value("SELECT id FROM albums WHERE title = 'Чужой'")
    assert guest[1].json("/api/valbums/hide", "POST", {"id": hidden_album})[0] == 403

    # Видимый чужой — можно спрятать и вернуть.
    with server.sql.conn() as conn:
        conn.execute("UPDATE albums SET visible_all = 1 WHERE id = ?", (hidden_album,))
    assert guest[1].json("/api/valbums/hide", "POST", {"id": hidden_album})[0] == 200
    _, after = guest[1].json("/api/valbums")
    assert hidden_album not in [a["id"] for a in after["albums"]]
    assert guest[1].json("/api/valbums/hide", "POST",
                         {"id": hidden_album, "on": False})[0] == 200
    _, back = guest[1].json("/api/valbums")
    assert hidden_album in [a["id"] for a in back["albums"]]


# --------------------------------------------------------------------- APK ---
def test_app_upload_publishes_a_build(admin, anon, server):
    apk = b"PK\x03\x04" + b"\0" * 5000
    code, payload, _ = admin.raw("/api/admin/app", "POST", apk,
                                 headers={"X-App-Version": "1.4.2",
                                          "X-App-Code": "142"})
    assert code == 200, payload
    data = json.loads(payload.decode("utf-8"))
    assert data["version"] == "1.4.2" and data["versionCode"] == "142"
    assert data["size"] == len(apk) and data["by"] == "admin"

    _, meta = anon.json("/api/app/version")
    assert meta["version"] == "1.4.2" and meta["size"] == len(apk)
    code, payload, headers = anon.raw("/app.apk")
    assert code == 200 and payload == apk
    # Пустое тело — это не сборка.
    assert admin.raw("/api/admin/app", "POST", b"")[0] == 400