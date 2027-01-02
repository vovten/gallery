"""Events: holidays, birthdays, trips and semantic themes.

``_events_compute`` is the heaviest piece of the server that never touches the
network: it walks the whole library in memory and decides what the shelf
suggests.  The tests seed rows straight into the throwaway database and lower
the thresholds -- the production numbers (8 photos per holiday, 60 per trip)
exist because the live archive has 28 thousand photos, not because the logic
needs them.
"""
import datetime
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from gallery import app as gapp
from gallery import runtime as rt


def ts(*args):
    """UTC timestamp for a wall-clock date, so the maths stays readable."""
    return datetime.datetime(*args, tzinfo=datetime.timezone.utc).timestamp()


# --------------------------------------------------------------- seeding ---

def add_photo(conn, name, when, folder="2024", place=None, lat=None, lon=None,
              w=1600, h=1200, kind="photo", fixed=True, mtime=None,
              root=None, rel=None):
    path = os.path.join(root or gapp.ROOTS[0], folder, name)
    conn.execute(
        "INSERT OR IGNORE INTO photos (path, root, rel, name, ext, size, mtime,"
        " taken, taken_fixed, w, h, kind, name_fold, place, lat, lon)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (path, root or gapp.ROOTS[0], rel or os.path.join(folder, name), name,
         os.path.splitext(name)[1].lstrip("."), 1000,
         mtime if mtime is not None else when, when, 1 if fixed else 0,
         w, h, kind, gapp.fold(name), place, lat, lon))
    return conn.execute("SELECT id FROM photos WHERE path = ?", (path,)).fetchone()[0]


def clear(conn):
    for table in ("photos", "face_cluster", "face_member", "album_photos",
                  "doc_label", "doc_flags", "event_skip", "albums"):
        conn.execute("DELETE FROM " + table)
    conn.commit()


@pytest.fixture
def events(app, conn, admin_user):
    """A shelf with lowered thresholds and no cache between tests."""
    clear(conn)
    saved = {name: getattr(app, name) for name in
             ("EV_HOL_MIN", "EV_BD_MIN", "EV_PLACE_MIN", "EV_HOME_MIN",
              "EV_BATCH_RUN", "EV_PERSON_MIN", "EV_TTL", "SEARCH_URL")}
    rt.EV_HOL_MIN = 2
    rt.EV_BD_MIN = 2
    rt.EV_PLACE_MIN = 3
    rt.EV_HOME_MIN = 4
    rt.EV_BATCH_RUN = 20
    rt.EV_CACHE.update({"ts": 0.0, "user": None, "data": None, "stale": True})
    rt.TH_CACHE.clear()
    yield app, conn, admin_user
    for name, value in saved.items():
        setattr(app, name, value)
    clear(conn)


def handler(app):
    """A bare handler: the shelf helpers never touch sockets, only self._…"""
    return app.Handler.__new__(app.Handler)


def compute(app, user, tz=None, inst=None):
    return (inst or handler(app))._events_compute(user, tz)


def titles(evs):
    return [e["title"] for e in evs]


def by_kind(evs, kind):
    return [e for e in evs if e["kind"] == kind]


# -------------------------------------------------------------- holidays ---

def test_new_year_splits_by_year_and_uses_the_biggest_cover(events):
    app, conn, user = events
    add_photo(conn, "a.jpg", ts(2024, 1, 1, 12), "2024/01", w=800, h=600)
    add_photo(conn, "b.jpg", ts(2024, 1, 1, 13), "2024/01", w=2000, h=1500)
    add_photo(conn, "c.jpg", ts(2023, 12, 31, 22), "2023/12", w=1000, h=700)
    conn.commit()
    evs = by_kind(compute(app, user), "holiday")
    assert titles(evs) == ["Новый год · 2024"]
    ev = evs[0]
    assert ev["photos"] == 3 and ev["count"] == 3
    # 31 декабря 2023 — тот же праздник, год тот, в который его встречали
    assert ev["cover_path"].endswith("b.jpg")
    assert ev["key"] == "ph:ny:2024"


def test_one_album_per_holiday_and_year(events):
    app, conn, user = events
    for day in (1, 7):
        add_photo(conn, "n%d.jpg" % day, ts(2024, 1, 1, 10 + day), "2024/01")
        add_photo(conn, "x%d.jpg" % day, ts(2024, 1, 7, 10 + day), "2024/01")
    conn.commit()
    evs = by_kind(compute(app, user), "holiday")
    assert sorted(titles(evs)) == ["Новый год · 2024", "Рождество 2024"]


def test_too_few_photos_make_no_holiday(events):
    app, conn, user = events
    add_photo(conn, "a.jpg", ts(2024, 5, 9, 12), "2024/05")
    conn.commit()
    assert by_kind(compute(app, user), "holiday") == []


def test_an_untrusted_date_kills_the_holiday(events):
    """A camera without a clock stamps one day on a whole summer folder."""
    app, conn, user = events
    for i, folder in enumerate(("Отпуск 2006", "Дача 2007", "Баня 2008")):
        for j in range(2):
            add_photo(conn, "%d-%d.jpg" % (i, j), ts(2005, 1, 1, 12),
                      folder, fixed=False, mtime=ts(2005, 1, 1, 12))
    conn.commit()
    assert by_kind(compute(app, user), "holiday") == []


def test_a_prehistoric_year_is_refused_outright(events):
    app, conn, user = events
    for j in range(3):
        add_photo(conn, "old%d.jpg" % j, ts(1980, 1, 1, 12), "1980")
    conn.commit()
    assert by_kind(compute(app, user), "holiday") == []


def test_tiny_pictures_and_duplicate_downloads_are_not_photos(events):
    app, conn, user = events
    add_photo(conn, "icon.jpg", ts(2024, 1, 1, 12), "2024/01", w=120, h=90)
    add_photo(conn, "1 (2).jpg", ts(2024, 1, 1, 13), "2024/01")
    add_photo(conn, "real1.jpg", ts(2024, 1, 1, 14), "2024/01")
    add_photo(conn, "real2.jpg", ts(2024, 1, 1, 15), "2024/01")
    conn.commit()
    evs = by_kind(compute(app, user), "holiday")
    assert titles(evs) == ["Новый год · 2024"]
    assert evs[0]["photos"] == 2


def test_a_rapid_burst_is_an_upload_not_a_shot(events):
    """Twenty frames per second for minutes is a download, not a camera."""
    app, conn, user = events
    base = ts(2024, 1, 1, 12)
    for j in range(25):
        add_photo(conn, "burst%02d.jpg" % j, base + j * 0.5, "2024/01",
                  mtime=base + j * 0.5)
    conn.commit()
    assert compute(app, user) == []


def test_documents_and_albums_are_left_out(events):
    app, conn, user = events
    p1 = add_photo(conn, "a.jpg", ts(2024, 1, 1, 12), "2024/01")
    add_photo(conn, "b.jpg", ts(2024, 1, 1, 13), "2024/01")
    add_photo(conn, "c.jpg", ts(2024, 1, 1, 14), "2024/01")
    conn.execute("INSERT INTO album_photos (album_id, photo_id, ts) VALUES (1,?,0)",
                 (p1,))
    conn.commit()
    ev = by_kind(compute(app, user), "holiday")[0]
    assert ev["photos"] == 2 and p1 not in ev["ids"]


def test_a_skipped_key_stays_away(events):
    app, conn, user = events
    for j in range(3):
        add_photo(conn, "a%d.jpg" % j, ts(2024, 1, 1, 12 + j), "2024/01")
    conn.commit()
    assert by_kind(compute(app, user), "holiday")
    conn.execute("INSERT INTO event_skip (key, created) VALUES ('ph:ny:2024', 0)")
    conn.commit()
    rt.EV_CACHE["stale"] = True
    assert by_kind(compute(app, user), "holiday") == []


# -------------------------------------------------------------- birthdays ---

def test_birthday_needs_a_name_and_a_date(events):
    app, conn, user = events
    p1 = add_photo(conn, "m1.jpg", ts(2024, 5, 10, 12), "2024/05")
    add_photo(conn, "m2.jpg", ts(2024, 5, 10, 13), "2024/05")
    conn.execute("INSERT INTO face_cluster (name, birth, size, photo_id)"
                 " VALUES ('Мама', '05-10', 0, ?)", (p1,))
    cid = conn.execute("SELECT id FROM face_cluster").fetchone()[0]
    conn.execute("INSERT INTO face_member (face_id, cluster_id, photo_id) VALUES (1,?,?)",
                 (cid, p1))
    conn.execute("INSERT INTO face_cluster (name, birth, size, photo_id)"
                 " VALUES ('Без даты', NULL, 0, ?)", (p1,))
    conn.commit()
    evs = by_kind(compute(app, user), "birthday")
    assert titles(evs) == ["ДР: Мама · 10 мая 2024"]
    assert evs[0]["photos"] == 2


def test_the_days_around_a_birthday_count_only_with_the_person(events):
    app, conn, user = events
    p1 = add_photo(conn, "m1.jpg", ts(2024, 5, 11, 12), "2024/05")
    p2 = add_photo(conn, "m2.jpg", ts(2024, 5, 12, 12), "2024/05")
    add_photo(conn, "x1.jpg", ts(2024, 5, 11, 15), "2024/05")   # без лица
    conn.execute("INSERT INTO face_cluster (name, birth, size, photo_id)"
                 " VALUES ('Юра', '05-10', 0, ?)", (p1,))
    cid = conn.execute("SELECT id FROM face_cluster").fetchone()[0]
    for pid in (p1, p2):
        conn.execute("INSERT INTO face_member (face_id, cluster_id, photo_id)"
                     " VALUES (?,?,?)", (pid, cid, pid))
    conn.commit()
    ev = by_kind(compute(app, user), "birthday")[0]
    assert ev["photos"] == 2 and p1 in ev["ids"]


def test_a_leap_day_birthday_does_not_crash(events):
    app, conn, user = events
    add_photo(conn, "a.jpg", ts(2024, 2, 29, 12), "2024/02")
    add_photo(conn, "b.jpg", ts(2024, 2, 29, 13), "2024/02")
    conn.execute("INSERT INTO face_cluster (name, birth, size, photo_id)"
                 " VALUES ('Лео', '02-29', 0, ?)",
                 (conn.execute("SELECT id FROM photos LIMIT 1").fetchone()[0],))
    conn.commit()
    evs = by_kind(compute(app, user), "birthday")
    assert titles(evs) == ["ДР: Лео · 29 февраля 2024"]


# ------------------------------------------------------------------ trips ---

def test_a_trip_needs_many_photos_away_from_home(events):
    app, conn, user = events
    # дома — большинство кадров: «скопление» в родном городе событием не считается
    base = ts(2024, 8, 10, 9)
    for j in range(6):
        add_photo(conn, "home%d.jpg" % j, base + j * 600, "2024/08",
                  place="Москва", lat=55.75, lon=37.61)
    for day in range(2):
        for j in range(3):
            add_photo(conn, "sea%d-%d.jpg" % (day, j),
                      ts(2024, 8, 20 + day, 10 + j), "2024/08",
                      place="Сочи", lat=43.58 + day * 0.01, lon=39.72)
    conn.commit()
    evs = by_kind(compute(app, user), "place")
    assert titles(evs) == ["Сочи, 20–21 августа 2024"]
    assert evs[0]["place"] == "Сочи"


def test_two_nearby_cities_become_one_trip(events):
    app, conn, user = events
    for j in range(4):
        add_photo(conn, "h%d.jpg" % j, ts(2024, 6, 1, 9 + j), "2024/06",
                  place="Москва", lat=55.75, lon=37.61)
    add_photo(conn, "spb1.jpg", ts(2024, 6, 10, 11), "2024/06",
              place="Санкт-Петербург", lat=59.94, lon=30.31)
    add_photo(conn, "spb2.jpg", ts(2024, 6, 10, 12), "2024/06",
              place="Санкт-Петербург", lat=59.94, lon=30.31)
    add_photo(conn, "pet1.jpg", ts(2024, 6, 11, 12), "2024/06",
              place="Петергоф", lat=59.88, lon=29.90)
    conn.commit()
    evs = by_kind(compute(app, user), "place")
    assert len(evs) == 1
    assert evs[0]["photos"] == 3
    assert evs[0]["title"].startswith("Санкт-Петербург")


def test_photos_without_a_place_are_not_a_trip(events):
    app, conn, user = events
    for j in range(5):
        add_photo(conn, "nogps%d.jpg" % j, ts(2024, 7, 1, 9 + j), "2024/07")
    conn.commit()
    assert by_kind(compute(app, user), "place") == []


# --------------------------------------------------------------- the shelf ---

def test_the_shelf_mixes_kinds_instead_of_sorting_by_size(events):
    app, conn, user = events
    for j in range(4):
        add_photo(conn, "n%d.jpg" % j, ts(2024, 1, 1, 10 + j), "2024/01")
    em = add_photo(conn, "big1.jpg", ts(2024, 5, 10, 12), "2024/05")
    add_photo(conn, "big2.jpg", ts(2024, 5, 10, 13), "2024/05")
    conn.execute("INSERT INTO face_cluster (name, birth, size, photo_id)"
                 " VALUES ('Мама', '05-10', 0, ?)", (em,))
    cid = conn.execute("SELECT id FROM face_cluster").fetchone()[0]
    conn.execute("INSERT INTO face_member (face_id, cluster_id, photo_id) VALUES (1,?,?)",
                 (cid, em))
    conn.commit()
    evs = compute(app, user)
    # Полка чередует виды, а не выкладывает пять праздников подряд: иначе
    # день рождения ниже пяти праздников человек просто не увидит.
    kinds = [e["kind"] for e in evs]
    assert kinds[0] == "holiday"          # крупное — первым
    assert kinds[1] == "birthday"         # но следующее событие — другого вида


def test_the_timezone_shifts_the_calendar_day(events):
    app, conn, user = events
    # 22:00 UTC 30 апреля — это уже 1 мая в Москве и ещё 30-е в Нью-Йорке
    for j in range(3):
        add_photo(conn, "a%d.jpg" % j, ts(2024, 4, 30, 22), "2024/04")
    conn.commit()
    assert titles(by_kind(compute(app, user, "'+3 hours'"), "holiday")) == [
        "1 мая 2024"]
    rt.EV_CACHE["stale"] = True
    assert by_kind(compute(app, user, "'-5 hours'"), "holiday") == []


def test_results_are_cached_per_user_and_zone(events):
    app, conn, user = events
    for j in range(3):
        add_photo(conn, "a%d.jpg" % j, ts(2024, 1, 1, 10 + j), "2024/01")
    conn.commit()
    first = compute(app, user)
    assert rt.EV_CACHE["data"] is not None
    # испорченное дерево не меняет ответ, пока кэш жив
    conn.execute("DELETE FROM photos")
    conn.commit()
    assert [e["key"] for e in compute(app, user)] == [e["key"] for e in first]


# ---------------------------------------------------------------- themes ---

class FakeSearch(BaseHTTPRequestHandler):
    """A stand-in for the SigLIP service: answers /search with fixed rows."""

    payload = {"results": [], "p99": 0.2}
    status = 200
    seen = []

    def do_POST(self):                                  # noqa: N802 (http.server)
        length = int(self.headers.get("Content-Length") or 0)
        FakeSearch.seen.append(json.loads(self.rfile.read(length) or b"{}"))
        body = json.dumps(FakeSearch.payload).encode()
        self.send_response(FakeSearch.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def fake_search():
    srv = HTTPServer(("127.0.0.1", 0), FakeSearch)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    FakeSearch.payload = {"results": [], "p99": 0.2}
    FakeSearch.status = 200
    FakeSearch.seen = []
    yield "http://127.0.0.1:%d" % srv.server_port
    srv.shutdown()
    srv.server_close()


def test_without_a_search_service_there_are_no_themes(events):
    app, conn, user = events
    rt.SEARCH_URL = ""
    assert handler(app)._theme_events(user, set()) == []


def test_a_confident_match_becomes_a_theme(events, fake_search):
    app, conn, user = events
    rt.SEARCH_URL = fake_search
    ids = []
    for day in range(3):
        for j in range(5):
            ids.append(add_photo(conn, "t%d-%d.jpg" % (day, j),
                                 ts(2024, 9, 10 + day, 10 + j), "2024/09"))
    conn.commit()
    FakeSearch.payload = {"p99": 0.2,
                          "results": [{"photo_id": i, "cos": 0.55} for i in ids]}
    got = handler(app)._theme_events(user, set())
    # служба отвечает одинаково на любую тему, поэтому подборок будет несколько
    ev = next(e for e in got if len(e["group"]) == len(ids))
    assert ev["kind"] == "theme" and ev["key"].startswith("th:")
    assert FakeSearch.seen and "q" in FakeSearch.seen[0]


def test_a_weak_match_is_not_a_theme(events, fake_search):
    app, conn, user = events
    rt.SEARCH_URL = fake_search
    ids = []
    for day in range(3):
        for j in range(5):
            ids.append(add_photo(conn, "w%d-%d.jpg" % (day, j),
                                 ts(2024, 9, 10 + day, 10 + j), "2024/09"))
    conn.commit()
    FakeSearch.payload = {"p99": 0.9,
                          "results": [{"photo_id": i, "cos": 0.3} for i in ids]}
    assert handler(app)._theme_events(user, set()) == []


def test_a_theme_needs_several_days(events, fake_search):
    app, conn, user = events
    rt.SEARCH_URL = fake_search
    ids = [add_photo(conn, "one%d.jpg" % j, ts(2024, 9, 10, 10, j), "2024/09")
           for j in range(15)]
    conn.commit()
    FakeSearch.payload = {"p99": 0.2,
                          "results": [{"photo_id": i, "cos": 0.9} for i in ids]}
    assert handler(app)._theme_events(user, set()) == []


def test_a_failing_search_service_is_not_an_error(events, fake_search):
    app, conn, user = events
    rt.SEARCH_URL = fake_search
    FakeSearch.status = 500
    FakeSearch.payload = {"error": "boom"}
    assert handler(app)._theme_events(user, set()) == []
