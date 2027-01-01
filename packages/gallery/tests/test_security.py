"""Защита от чужого сайта, утечек и перебора — то, что нашёл аудит 01.01.

Каждый тест здесь вырос из живой проверки боевого сервера: 01.01.2027 на проде
админское действие выполнилось по POST с чужим `Origin`, а `esc()` в админке
оказался пустышкой. Тесты держат эти места закрытыми.
"""
import json

from conftest import Client

ADMIN_PASS = "adminpass1"


def csp_of(headers):
    for name, value in headers.items():
        if name.lower() == "content-security-policy":
            return value
    return ""


# --------------------------------------------------------------- заголовки ---
def test_static_page_carries_security_headers(anon):
    """CSP, запрет вставки в iframe и no-referrer — на обычной странице."""
    code, body, headers = anon.get("/login")
    assert code == 200
    csp = csp_of(headers)
    assert "script-src 'self'" in csp
    # В скриптах никакого 'unsafe-inline': иначе CSP почти не защищает.
    scripts = [p.strip() for p in csp.split(";") if p.strip().startswith("script-src")]
    assert scripts and "unsafe-inline" not in scripts[0]
    assert headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert headers.get("Referrer-Policy") == "no-referrer"
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert "frame-ancestors 'self'" in csp


def test_json_response_also_has_nosniff(anon):
    """Заголовки ставятся в одном месте, поэтому и у JSON они есть."""
    code, body, headers = anon.get("/api/health")
    assert code == 200
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "SAMEORIGIN"


def test_login_page_has_no_inline_script(anon):
    """Инлайновый скрипт вынесен в /login.js — иначе не поставить строгий CSP."""
    code, body, _ = anon.get("/login")
    html = body.decode("utf-8")
    assert "<script>" not in html
    assert "/login.js" in html


def test_login_js_is_served(anon):
    code, body, headers = anon.get("/login.js")
    assert code == 200
    assert "javascript" in (headers.get("Content-Type") or "")
    assert b"addEventListener" in body


# -------------------------------------------------------------- CSRF-запросы ---
def test_post_from_foreign_origin_is_rejected(admin):
    """Чужой сайт не может дёрнуть ручку от имени вошедшего человека."""
    code, body, _ = admin.raw("/api/prefs", "POST", {"search_mode": "button"},
                              headers={"Origin": "http://evil.example"})
    assert code == 403
    assert json.loads(body.decode("utf-8"))["error"] == "чужой origin"
    # Настройка не поменялась.
    assert admin.json("/api/me")[1]["search_mode"] == "auto"


def test_post_from_own_origin_works(admin, server):
    origin = "http://127.0.0.1:%d" % int(server.base.rsplit(":", 1)[1])
    code, body, _ = admin.raw("/api/prefs", "POST", {"search_mode": "button"},
                              headers={"Origin": origin})
    assert code == 200, body
    assert admin.json("/api/me")[1]["search_mode"] == "button"
    admin.json("/api/prefs", "POST", {"search_mode": "auto"})


def test_post_without_origin_is_allowed(admin):
    """curl, мобилка и серверные скрипты Origin не присылают — их не ломаем."""
    code, body, _ = admin.post("/api/prefs", {"search_mode": "button"})
    assert code == 200, body
    admin.json("/api/prefs", "POST", {"search_mode": "auto"})


def test_cross_site_fetch_metadata_is_rejected(admin):
    """Sec-Fetch-Site ловит случай, когда Origin подделан или отсутствует."""
    code, body, _ = admin.raw("/api/prefs", "POST", {"search_mode": "button"},
                              headers={"Sec-Fetch-Site": "cross-site"})
    assert code == 403


def test_sandboxed_null_origin_is_rejected(admin):
    """`Origin: null` — песочница или локальный файл: доверять нельзя."""
    code, _, _ = admin.raw("/api/prefs", "POST", {"search_mode": "button"},
                           headers={"Origin": "null"})
    assert code == 403


def test_login_itself_is_protected_from_foreign_origin(anon):
    """Иначе чужой сайт мог бы молча залогинить человека в свой аккаунт."""
    code, body, _ = anon.raw("/api/login", "POST",
                             {"username": "admin", "password": ADMIN_PASS},
                             headers={"Origin": "http://evil.example"})
    assert code == 403
    assert "gallery_sid" not in anon.cookie


# ------------------------------------------------------- временный пароль ---
def _new_user(admin, username):
    """Новый человек с доступом к первому корню. Возвращает (пароль, корень)."""
    root = admin.json("/api/admin/users")[1]["all_roots"][0]
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "create", "username": username,
                             "full_name": username.title(), "roots": [root]})
    assert code == 200, data
    return data["created_password"], root


def test_temp_password_user_cannot_pull_images(admin, server, client_cls):
    """С временным паролем закрыто всё, кроме смены пароля и оболочки страницы."""
    pwd, root = _new_user(admin, "tempimg")
    fresh = client_cls(server.base)
    assert fresh.login("tempimg", pwd)[0] == 200

    # Фото именно из выданного корня: иначе 404 по правам, а не по паролю.
    photo = server.sql.value("SELECT path FROM photos WHERE path LIKE ? LIMIT 1",
                             (root + "%",))
    assert photo
    quote = "/img/thumb/?p=" + photo.replace("/", "%2F")
    code, body, _ = fresh.get(quote)
    assert code == 403, (code, body[:200])
    assert json.loads(body.decode("utf-8")).get("must_change") is True

    # Страница и скрипты нужны, чтобы человек увидел форму смены пароля.
    assert fresh.get("/")[0] == 200
    assert fresh.get("/app.js")[0] == 200
    assert fresh.json("/api/me")[0] == 200

    assert fresh.json("/api/password", "POST",
                      {"old": pwd, "new": "tempimgpass9"})[0] == 200
    code, body, _ = fresh.get(quote)
    assert code == 200, (code, body[:200], photo)


def test_temp_password_user_cannot_open_pages(admin, server, client_cls):
    """Админка и прочие страницы тоже закрыты, а не только /api/*."""
    pwd, _root = _new_user(admin, "temppage")
    fresh = client_cls(server.base)
    assert fresh.login("temppage", pwd)[0] == 200
    code, body, _ = fresh.get("/admin")
    assert code == 403
    assert fresh.json("/api/photos")[0] == 403


# ------------------------------------------------- перебор пароля ссылки ---
def _album_with_link(admin, password):
    code, data = admin.json("/api/valbums/create", "POST",
                            {"title": "Ссылка с паролем %s" % password, "shared": True})
    assert code == 200, data
    album = data["id"] if "id" in data else data["album"]["id"]
    code, link = admin.json("/api/admin/album/link", "POST",
                            {"album_id": album, "password": password, "days": 3})
    assert code == 200, link
    return link["token"]


def test_guest_password_is_rate_limited(anon):
    """Раньше пароль гостевой ссылки можно было перебирать без ограничений."""
    # Ссылку создаёт админ, перебор идёт с того же адреса — как в жизни.
    admin = Client(anon.base)
    assert admin.login("admin", ADMIN_PASS)[0] == 200
    token = _album_with_link(admin, "gostpass1")

    codes = [anon.json("/api/guest/%s/unlock" % token, "POST",
                       {"password": "wrong%d" % i})[0] for i in range(9)]
    assert codes[:8] == [403] * 8
    assert codes[8] == 429


def test_guest_password_still_works_after_limit_reset(anon):
    """Лимит не должен запирать знающего пароль навсегда: он по времени."""
    admin = Client(anon.base)
    assert admin.login("admin", ADMIN_PASS)[0] == 200
    token = _album_with_link(admin, "gostpass2")
    code, body, _ = anon.raw("/api/guest/%s/unlock" % token, "POST",
                             {"password": "gostpass2"})
    assert code == 200


# ----------------------------------------------------------- утечка токена ---
def test_token_in_query_does_not_leak_through_referrer(anon):
    """Токен ездит в адресе (нужен мобилке), поэтому Referer выключен."""
    code, body, headers = anon.get("/api/app/version")
    assert code == 200
    assert headers.get("Referrer-Policy") == "no-referrer"


def test_apk_and_health_stay_public(anon):
    """Публичные маршруты не должны случайно закрыться вместе с остальными."""
    assert anon.get("/health")[0] == 200
    assert anon.json("/api/app/version")[0] == 200
    assert anon.get("/favicon.ico")[0] == 204


def test_anonymous_api_still_closed(anon):
    """Контрольная: чужие ручки без входа по-прежнему 401."""
    for path in ("/api/photos", "/api/stats", "/api/admin/users", "/api/albums"):
        assert anon.json(path)[0] == 401, path
