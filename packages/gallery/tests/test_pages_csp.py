"""Страницы, которые отдаются как есть: ни одного инлайнового скрипта.

CSP галереи — `script-src 'self'` без 'unsafe-inline'. Браузер в этом режиме
молча не выполняет `<script>` без src: страница выглядит целой, но не работает.
Так уже случилось с гостевой ссылкой — сетка оставалась пустой, а кнопки
«Загрузить» и «Открыть» не нажимались. Проверяем это тестом, а не глазами.
"""
import os
import re


def make_link(admin):
    aid = admin.json("/api/valbums/create", "POST",
                     {"title": "Проверка CSP", "shared": True})[1]["album"]["id"]
    code, data = admin.json("/api/admin/album/link", "POST", {"album_id": aid})
    assert code == 200, data
    return data["token"]


def _inline_scripts(html):
    """Куски `<script>` без src — ровно то, что запрещает политика."""
    out = []
    for m in re.finditer(r"<script(?P<attrs>[^>]*)>(?P<body>.*?)</script>",
                         html, re.S | re.I):
        if "src=" not in m.group("attrs"):
            out.append(m.group("body"))
    return out


def test_guest_page_has_no_inline_script(admin, anon):
    token = make_link(admin)
    code, body, _ = anon.raw("/g/" + token)
    assert code == 200
    html = body.decode("utf-8")
    assert _inline_scripts(html) == []
    assert '<script src="/guest.js"></script>' in html
    # токен и флаги едут в data-атрибутах: подстановка в текст скрипта меняла
    # бы его содержимое на каждую ссылку
    assert 'data-token="%s"' % token in html
    assert "data-upload=" in html and "data-lock=" in html


def test_guest_js_is_served_anonymously(anon):
    code, body, headers = anon.raw("/guest.js")
    assert code == 200
    assert "javascript" in (headers.get("Content-Type") or "")
    js = body.decode("utf-8")
    # берёт значения из data-атрибутов, а не из подстановки в шаблоне
    assert "document.body.dataset" in js
    assert "{{" not in js
    # и умеет ровно то, ради чего страница существует
    assert "/api/guest/" in js


def test_share_page_has_no_inline_script(admin, anon, server):
    src = os.path.join(server.admin_root, "2024", "05", "p0.jpg")
    _, data = admin.json("/api/share", "POST", {"p": src})
    code, body, _ = anon.raw("/share/" + data["token"])
    assert code == 200
    html = body.decode("utf-8")
    assert _inline_scripts(html) == []
    assert '<script src="/share.js"></script>' in html
    code, js, headers = anon.raw("/share.js")
    assert code == 200 and "javascript" in (headers.get("Content-Type") or "")
    assert "intent://" in js.decode("utf-8")
