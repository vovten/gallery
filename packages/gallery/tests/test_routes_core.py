"""Core HTTP routes: health, session gate, feed, filters, folders, favourites.

These tests boot the real server (see tests/conftest.py) and talk HTTP: the
bugs that reached Вова always lived in the route + rights + response sandwich,
not inside single helpers.
"""
import urllib.parse


def test_health_is_public(server):
    anon_ok = server.base
    import urllib.request
    with urllib.request.urlopen(anon_ok + "/health", timeout=5) as r:
        assert r.status == 200
        body = r.read().decode()
    assert '"status": "ok"' in body and '"pil"' in body and '"heif"' in body


def test_api_health_is_public(anon):
    code, data = anon.json("/api/health")
    assert code == 200 and data["ok"] is True


def test_favicon_is_empty_not_404(anon):
    code, payload, _ = anon.raw("/favicon.ico")
    assert code == 204 and payload == b""


def test_anon_api_is_401(anon):
    for path in ("/api/photos", "/api/me", "/api/stats", "/api/folders"):
        assert anon.json(path)[0] == 401, path


def test_anon_page_redirects_to_login(anon):
    # follow=False: редирект нужен как ответ, а не как переход на /login.
    code, _, headers = anon.raw("/", follow=False)
    assert code == 302 and headers["Location"].startswith("/login")
    code, _, headers = anon.raw("/admin.html", follow=False)
    assert code == 302 and "next=/admin.html" in headers["Location"]


def test_login_page_served_without_a_session(anon):
    code, payload, headers = anon.raw("/login")
    assert code == 200
    assert "text/html" in headers["Content-Type"]
    assert b"<form" in payload.lower() or b"input" in payload.lower()


def test_me_describes_the_session(admin):
    code, data = admin.json("/api/me")
    assert code == 200
    assert data["user"]["username"] == "admin"
    assert data["user"]["is_admin"] is True
    assert data["can_scan"] is True
    assert data["all_roots"] and data["roots"] == data["all_roots"]
    assert isinstance(data["funnel_kinds"], list) and data["funnel_kinds"]
    assert isinstance(data["search_delay_ms"], int)


def test_me_for_a_plain_user_shows_their_rights(guest):
    _, other = guest
    _, data = other.json("/api/me")
    assert data["user"]["is_admin"] is False
    assert data["can_scan"] is False
    assert len(data["roots"]) == 1 and data["roots"] != data["all_roots"]


def test_stats_counts_only_visible_photos(admin, guest):
    _, other = guest
    _, mine = admin.json("/api/stats")
    _, theirs = other.json("/api/stats")
    assert mine["photos"] >= 6
    assert 0 < theirs["photos"] < mine["photos"]        # чужие корни не считаются
    assert mine["human_bytes"].endswith(("B", "KB", "MB", "GB"))
    assert len(mine["roots"]) == 2


def test_photos_paging(admin):
    code, data = admin.json("/api/photos?limit=2")
    assert code == 200 and data["total"] >= 6
    assert len(data["items"]) == 2 and data["photos"] == data["items"]
    first = [i["id"] for i in data["items"]]
    _, page2 = admin.json("/api/photos?limit=2&offset=2")
    assert [i["id"] for i in page2["items"]][:2] != first


def test_photos_are_scoped_by_root(guest):
    _, other = guest
    _, data = other.json("/api/photos?limit=100")
    assert data["total"] == 3
    for item in data["items"]:
        assert "/ksusha/" in item["path"]


def test_photos_kind_filters(admin):
    _, photos = admin.json("/api/photos?kind=photo&limit=100")
    assert photos["total"] >= 6
    assert all(i["kind"] == "photo" for i in photos["items"])
    _, videos = admin.json("/api/photos?kind=video&limit=100")
    assert videos["total"] == 0


def test_photos_sort_by_name(admin):
    _, data = admin.json("/api/photos?sort=name_asc&limit=100")
    names = [i["name"] for i in data["items"]]
    assert names == sorted(names, key=str.lower)


def test_single_photo_and_bad_ids(admin):
    _, data = admin.json("/api/photos?limit=1")
    pid = data["items"][0]["id"]
    code, one = admin.json("/api/photos/%d" % pid)
    assert code == 200 and one["id"] == pid
    assert admin.json("/api/photos/999999")[0] == 404
    assert admin.json("/api/photos/" + urllib.parse.quote("не-число"))[0] == 400


def test_single_photo_of_someone_else_is_404(admin, guest):
    _, other = guest
    _, data = admin.json("/api/photos?limit=100")
    # Чужое — то, что лежит не в корне Ксюши: свой корень ей видно по id тоже.
    foreign = [i["id"] for i in data["items"] if "/ksusha/" not in i["path"]][0]
    own = [i["id"] for i in data["items"] if "/ksusha/" in i["path"]][0]
    assert other.json("/api/photos/%d" % own)[0] == 200
    assert other.json("/api/photos/%d" % foreign)[0] == 404


def test_kind_counts_add_up(admin):
    code, data = admin.json("/api/kind_counts")
    assert code == 200
    counts = data["counts"]
    assert {"all", "visible", "photo", "video", "fav", "hidden"} <= set(counts)
    assert counts["photo"] == counts["visible"]    # видео в тестовом дереве нет
    assert counts["all"] >= counts["visible"]


def test_timeline_lists_the_year_tree(admin):
    code, data = admin.json("/api/timeline")
    assert code == 200 and data["total"] >= 6
    years = [y["year"] for y in data["years"]]
    assert 2024 in years
    entry = [y for y in data["years"] if y["year"] == 2024][0]
    assert entry["months"][4]["count"] >= 6        # май
    assert len(entry["months"]) == 12


def test_ids_match_the_feed(admin):
    _, feed = admin.json("/api/photos?limit=100")
    code, data = admin.json("/api/ids")
    assert code == 200
    assert sorted(data["ids"]) == sorted(i["id"] for i in feed["items"])
    assert data["truncated"] is False


def test_folders_tree_and_search(admin):
    code, data = admin.json("/api/folders")
    assert code == 200
    names = [f["name"] for f in data["folders"]]
    assert "2024" in names
    # Корни разные, поэтому «2024» есть в каждом и считает только своё.
    entry = [f for f in data["folders"] if f["name"] == "2024"][0]
    assert entry["count"] >= 3
    code, sub = admin.json("/api/folders?parent=" + entry["path"])
    assert code == 200 and [f["name"] for f in sub["folders"]] == ["05"]
    code, found = admin.json("/api/folders?q=2024")
    assert code == 200 and found["folders"]


def test_folders_ignore_a_parent_outside_the_roots(admin):
    code, data = admin.json("/api/folders?parent=/etc")
    assert code == 200 and data["folders"] == []


def test_search_by_file_name(admin):
    code, data = admin.json("/api/search?q=p1")
    assert code == 200
    assert any(i["name"].startswith("p1") for i in data["items"])


def test_search_without_matches_is_empty_not_an_error(admin):
    code, data = admin.json("/api/search?q=" + urllib.parse.quote("ящер-которого-нет"))
    assert code == 200 and data["items"] == []


def test_search_does_not_leak_across_roots(guest):
    _, other = guest
    _, data = other.json("/api/search?q=p1")          # p1 есть только у админа
    assert data["items"] == []


def test_memories_and_event_suggestions_answer(admin):
    for path in ("/api/memories", "/api/events/suggest"):
        code, data = admin.json(path)
        assert code == 200 and isinstance(data, dict), path


def test_duplicates_are_admin_only(admin, guest):
    assert admin.json("/api/duplicates")[0] == 200
    _, other = guest
    assert other.json("/api/duplicates")[0] == 403


def test_notes_list_starts_empty(admin):
    _, data = admin.json("/api/photos?limit=1")
    pid = data["items"][0]["id"]
    code, data = admin.json("/api/notes?id=%d" % pid)
    assert code == 200
    assert data.get("items") == [] or data.get("notes") == []
    assert admin.json("/api/notes")[0] == 400        # без id — понятная ошибка


def test_favourite_toggles_and_shows_up(admin):
    _, data = admin.json("/api/photos?limit=1")
    pid = data["items"][0]["id"]
    code, res = admin.json("/api/favorite", "POST", {"id": pid, "on": True})
    assert code == 200
    _, fav = admin.json("/api/photos?fav=1&limit=100")
    assert pid in [i["id"] for i in fav["items"]]
    assert admin.json("/api/favorite", "POST", {"id": pid, "on": False})[0] == 200
    _, fav = admin.json("/api/photos?fav=1&limit=100")
    assert pid not in [i["id"] for i in fav["items"]]


def test_favourite_rejects_garbage(admin):
    assert admin.json("/api/favorite", "POST", {"id": "ой"})[0] == 400


def test_favourite_of_a_foreign_photo_is_404(guest):
    _, other = guest
    assert other.json("/api/favorite", "POST", {"id": 1})[0] in (403, 404)


def test_prefs_are_saved_and_returned(admin):
    code, _ = admin.json("/api/prefs", "POST", {"search_mode": "button"})
    assert code == 200
    _, me = admin.json("/api/me")
    assert me["search_mode"] == "button"
    assert admin.json("/api/prefs", "POST", {"search_mode": "manual"})[0] == 400
    admin.json("/api/prefs", "POST", {"search_mode": "auto"})


def test_scan_state_and_permissions(admin, guest):
    code, data = admin.json("/api/scan")
    assert code == 200 and "running" in data and "pct" in data
    _, other = guest
    assert other.json("/api/scan", "POST")[0] == 403
    # Повторный запуск во время скана — 409, и это нормальный ответ.
    assert admin.json("/api/scan", "POST")[0] in (200, 409)


def test_upload_state_describes_the_personal_folder(admin):
    code, data = admin.json("/api/upload/state")
    assert code == 200
    assert {"enabled", "used", "quota", "files", "folder"} <= set(data)
    assert data["folder"]


def test_unknown_api_route_is_404(admin):
    assert admin.json("/api/" + urllib.parse.quote("такого-нет"))[0] == 404
    assert admin.json("/api/nope", "POST", {})[0] == 404


def test_static_assets_and_missing_files(admin):
    code, payload, headers = admin.raw("/app.js")
    assert code == 200 and "javascript" in headers["Content-Type"]
    assert admin.raw("/styles.css")[0] == 200
    assert admin.raw("/" + urllib.parse.quote("такой-страницы-нет"))[0] == 404


def test_logout_kills_the_session(server, client_cls):
    c = client_cls(server.base)
    assert c.login("ksusha", "ksushapass1")[0] == 200
    assert c.json("/api/me")[0] == 200
    assert c.json("/api/logout", "POST", {})[0] == 200
    assert c.json("/api/me")[0] == 401
