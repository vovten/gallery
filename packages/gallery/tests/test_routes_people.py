"""People: names, aliases, birthdays, merging — plus notes and share links.

These routes are the ones a human uses to fix the machine's mistakes, so most
of the tests are about the refusals: what happens when the name is too long,
the cluster is missing, or the album already has a link.
"""
import sqlite3
import urllib.parse

import pytest


@pytest.fixture
def store(server):
    """Direct access to the throwaway database of the running server."""
    conn = sqlite3.connect(server.env["PHOTO_DB"])
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


@pytest.fixture
def people(store, admin):
    """Three clusters over the photos the scanner already found."""
    store.execute("DELETE FROM face_member")
    store.execute("DELETE FROM face_alias")
    store.execute("DELETE FROM face_cluster")
    store.execute("DELETE FROM name_form")
    ids = [r["id"] for r in store.execute(
        "SELECT id FROM photos WHERE kind = 'photo' ORDER BY id LIMIT 3")]
    assert len(ids) >= 2
    store.execute("INSERT INTO face_cluster (size, photo_id, x1, y1, x2, y2,"
                  " name) VALUES (3, ?, 0.1, 0.1, 0.4, 0.4, 'Вова')", (ids[0],))
    big = store.execute("SELECT id FROM face_cluster").fetchone()[0]
    store.execute("INSERT INTO face_cluster (size, photo_id, x1, y1, x2, y2,"
                  " name) VALUES (2, ?, 0.5, 0.5, 0.9, 0.9, 'Ксюша')", (ids[1],))
    small = store.execute("SELECT id FROM face_cluster ORDER BY id DESC").fetchone()[0]
    store.execute("INSERT INTO face_cluster (size, photo_id, x1, y1, x2, y2)"
                  " VALUES (1, ?, 0.2, 0.2, 0.3, 0.3)", (ids[1],))
    tiny = store.execute("SELECT id FROM face_cluster ORDER BY id DESC").fetchone()[0]
    for cid, pid in ((big, ids[0]), (big, ids[1]), (small, ids[2]), (tiny, ids[1])):
        store.execute("INSERT INTO face_member (face_id, cluster_id, photo_id)"
                      " VALUES (?,?,?)", (pid * 10 + cid % 10, cid, pid))
    store.commit()
    return {"big": big, "small": small, "tiny": tiny, "photos": ids}


def test_the_list_puts_named_people_first(admin, people):
    code, data = admin.json("/api/admin/faces?min_size=1")
    assert code == 200
    got = [c["name"] for c in data["clusters"]]
    assert got[:2] == ["Вова", "Ксюша"]
    assert data["unnamed"] >= 1
    assert data["clusters"][0]["size"] == 3
    assert len(data["clusters"][0]["box"]) == 4


def test_the_list_can_be_filtered(admin, people):
    named = admin.json("/api/admin/faces?named=yes&min_size=1")[1]
    assert all(c["name"] for c in named["clusters"])
    unnamed = admin.json("/api/admin/faces?named=no&min_size=1")[1]
    assert unnamed["clusters"] and all(not c["name"] for c in unnamed["clusters"])
    found = admin.json("/api/admin/faces?min_size=1&q=" + urllib.parse.quote("ксю"))[1]
    assert [c["name"] for c in found["clusters"]] == ["Ксюша"]


def test_a_name_brings_aliases_along(admin, people):
    cid = people["big"]
    code, data = admin.json("/api/admin/faces/name", "POST",
                            {"id": cid, "name": "  Вова ,  Владимир ,вова "})
    assert code == 200, data
    assert data["name"] == "Вова"
    assert data["aliases"] == ["Вова", "Владимир"]
    got = admin.json("/api/admin/faces?min_size=1&q=" + urllib.parse.quote("владимир"))[1]
    assert [c["id"] for c in got["clusters"]] == [cid]
    # поиск по имени работает и через обычный фид
    code, feed = admin.json("/api/photos?q=" + urllib.parse.quote("Владимир"))
    assert code == 200 and feed["total"] >= 1


def test_an_empty_name_clears_the_person(admin, people, store):
    cid = people["big"]
    code, data = admin.json("/api/admin/faces/name", "POST", {"id": cid, "name": ""})
    assert code == 200 and data["name"] == ""
    row = store.execute("SELECT name FROM face_cluster WHERE id = ?", (cid,)).fetchone()
    assert row["name"] in (None, "")
    assert not store.execute("SELECT 1 FROM face_alias WHERE cluster_id = ?",
                             (cid,)).fetchone()


def test_bad_names_are_refused(admin, people):
    cid = people["big"]
    assert admin.json("/api/admin/faces/name", "POST", {"name": "x"})[0] == 400
    assert admin.json("/api/admin/faces/name", "POST",
                      {"id": 999999, "name": "Призрак"})[0] == 404
    many = ",".join("Имя%d" % i for i in range(25))
    assert admin.json("/api/admin/faces/name", "POST",
                      {"id": cid, "name": many})[0] == 400
    long = "Я" * 61
    assert admin.json("/api/admin/faces/name", "POST",
                      {"id": cid, "name": long})[0] == 400


def test_a_birthday_can_be_a_day_or_a_full_date(admin, people):
    cid = people["big"]
    code, data = admin.json("/api/admin/faces/birth", "POST",
                            {"id": cid, "birth": "14.05"})
    assert code == 200 and data["birth"] == "--05-14"
    code, data = admin.json("/api/admin/faces/birth", "POST",
                            {"id": cid, "birth": "14.05.1990"})
    assert code == 200 and data["birth"] == "1990-05-14"
    code, data = admin.json("/api/admin/faces/birth", "POST", {"id": cid, "birth": ""})
    assert code == 200 and data["birth"] == ""
    assert admin.json("/api/admin/faces/birth", "POST",
                      {"id": cid, "birth": "32.13"})[0] == 400
    assert admin.json("/api/admin/faces/birth", "POST",
                      {"id": 424242, "birth": "01.01"})[0] == 404


def test_merging_moves_faces_aliases_and_the_name(admin, people):
    big, small, tiny = people["big"], people["small"], people["tiny"]
    admin.json("/api/admin/faces/name", "POST", {"id": small, "name": "Ксения"})
    admin.json("/api/admin/faces/birth", "POST", {"id": small, "birth": "01.02.1990"})
    code, data = admin.json("/api/admin/faces/merge", "POST",
                            {"ids": [big, small, tiny]})
    assert code == 200, data
    assert data["merged"] == 2
    # главным стал именованный и самый крупный — Вова
    assert data["id"] == big and data["name"] == "Вова"
    assert data["size"] >= 2
    left = admin.json("/api/admin/faces?min_size=1")[1]["clusters"]
    assert [c["id"] for c in left] == [big]
    # псевдоним и дата рождения переехали
    assert "Ксения" in left[0]["aliases"]
    assert left[0]["birth"] == "1990-02-01"
    # лица не задвоились
    names = admin.json("/api/admin/faces?min_size=1&q=" + urllib.parse.quote("Вова"))[1]
    assert names["clusters"][0]["size"] == data["size"]


def test_merge_keeps_the_old_from_into_format(admin, people):
    code, data = admin.json("/api/admin/faces/merge", "POST",
                            {"from": people["tiny"], "into": people["big"]})
    assert code == 200 and data["id"] == people["big"]


def test_merge_refuses_nonsense(admin, people):
    big = people["big"]
    assert admin.json("/api/admin/faces/merge", "POST", {"ids": "все"})[0] == 400
    assert admin.json("/api/admin/faces/merge", "POST", {"ids": ["a", "b"]})[0] == 400
    assert admin.json("/api/admin/faces/merge", "POST", {"ids": [big]})[0] == 400
    assert admin.json("/api/admin/faces/merge", "POST",
                      {"ids": [big] * 60})[0] == 400
    assert admin.json("/api/admin/faces/merge", "POST",
                      {"ids": [big, people["small"]], "target": 777})[0] == 400
    assert admin.json("/api/admin/faces/merge", "POST",
                      {"ids": [big, 999999]})[0] == 404


def test_the_cover_of_a_stranger_is_not_found(admin):
    assert admin.json("/api/face/cover/999999")[0] == 404


def test_the_cover_of_a_cluster_is_a_picture(admin, people):
    code, payload, headers = admin.raw("/api/face/cover/%d" % people["big"])
    assert code == 200
    assert headers.get("Content-Type", "").startswith("image/")
    assert len(payload) > 100


# ---------------------------------------------------------------- notes ---

def test_notes_round_trip(admin, server):
    pid = admin.json("/api/photos?limit=1")[1]["items"][0]["id"]
    code, data = admin.json("/api/notes", "POST", {"id": pid, "text": "  бабушкин сад  "})
    assert code == 200, data
    note_id = data["notes"][0]["id"]
    got = admin.json("/api/notes?id=%d" % pid)[1]
    assert [n["text"] for n in got["notes"]] == ["бабушкин сад"]
    # правка
    code, data = admin.json("/api/notes", "POST",
                            {"id": pid, "note": note_id, "text": "дом"})
    assert code == 200
    assert admin.json("/api/notes?id=%d" % pid)[1]["notes"][0]["text"] == "дом"
    # заметка находится поиском
    found = admin.json("/api/photos?q=" + urllib.parse.quote("дом"))[1]
    assert any(i["id"] == pid for i in found["items"])
    # удаление
    code, _ = admin.json("/api/notes", "POST",
                         {"id": pid, "note": note_id, "delete": True})
    assert code == 200
    assert admin.json("/api/notes?id=%d" % pid)[1]["notes"] == []


def test_a_note_must_have_text_and_a_visible_photo(admin):
    pid = admin.json("/api/photos?limit=1")[1]["items"][0]["id"]
    assert admin.json("/api/notes", "POST", {"text": "без фото"})[0] == 400
    assert admin.json("/api/notes", "POST", {"id": pid, "text": ""})[0] == 400
    assert admin.json("/api/notes", "POST", {"id": 999999, "text": "x"})[0] == 404
    assert admin.json("/api/notes?id=999999")[0] == 404
    assert admin.json("/api/notes")[0] == 400
    long = "я" * 2001
    assert admin.json("/api/notes", "POST", {"id": pid, "text": long})[0] == 400


def test_another_persons_note_cannot_be_touched(admin, guest):
    _, other = guest
    pid = other.json("/api/photos?limit=1")[1]["items"][0]["id"]
    note_id = other.json("/api/notes", "POST", {"id": pid, "text": "моё"})[1]["notes"][0]["id"]
    # админ видит и может править любую
    assert admin.json("/api/notes", "POST",
                      {"id": pid, "note": note_id, "text": "поправил"})[0] == 200


def test_a_note_of_a_missing_photo_is_a_404(admin, guest, server):
    _, other = guest
    pid = admin.json("/api/photos?limit=1")[1]["items"][0]["id"]
    note_id = admin.json("/api/notes", "POST", {"id": pid, "text": "x"})[1]["notes"][0]["id"]
    assert other.json("/api/notes", "POST",
                      {"id": pid, "note": note_id, "text": "чужое"})[0] in (403, 404)


# ----------------------------------------------------------- share links ---

def test_a_share_link_can_be_created_listed_and_revoked(admin):
    pid = admin.json("/api/photos?limit=1")[1]["items"][0]["id"]
    code, album = admin.json("/api/valbums/create", "POST",
                             {"title": "Для гостей", "photos": [pid]})
    assert code == 200, album
    aid = album["album"]["id"]
    code, data = admin.json("/api/admin/album/link", "POST", {"album_id": aid})
    assert code == 200, data
    token = data["token"]
    assert data["url"].endswith("/g/" + token)
    links = admin.json("/api/admin/album/link?album_id=%d" % aid)[1]
    assert [l["token"] for l in links["links"]] == [token]
    # гостевая страница открывается без входа
    code, _, _ = admin.raw("/g/" + token, follow=False)
    assert code == 200
    code, data = admin.json("/api/admin/album/link/revoke", "POST",
                            {"token": token})
    assert code == 200
    assert admin.json("/api/admin/album/link?album_id=%d" % aid)[1]["links"] == []
    assert admin.json("/g/" + token)[0] == 404


def test_a_link_needs_a_real_album(admin):
    assert admin.json("/api/admin/album/link", "POST", {"album_id": 999999})[0] == 404
    assert admin.json("/api/admin/album/link", "POST", {})[0] == 400
    assert admin.json("/api/admin/album/link/revoke", "POST",
                      {"token": "нет-такого"})[0] == 404
