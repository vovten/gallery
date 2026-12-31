"""Phone upload: the whole chain over HTTP — check, begin, parts, done, abort.

The uploader is the only place where the server writes bytes sent by a stranger,
so the tests cover the refusals as carefully as the happy path: wrong offset,
wrong owner, short file, broken hash.
"""
import hashlib
import io
import os
import urllib.parse

from PIL import Image


def jpeg_bytes(color=(10, 120, 200), size=(48, 32)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def enable_upload(admin, user_id):
    code, data = admin.json("/api/admin/users", "POST",
                            {"action": "update", "id": user_id, "phone_upload": True})
    assert code == 200, data


def put_bytes(client, path, data, headers):
    return client.raw(path, "POST", data, headers=headers)


def test_upload_is_off_until_the_admin_allows_it(guest, admin):
    _, other = guest
    assert other.json("/api/upload/state")[1]["enabled"] is False
    assert other.json("/api/upload/check", "POST", {"hashes": []})[0] == 403
    code, data = other.json("/api/upload/begin", "POST",
                            {"name": "a.jpg", "size": 10, "hash": "0" * 64})
    assert code == 403 and "выключена" in data["error"]
    # Админ проверяет фичу на себе без отдельной галочки.
    assert admin.json("/api/upload/state")[1]["enabled"] is True


def test_upload_state_reports_quota_and_folder(admin):
    code, data = admin.json("/api/upload/state")
    assert code == 200
    assert data["quota"] > 0 and data["used"] >= 0
    assert data["folder"]


def test_full_upload_cycle(admin, server):
    payload = jpeg_bytes()
    digest = sha(payload)

    # 1. Ничего не знаем про этот файл.
    code, data = admin.json("/api/upload/check", "POST", {"hashes": [digest, "не-хеш"]})
    assert code == 200 and digest not in data["known"]

    # 2. Открываем сессию.
    code, begin = admin.json("/api/upload/begin", "POST",
                             {"name": "снимок.jpg", "size": len(payload),
                              "hash": digest, "taken": 1700000000})
    assert code == 200 and begin["offset"] == 0, begin
    sid = begin["id"]

    # 3. Льём двумя кусками: смещение — в заголовке, тело — сырое.
    head, tail = payload[:100], payload[100:]
    code, part, _ = put_bytes(admin, "/api/upload/part", head,
                              {"X-Upload-Id": sid, "X-Offset": "0"})
    assert code == 200, part
    # Не то смещение — 409 и в ответе сказано, сколько уже принято.
    code, body = admin.json("/api/upload/part", "POST", {})
    assert code in (400, 404)          # без заголовков это не наш кусок
    code, part, _ = put_bytes(admin, "/api/upload/part", b"x" * 5,
                              {"X-Upload-Id": sid, "X-Offset": "0"})
    assert code == 409
    code, part, _ = put_bytes(admin, "/api/upload/part", tail,
                              {"X-Upload-Id": sid, "X-Offset": str(len(head))})
    assert code == 200

    # 4. Закрываем — файл на месте, строка в базе есть.
    code, done = admin.json("/api/upload/done", "POST", {"id": sid})
    assert code == 200 and done["ok"], done
    pid = done["photo_id"]
    assert pid > 0 and os.path.exists(done["path"])
    assert os.path.getsize(done["path"]) == len(payload)

    # 5. Повторный check уже знает этот хеш — второй раз не льём.
    assert digest in admin.json("/api/upload/check", "POST", {"hashes": [digest]})[1]["known"]
    code, again = admin.json("/api/upload/begin", "POST",
                             {"name": "снимок.jpg", "size": len(payload), "hash": digest})
    assert code == 200 and again["exists"] is True and again["photo_id"] == pid

    # 6. Файл видно в ленте, дата — та, что сказал телефон.
    _, feed = admin.json("/api/photos?limit=200")
    mine = [i for i in feed["items"] if i["id"] == pid]
    assert mine, "загруженное фото не попало в ленту"
    assert mine[0]["date"].startswith("2023-11-1"), mine[0]["date"]

    # 7. Повторный done на закрытой сессии — идемпотентный ответ.
    code, repeat = admin.json("/api/upload/done", "POST", {"id": sid})
    assert code == 200 and repeat.get("exists") is True


def test_broken_hash_is_refused_before_any_bytes(admin):
    payload = jpeg_bytes((200, 10, 10))
    code, data = admin.json("/api/upload/begin", "POST",
                            {"name": "a.jpg", "size": len(payload), "hash": "не-хеш"})
    assert code == 400 and "Хеш" in data["error"]
    assert admin.json("/api/upload/begin", "POST",
                      {"name": "a.jpg", "size": 0, "hash": sha(payload)})[0] == 400


def test_short_file_is_not_accepted(admin):
    payload = jpeg_bytes((10, 200, 10))
    digest = sha(payload)
    code, begin = admin.json("/api/upload/begin", "POST",
                             {"name": "половина.jpg", "size": len(payload), "hash": digest})
    assert code == 200
    sid = begin["id"]
    assert put_bytes(admin, "/api/upload/part", payload[: len(payload) // 2],
                     {"X-Upload-Id": sid, "X-Offset": "0"})[0] == 200
    code, data = admin.json("/api/upload/done", "POST", {"id": sid})
    assert code == 400 and "не целиком" in data["error"]
    # Сессия жива: долить остаток можно и потом закрыть.
    assert put_bytes(admin, "/api/upload/part", payload[len(payload) // 2:],
                     {"X-Upload-Id": sid, "X-Offset": str(len(payload) // 2)})[0] == 200
    assert admin.json("/api/upload/done", "POST", {"id": sid})[0] == 200


def test_bytes_that_do_not_match_the_hash_are_dropped(admin):
    payload = jpeg_bytes((90, 90, 10))
    digest = sha(payload + b"other")
    code, begin = admin.json("/api/upload/begin", "POST",
                             {"name": "подмена.jpg", "size": len(payload), "hash": digest})
    sid = begin["id"]
    assert put_bytes(admin, "/api/upload/part", payload,
                     {"X-Upload-Id": sid, "X-Offset": "0"})[0] == 200
    code, data = admin.json("/api/upload/done", "POST", {"id": sid})
    assert code == 400 and "побился" in data["error"].lower()
    # Сессия выброшена — продолжать нечего.
    assert admin.json("/api/upload/done", "POST", {"id": sid})[0] == 404


def test_abort_forgets_the_session(admin):
    payload = jpeg_bytes((30, 30, 200))
    code, begin = admin.json("/api/upload/begin", "POST",
                             {"name": "отмена.jpg", "size": len(payload),
                              "hash": sha(payload)})
    sid = begin["id"]
    assert admin.json("/api/upload/abort", "POST", {"id": sid})[0] == 200
    assert put_bytes(admin, "/api/upload/part", payload,
                     {"X-Upload-Id": sid, "X-Offset": "0"})[0] == 404


def test_someone_elses_session_is_invisible(admin, guest):
    _, other = guest
    enable_upload(admin, [u for u in admin.json("/api/admin/users")[1]["users"]
                          if u["username"] == "ksusha"][0]["id"])
    payload = jpeg_bytes((120, 40, 120))
    code, begin = admin.json("/api/upload/begin", "POST",
                             {"name": "чужое.jpg", "size": len(payload),
                              "hash": sha(payload)})
    sid = begin["id"]
    # Чужой ни долить, ни закрыть не может — 404, чтобы не подтверждать сессию.
    assert put_bytes(other, "/api/upload/part", payload,
                     {"X-Upload-Id": sid, "X-Offset": "0"})[0] == 404
    assert other.json("/api/upload/done", "POST", {"id": sid})[0] == 404
    assert other.json("/api/upload/abort", "POST", {"id": sid})[0] == 200


def test_unknown_upload_action_is_404(admin):
    assert admin.json("/api/upload/" + urllib.parse.quote("нет-такой"), "POST", {})[0] == 404


def test_part_without_headers_is_refused(admin):
    code, data = admin.json("/api/upload/part", "POST", {})
    assert code in (400, 404)


def test_uploaded_file_is_found_by_name(admin):
    payload = jpeg_bytes((5, 5, 5))
    name = "уникальное-имя-для-поиска.jpg"
    digest = sha(payload)
    code, begin = admin.json("/api/upload/begin", "POST",
                             {"name": name, "size": len(payload), "hash": digest})
    sid = begin["id"]
    assert put_bytes(admin, "/api/upload/part", payload,
                     {"X-Upload-Id": sid, "X-Offset": "0"})[0] == 200
    assert admin.json("/api/upload/done", "POST", {"id": sid})[0] == 200
    code, found = admin.json("/api/photos?q=" + urllib.parse.quote("уникальное"))
    assert code == 200 and found["total"] >= 1
    assert any(name in i["path"] for i in found["items"]), found["items"]
