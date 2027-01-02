"""Query parsing: names, kin terms, dates and the phrase «ask the archive».

Everything here is pure: a database with a few rows and a string.  That is why
the tests are cheap and why they cover the ugly cases — «Юра Селюнин» instead
of «Селюнин Юра», a kin word that belongs to nobody, two people with one name.
"""
import datetime
import os

import time

import pytest

from gallery import app as gapp
from gallery import runtime as rt

ROOT = None


def ts(*args):
    return datetime.datetime(*args, tzinfo=datetime.timezone.utc).timestamp()


@pytest.fixture
def store(app, conn, admin_user):
    global ROOT
    ROOT = rt.ROOTS[0]
    for table in ("photos", "face_cluster", "face_member", "face_alias",
                  "name_form", "user_kin", "city_cache"):
        try:
            conn.execute("DELETE FROM " + table)
        except Exception:  # noqa: BLE001 — таблицы city_cache может не быть
            pass
    yield conn
    conn.execute("DELETE FROM photos")
    conn.execute("DELETE FROM face_cluster")
    conn.execute("DELETE FROM user_kin")
    conn.commit()


def handler(app):
    return app.Handler.__new__(app.Handler)


def photo(conn, name, when, folder="2024", **kw):
    path = os.path.join(ROOT, folder, name)
    conn.execute(
        "INSERT OR IGNORE INTO photos (path, root, rel, name, ext, size, mtime,"
        " taken, taken_fixed, w, h, kind, name_fold, place, lat, lon)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (path, ROOT, os.path.join(folder, name), name,
         os.path.splitext(name)[1].lstrip("."), 1000, when, when, 1,
         kw.get("w", 1600), kw.get("h", 1200), kw.get("kind", "photo"),
         gapp.fold(name), kw.get("place"), kw.get("lat"), kw.get("lon")))
    return conn.execute("SELECT id FROM photos WHERE path = ?", (path,)).fetchone()[0]


def person(conn, name, birth=None, size=3, pid=1, aliases=()):
    conn.execute("INSERT INTO face_cluster (size, photo_id, x1, y1, x2, y2,"
                 " name, birth) VALUES (?,?,0.1,0.1,0.4,0.4,?,?)",
                 (size, pid, name, birth))
    cid = conn.execute("SELECT id FROM face_cluster ORDER BY id DESC").fetchone()[0]
    for alias in (name,) + tuple(aliases):
        conn.execute("INSERT OR IGNORE INTO face_alias (cluster_id, alias, alias_fold)"
                     " VALUES (?,?,?)", (cid, alias, gapp.fold(alias)))
    gapp.rebuild_name_forms(conn, cid)
    return cid


# --------------------------------------------------------------- parsing ---

def test_a_name_is_found_and_the_rest_is_left_for_the_search(store, admin_user):
    cid = person(store, "Вова")
    got = gapp.Handler._parse_query(handler(gapp), store, "Вова на даче", admin_user)
    assert got["clusters"] == [cid]
    assert got["rest"] == "даче"          # «на» — служебное слово
    assert got["kind"] == "name" and got["person"] == "Вова"


def test_a_bare_name_goes_before_a_full_one(store, admin_user):
    """«Юра» — это папа, «Селюнин Юра» — друг: без фамилии пишут о своих."""
    friend = person(store, "Селюнин Юра")
    father = person(store, "Юра")
    got = gapp.Handler._parse_query(handler(gapp), store, "Юра", admin_user)
    assert got["clusters"][0] == father
    assert friend in got["clusters"]


def test_word_order_does_not_matter(store, admin_user):
    cid = person(store, "Селюнин Юра")
    for text in ("Селюнин Юра", "Юра Селюнин"):
        got = gapp.Handler._parse_query(handler(gapp), store, text, admin_user)
        assert got["clusters"] == [cid], text


def test_a_kin_word_belongs_to_the_person_who_named_it(store, admin_user):
    mom = person(store, "Ольга")
    store.execute("INSERT INTO user_kin (user_id, term, term_fold, cluster_id)"
                  " VALUES (?,?,?,?)", (admin_user["id"], "мама",
                                        gapp.fold("мама"), mom))
    store.commit()
    got = gapp.Handler._parse_query(handler(gapp), store, "мама на море", admin_user)
    assert got["clusters"] == [mom] and got["kind"] == "kin"
    assert got["person"] == "мама"
    # тот же запрос у другого человека — родни нет, имя не находится
    other = dict(admin_user)
    other["id"] = admin_user["id"] + 9999
    got = gapp.Handler._parse_query(handler(gapp), store, "мама на море", other)
    assert got["clusters"] == [] and got["kin_unbound"] == "мама"


def test_two_brothers_are_both_returned(store, admin_user):
    a = person(store, "Антон")
    b = person(store, "Артём")
    for cid in (a, b):
        store.execute("INSERT INTO user_kin (user_id, term, term_fold, cluster_id)"
                      " VALUES (?,?,?,?)", (admin_user["id"], "брат",
                                            gapp.fold("брат"), cid))
    store.commit()
    got = gapp.Handler._parse_query(handler(gapp), store, "брат", admin_user)
    assert got["clusters"] == [a, b]


def test_the_birthday_phrase_is_recognised_and_stripped(store, admin_user):
    cid = person(store, "Мама", birth="--05-10")
    store.execute("INSERT INTO user_kin (user_id, term, term_fold, cluster_id)"
                  " VALUES (?,?,?,?)", (admin_user["id"], "мама",
                                        gapp.fold("мама"), cid))
    store.commit()
    got = gapp.Handler._parse_query(handler(gapp), store,
                                    "фото на день рождения мамы", admin_user)
    assert got["clusters"] == [cid]
    assert got["birthday"] is True
    assert "день" not in got["rest"] and "рождения" not in got["rest"]
    # «фото», «на», «день рождения» — служебные слова, искать по ним нечего
    assert got["rest"] == ""


def test_noise_words_do_not_become_a_search_string(store, admin_user):
    person(store, "Ксюша")
    got = gapp.Handler._parse_query(handler(gapp), store, "покажи фотографии", admin_user)
    assert got["clusters"] == []
    assert got["rest"] == ""


# ------------------------------------------------------------- the dates ---

def test_the_birthday_window_runs_a_week_forward():
    win = gapp.Handler._birth_window(["05-10"])
    assert win[0] == "05-10" and win[-1] == "05-17" and len(win) == 8


def test_the_window_wraps_around_new_year():
    win = gapp.Handler._birth_window(["12-30"])
    assert "12-30" in win and "01-06" in win


def test_the_window_survives_a_leap_day():
    assert gapp.Handler._birth_window(["02-29"])[0] == "02-29"


def test_a_broken_day_is_ignored():
    assert gapp.Handler._birth_window(["13-45", "нет"]) == []


# --------------------------------------------------- ask the archive ---

def test_a_year_month_and_city_are_cut_out_of_the_phrase(store):
    gapp.ASK_PLACES["list"] = []
    photo(store, "sea.jpg", ts(2024, 7, 1, 12), "2024/07", place="Сочи")
    store.commit()
    got = gapp.Handler._ask_extract(handler(gapp), store, "море в Сочи лето 2019")
    assert got["year"] == 2019 and got["years"] == [2019]
    assert got["months"] == [6, 7, 8]
    assert got["place"] == "Сочи"
    assert got["rest"] == "море"


def test_two_years_do_not_pick_one(store):
    got = gapp.Handler._ask_extract(handler(gapp), store, "2018 или 2019")
    assert got["years"] == [2018, 2019] and got["year"] is None


def test_last_year_and_this_year_are_relative_words(store):
    now = int(time.strftime("%Y", time.gmtime()))
    got = gapp.Handler._ask_extract(handler(gapp), store, "в прошлом году на даче")
    assert got["year"] == now - 1
    got = gapp.Handler._ask_extract(handler(gapp), store, "этим летом")
    assert got["year"] == now and got["months"] == [6, 7, 8]


def test_a_city_that_is_not_in_the_archive_stays_in_the_text(store):
    got = gapp.Handler._ask_extract(handler(gapp), store, "в Тмутаракани")
    assert got["place"] == ""
    assert "Тмутаракани" in got["rest"]


def test_noise_words_are_dropped_from_the_description(store):
    got = gapp.Handler._ask_extract(handler(gapp), store, "покажи мне фото на море")
    assert got["rest"] == "море"


# ------------------------------------------------------------- the tree ---

def test_the_tree_counts_years_and_months(store, admin_user):
    photo(store, "a.jpg", ts(2024, 5, 3, 12), "2024/05")
    photo(store, "b.jpg", ts(2024, 5, 4, 12), "2024/05")
    photo(store, "c.jpg", ts(2023, 1, 1, 12), "2023/01")
    store.commit()
    got = gapp.Handler._timeline(handler(gapp), {}, admin_user)
    assert got["total"] == 3
    years = {y["year"]: y for y in got["years"]}
    assert years[2024]["count"] == 2
    assert [m["count"] for m in years[2024]["months"]][4] == 2
    assert len(years[2024]["months"]) == 12
    assert years[2023]["count"] == 1


def test_the_tree_obeys_the_folder_filter(store, admin_user):
    photo(store, "a.jpg", ts(2024, 5, 3, 12), "2024/05")
    photo(store, "b.jpg", ts(2023, 1, 1, 12), "2023/01")
    store.commit()
    folder = os.path.join(ROOT, "2024")
    got = gapp.Handler._timeline(handler(gapp), {"dir": [folder]}, admin_user)
    assert got["total"] == 1 and got["years"][0]["year"] == 2024


def test_the_tree_of_a_stranger_is_empty(store):
    outsider = {"id": 999999, "is_admin": 0, "username": "никто", "roots": []}
    got = gapp.Handler._timeline(handler(gapp), {}, outsider)
    assert got == {"years": [], "total": 0}
