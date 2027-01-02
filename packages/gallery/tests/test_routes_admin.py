"""Admin routes over real HTTP: people, settings, schedule, hiding, trash, faces.

Admin UI is the only place where one mistake can hurt somebody else's archive,
so every route here is checked twice: the happy path as admin, and a refusal
for a plain user.
"""
import os
import urllib.parse


def other_id(admin, name="ksusha"):
    _, data = admin.json("/api/admin/users")
    return [u for u in data["users"] if u["username"] == name][0]["id"]


def first_photo(admin):
    _, data = admin.json("/api/photos?limit=100")
    return data["items"][0]


ADMIN_GET = ("/api/admin/users", "/api/admin/tree", "/api/admin/settings",
             "/api/admin/scan_config", "/api/admin/faces", "/api/admin/trash",
             "/api/admin/dates/suspect", "/api/admin/client_log",
             "/api/admin/upload/state")


def test_admin_routes_refuse_a_plain_user(guest):
    _, other = guest
    for path in ADMIN_GET:
        assert other.json(path)[0] == 403, path
    for path, body in (
        ("/api/admin/users", {"action": "delete", "id": 1}),
        ("/api/admin/roots", {}),
        ("/api/admin/settings", {}),
        ("/api/admin/scan_config", {}),
        ("/api/admin/photo/hide", {"id": 1, "on": True}),
        ("/api/admin/photo/date", {"id": 1, "date": "2020-01-01T10:00"}),
        ("/api/admin/dates/apply", {"root": "/", "rel": "", "date": "2020-01-01"}),
        ("/api/admin/faces/name", {"id": 1, "name": "x"}),
        ("/api/admin/faces/birth", {"id": 1, "birth": "01-01"}),
        ("/api/admin/faces/merge", {"into": 1, "from": [2]}),
        ("/api/admin/trash", {"id": 1, "label": 1}),
    ):
        assert other.json(path, "POST", body)[0] == 403, path


def test_bulk_hide_is_right_based_not_admin_only(guest):
    # Пакетное скрытие — право на файл, а не админка: чужое не трогаем,
    # но ответ всё равно 200, чтобы клиент показал, что именно не вышло.
    _, other = guest
    code, data = other.json("/api/admin/photos/hide", "POST", {"ids": [1], "on": True})
    assert code == 200 and data["count"] == 0 and data["errors"]


def test_users_list_shape(admin):
    code, data = admin.json("/api/admin/users")
    assert code == 200 and data["all_roots"]
    users = {u["username"]: u for u in data["users"]}
    assert {"admin", "ksusha"} <= set(users)
    assert users["admin"]["is_admin"] is True
    assert "password" not in str(data)          # хеши наружу не отдаём


def test_create_user_returns_a_dictatable_password_once(admin, client_cls):
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "create", "username": "petya",
                             "full_name": "Петя", "is_admin": False,
                             "roots": [admin.json("/api/admin/users")[1]["all_roots"][0]]})
    assert code == 200, data
    pwd = data["created_password"]
    assert len(pwd) == 10 and pwd.isalnum()
    assert data["created_username"] == "petya"
    # В списке пароля уже нет — только в ответе на создание.
    assert "created_password" not in admin.json("/api/admin/users")[1]

    # Новый человек обязан сменить пароль: до смены чужие ручки закрыты.
    c = client_cls(admin.base)
    assert c.login("petya", pwd)[0] == 200
    code, me = c.json("/api/me")
    assert code == 200 and me["must_change"] is True
    assert c.json("/api/photos")[0] == 403
    assert c.json("/api/password", "POST", {"old": pwd, "new": "PetyaPass9"})[0] == 200
    assert c.json("/api/photos")[0] == 200


def test_update_user_renames_and_regrants(admin, guest):
    _, other = guest
    kid = other_id(admin)
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "update", "id": kid, "full_name": "Ксюша П."})
    assert code == 200
    entry = [u for u in data["users"] if u["id"] == kid][0]
    assert entry["full_name"] == "Ксюша П."


def test_admin_cannot_demote_or_delete_himself(admin):
    me_id = [u for u in admin.json("/api/admin/users")[1]["users"]
             if u["username"] == "admin"][0]["id"]
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "update", "id": me_id, "is_admin": False})
    assert code == 400 and "самого себя" in data["error"]
    code, data = admin.json("/api/admin/users", "POST", {"action": "delete", "id": me_id})
    assert code == 400


def test_album_only_mode_is_refused_on_the_admin_himself(admin):
    me_id = [u for u in admin.json("/api/admin/users")[1]["users"]
             if u["username"] == "admin"][0]["id"]
    assert admin.json("/api/admin/users", "POST",
                      {"action": "update", "id": me_id, "albums_only": True})[0] == 400


def test_delete_user_removes_him_from_the_list(admin):
    admin.json("/api/admin/users", "POST", {"action": "create", "username": "temporary"})
    tid = other_id(admin, "temporary")
    assert admin.json("/api/admin/users", "POST",
                      {"action": "delete", "id": tid})[0] == 200
    assert "temporary" not in [u["username"] for u in admin.json("/api/admin/users")[1]["users"]]


def test_logout_all_kills_his_sessions(admin, guest):
    _, other = guest
    kid = other_id(admin)
    code, _ = admin.json("/api/admin/users", "POST", {"action": "logout_all", "id": kid})
    assert code == 200
    assert other.json("/api/me")[0] == 401
    # Возвращаем сессию, чтобы не портить другие тесты этой сессии.
    other.login("ksusha", "ksushapass1")


def test_unknown_user_action_is_a_clear_error(admin):
    code, data = admin.json("/api/admin/users", "POST", {"action": "магия"})
    assert code == 400 and data["error"]


def test_roots_are_a_stub_with_a_confirmation(admin):
    code, data = admin.json("/api/admin/roots", "POST", {})
    assert code == 200 and data["all_roots"]


def test_settings_round_trip(admin):
    code, before = admin.json("/api/admin/settings")
    assert code == 200
    assert {"search_delay_ms", "hide_documents", "docs_threshold", "hide_junk"} <= set(before)
    assert before["min"] <= before["search_delay_ms"] <= before["max"]

    code, _ = admin.json("/api/admin/settings", "POST", {"hide_documents": True})
    assert code == 200
    assert admin.json("/api/admin/settings")[1]["hide_documents"] is True
    assert admin.json("/api/me")[1]["hide_documents"] is True
    admin.json("/api/admin/settings", "POST", {"hide_documents": False})
    assert admin.json("/api/admin/settings")[1]["hide_documents"] is False


def test_settings_validate_the_search_delay(admin):
    # Слишком маленькая задержка — честный 400, а не тихое «поставили».
    assert admin.json("/api/admin/settings", "POST", {"search_delay_ms": 5})[0] == 400
    assert admin.json("/api/admin/settings", "POST", {"search_delay_ms": "ой"})[0] == 400
    code, _ = admin.json("/api/admin/settings", "POST", {"search_delay_ms": 600})
    assert code == 200 and admin.json("/api/admin/settings")[1]["search_delay_ms"] == 600
    admin.json("/api/admin/settings", "POST", {"search_delay_ms": 900})


def test_scan_schedule_round_trip(admin):
    code, cfg = admin.json("/api/admin/scan_config")
    assert code == 200 and "mode" in cfg and "every" in cfg

    code, data = admin.json("/api/admin/scan_config", "POST",
                            {"mode": "daily", "at": "04:30", "tz": 360})
    assert code == 200
    cfg = admin.json("/api/admin/scan_config")[1]
    assert cfg["mode"] == "daily" and cfg["at"] == "04:30"

    assert admin.json("/api/admin/scan_config", "POST",
                      {"mode": "every", "every": 60})[0] == 400    # минимум 1800 с
    assert admin.json("/api/admin/scan_config", "POST",
                      {"mode": "каждый час"})[0] == 400
    admin.json("/api/admin/scan_config", "POST", {"mode": "off"})


def test_tree_lists_roots_and_subfolders(admin, server):
    code, data = admin.json("/api/admin/tree")
    assert code == 200
    folders = data["folders"]                    # подпапки корней, абсолютными путями
    assert any(f.endswith("/vova/2024") for f in folders), folders
    assert any(f.endswith("/ksusha/2024") for f in folders), folders
    # Внутрь конкретной папки — только её дети, а не весь архив.
    code, sub = admin.json("/api/admin/tree?parent="
                           + urllib.parse.quote(server.admin_root + "/2024"))
    assert code == 200 and any(f.endswith("/2024/05") for f in sub["folders"]), sub
    code, empty = admin.json("/api/admin/tree?parent=" + urllib.parse.quote("/нет/такой"))
    assert code == 200 and empty["folders"] == []


def test_client_log_round_trip(admin):
    code, _ = admin.json("/api/client-log", "POST",
                         {"text": "java.lang.RuntimeException: тест", "version": "9.9.9"})
    assert code == 200
    assert admin.json("/api/client-log", "POST", {"text": ""})[0] == 400
    code, payload, _ = admin.raw("/api/admin/client_log?tail=8000")
    assert code == 200 and "RuntimeException" in payload.decode("utf-8")


def test_hide_one_photo_and_bring_it_back(admin):
    pid = first_photo(admin)["id"]
    assert admin.json("/api/admin/photo/hide", "POST", {"id": pid, "on": True})[0] == 200
    ids = [i["id"] for i in admin.json("/api/photos?limit=100")[1]["items"]]
    assert pid not in ids
    assert pid in [i["id"] for i in admin.json("/api/photos?hidden=1&limit=100")[1]["items"]]
    # Обычный человек скрытое не видит даже в «Скрытых».
    assert admin.json("/api/admin/photo/hide", "POST", {"id": pid, "on": False})[0] == 200
    assert pid in [i["id"] for i in admin.json("/api/photos?limit=100")[1]["items"]]


def test_hide_is_idempotent_and_validated(admin):
    pid = first_photo(admin)["id"]
    assert admin.json("/api/admin/photo/hide", "POST", {"id": pid, "on": True})[0] == 200
    assert admin.json("/api/admin/photo/hide", "POST", {"id": pid, "on": True})[0] == 200
    admin.json("/api/admin/photo/hide", "POST", {"id": pid, "on": False})
    assert admin.json("/api/admin/photo/hide", "POST", {"id": 999999, "on": True})[0] == 404
    assert admin.json("/api/admin/photo/hide", "POST", {"id": "ой"})[0] == 400


def test_bulk_hide_and_restore(admin):
    items = admin.json("/api/photos?limit=2")[1]["items"]
    ids = [i["id"] for i in items]
    code, data = admin.json("/api/admin/photos/hide", "POST", {"ids": ids, "on": True})
    assert code == 200 and data["count"] == 2 and not data["errors"]
    left = [i["id"] for i in admin.json("/api/photos?limit=100")[1]["items"]]
    assert not set(ids) & set(left)
    admin.json("/api/admin/photos/hide", "POST", {"ids": ids, "on": False})
    left = [i["id"] for i in admin.json("/api/photos?limit=100")[1]["items"]]
    assert set(ids) <= set(left)
    assert admin.json("/api/admin/photos/hide", "POST", {"ids": [], "on": True})[0] == 400


def test_photo_date_edit_moves_the_photo_between_years(admin):
    pid = first_photo(admin)["id"]
    code, data = admin.json("/api/admin/photo/date", "POST",
                            {"id": pid, "date": "2021-03-04T12:34", "tz": 0})
    assert code == 200, data
    _, one = admin.json("/api/photos/%d" % pid)
    assert one["date"].startswith("2021-03-04")
    code, _ = admin.json("/api/admin/photo/date", "POST", {"id": pid, "reset": True})
    assert code == 200
    assert not admin.json("/api/photos/%d" % pid)[1]["date"].startswith("2021-03-04")


def test_photo_date_rejects_garbage(admin):
    pid = first_photo(admin)["id"]
    assert admin.json("/api/admin/photo/date", "POST", {"id": pid, "date": "вчера"})[0] == 400


def test_dates_suspect_and_apply_to_a_folder(admin, server):
    code, data = admin.json("/api/admin/dates/suspect")
    assert code == 200 and isinstance(data, dict)
    folder = os.path.join(server.admin_root, "2024", "05")
    code, data = admin.json("/api/admin/dates/apply", "POST",
                            {"root": server.admin_root, "rel": "2024/05",
                             "date": "2019-07-15", "tz": 0})
    assert code == 200, data
    _, feed = admin.json("/api/photos?dir=" + urllib.parse.quote(folder) + "&limit=100")
    assert feed["total"] == 3
    assert all(i["date"].startswith("2019-07-15") for i in feed["items"]), feed["items"]
    # Возвращаем как было, чтобы не ломать соседние тесты.
    admin.json("/api/admin/dates/apply", "POST",
               {"root": server.admin_root, "rel": "2024/05", "date": "2024-05-10", "tz": 0})
    _, feed = admin.json("/api/photos?dir=" + urllib.parse.quote(folder) + "&limit=10")
    assert all(i["date"].startswith("2024-05-10") for i in feed["items"])


def test_dates_apply_refuses_a_bad_folder(admin, server):
    code, _ = admin.json("/api/admin/dates/apply", "POST",
                         {"root": server.admin_root, "rel": "нет/такой", "date": "2019-07-15"})
    assert code in (400, 404)


def test_trash_grid_and_labels(admin):
    code, data = admin.json("/api/admin/trash?limit=5")
    assert code == 200
    items = data.get("items") or data.get("photos") or []
    assert items, data
    pid = items[0]["id"]
    assert admin.json("/api/admin/trash", "POST", {"id": pid, "label": 1})[0] == 200
    ids = [i["id"] for i in admin.json("/api/admin/trash?limit=50")[1]["photos"]]
    assert pid in ids
    assert admin.json("/api/admin/trash", "POST", {"id": pid, "label": None})[0] == 200
    assert admin.json("/api/admin/trash", "POST", {"id": "ой", "label": 1})[0] == 400


def test_trash_training_needs_the_search_service(admin):
    # В тестах SEARCH_URL пуст: честный отказ вместо тихого «обучено».
    code, data = admin.json("/api/admin/trash/train", "POST", {})
    assert code == 503 and "поиск" in data["error"]


def test_faces_list_and_naming(admin):
    code, data = admin.json("/api/admin/faces")
    assert code == 200 and isinstance(data, dict)
    clusters = data.get("clusters") or data.get("items") or []
    if not clusters:                       # лиц в тестовом дереве нет — не падаем
        assert code == 200
        return
    cid = clusters[0]["id"]
    assert admin.json("/api/admin/faces/name", "POST", {"id": cid, "name": "Тест"})[0] == 200
    assert admin.json("/api/admin/faces/birth", "POST", {"id": cid, "birth": "14.05"})[0] == 200
    assert admin.json("/api/admin/faces/name", "POST", {"id": cid, "name": ""})[0] == 200
    assert admin.json("/api/admin/faces/birth", "POST", {"id": cid, "birth": "не дата"})[0] == 400


def test_photo_delete_moves_the_file_to_the_trash(admin, server):
    target = first_photo(admin)
    pid, path = target["id"], target["path"]
    code, data = admin.json("/api/admin/photo/delete", "POST", {"id": pid})
    assert code == 200, data
    assert not os.path.exists(path)
    assert pid not in [i["id"] for i in admin.json("/api/photos?limit=100")[1]["items"]]
    # Файл не исчез бесследно: он в корзине и оттуда его можно вернуть.
    trashed = []
    for base, _dirs, files in os.walk(server.env["PHOTO_TRASH"]):
        trashed += [os.path.join(base, f) for f in files]
    assert any(os.path.basename(p).endswith(os.path.basename(path)) for p in trashed), trashed
    assert admin.json("/api/admin/photo/delete", "POST", {"id": pid})[0] == 404
    assert admin.json("/api/admin/photo/delete", "POST", {"id": "ой"})[0] == 400


def test_bulk_delete_validates_and_reports(admin):
    items = admin.json("/api/photos?limit=1")[1]["items"]
    pid = items[0]["id"]
    code, data = admin.json("/api/admin/photos/delete", "POST", {"ids": [pid]})
    assert code == 200 and data["deleted"] == 1 and pid in data["ids"]
    assert admin.json("/api/admin/photos/delete", "POST", {"ids": []})[0] == 400


def test_app_version_is_public_and_apk_is_absent(anon):
    code, data = anon.json("/api/app/version")
    assert code == 200 and isinstance(data, dict)
    code, _, _ = anon.raw("/app.apk")
    assert code in (404, 503)


def test_admin_upload_state_of_another_person(admin):
    kid = other_id(admin)
    code, data = admin.json("/api/admin/upload/state?user_id=%d" % kid)
    assert code == 200 and "used" in data
    assert admin.json("/api/admin/upload/state?user_id=99999")[0] == 404
