"""Тесты галереи: маршруты, права, фильтры, превью.

Принцип отбора: здесь только то, что уже ломалось в бою или что нельзя
проверить глазами — права доступа, счётчики воронки, выдача превью, гостевая
ссылка, бэкап. Вёрстку тестами не ловим, для неё есть CDP-прогоны.
"""


def test_health_открыт_без_входа(guest):
    anon, _ = guest
    code, data = anon.json("/health")
    assert code == 200
    assert data.get("ok") in (True, None)


def test_без_входа_api_закрыт(guest):
    anon, _ = guest
    code, data = anon.json("/api/photos")
    assert code in (401, 403), "фото не должны отдаваться без сессии"
    assert not (data or {}).get("items")


def test_вход_неверный_пароль(server):
    from conftest import Client
    c = Client(server.base)
    code, _ = c.login("admin", "неверный")
    assert code in (401, 403)
    code, _ = c.json("/api/me")
    assert code in (401, 403)


def test_вход_админа_и_состав_me(admin):
    code, me = admin.json("/api/me")
    assert code == 200
    assert me["user"]["is_admin"] is True
    assert "roots" in me and me["roots"]
    # Семантика в тестах выключена — клиент обязан это увидеть.
    assert me.get("search") is False


def test_лента_отдаёт_свои_фото(admin):
    code, data = admin.json("/api/photos?limit=50")
    assert code == 200
    assert data["total"] >= 3, data
    assert len(data["items"]) == data["total"]
    # txt-файл и пустая папка не должны попасть в ленту.
    for item in data["items"]:
        assert not item["path"].endswith(".txt"), item


def test_чужие_фото_не_видны(guest):
    """Главная проверка прав: пользователь видит только свой корень."""
    _, user = guest
    code, data = user.json("/api/photos?limit=100")
    assert code == 200
    assert data["total"] >= 3
    for item in data["items"]:
        assert "ksusha" in item["path"], item["path"]
        assert "vova" not in item["path"], "утечка чужого каталога"


def test_превью_отдаёт_картинку(admin):
    _, data = admin.json("/api/photos?limit=1")
    photo = data["items"][0]
    code, payload, headers = admin.get("/img/tv/thumb/?p=" + photo["path"].replace("/", "%2F"))
    assert code == 200, payload[:200]
    assert headers.get("Content-Type", "").startswith("image/")
    assert len(payload) > 100


def test_счётчики_годов_совпадают_с_лентой(admin):
    _, photos = admin.json("/api/photos?limit=500")
    code, tl = admin.json("/api/timeline")
    assert code == 200
    assert tl["total"] == photos["total"], (tl["total"], photos["total"])


def test_фильтр_по_году_сужает_ленту(admin):
    _, all_photos = admin.json("/api/photos?limit=500")
    _, year = admin.json("/api/photos?limit=500&year=2024")
    assert year["total"] == all_photos["total"]
    _, empty = admin.json("/api/photos?limit=500&year=1999")
    assert empty["total"] == 0


def test_поиск_по_имени_файла(admin):
    code, data = admin.json("/api/search?q=p1")
    assert code == 200
    assert data["total"] >= 1
    assert any("p1.jpg" in i["path"] for i in data["items"])


def test_пустой_поиск_не_роняет_сервер(admin):
    code, data = admin.json("/api/search?q=")
    assert code == 200
    code, data = admin.json("/api/search?q=%D0%B0%D0%B1%D1%80%D0%B0%D0%BA%D0%B0%D0%B4%D0%B0%D0%B1%D1%80%D0%B0")
    assert code == 200
    assert data["total"] == 0


def test_админские_ручки_закрыты_для_обычного(guest):
    _, user = guest
    for path in ("/api/admin/users", "/api/admin/settings"):
        code, _ = user.json(path)
        assert code == 403, path
    # Корни меняются POST-ом: на GET маршрута нет вовсе, это не дыра.
    code, _ = user.json("/api/admin/roots", "POST", {})
    assert code == 403, "/api/admin/roots"


def test_обычный_пользователь_не_может_удалять_чужое(guest):
    _, user = guest
    code, _ = user.json("/api/admin/photo/delete", "POST", {"id": 1})
    assert code == 403


def test_главная_отдаётся_а_app_нет(guest):
    anon, _ = guest
    code, payload, _ = anon.get("/")
    assert code == 200
    assert b"<html" in payload.lower()
    code, _, _ = anon.get("/app")
    assert code == 404, "/app не существует, главная живёт на /"


def test_несуществующий_файл_и_путь(admin):
    code, _, _ = admin.get("/img/tv/thumb/?p=%2F%D0%BD%D0%B5%D1%82%2F%D1%82%D0%B0%D0%BA%D0%BE%D0%B3%D0%BE.jpg")
    assert code in (400, 404)
    code, _ = admin.json("/api/photos/999999")
    assert code == 404


def test_смена_пароля_сбрасывает_сессию(server):
    """После смены пароля старый токен должен умереть, иначе утечка навсегда."""
    from conftest import Client
    c = Client(server.base)
    assert c.login("ksusha", "ksushapass1")[0] == 200
    old_cookie = c.cookie
    code, data = c.json("/api/password", "POST",
                        {"old": "ksushapass1", "new": "ksusha-new-2"})
    assert code == 200, data
    # Клиент получил новый токен и продолжает работать...
    assert c.json("/api/me")[0] == 200
    # ...а старый токен — нет.
    stale = Client(server.base)
    stale.cookie = old_cookie
    assert stale.json("/api/me")[0] in (401, 403)
    # Вернём пароль, чтобы другие тесты не зависели от порядка.
    assert c.json("/api/password", "POST",
                  {"old": "ksusha-new-2", "new": "ksushapass1"})[0] == 200
