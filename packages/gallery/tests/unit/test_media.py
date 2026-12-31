"""Медиа-конвейер: обложки, прокси-копии, кадры для смыслового поиска.

На этой машине нет ни ffmpeg, ни ffprobe, и это нормально: тесты подменяют
запуск процесса и проверяют то, что действительно наше — кэш по ключу
путь+mtime+размер, порядок попыток, метки «снимать нечего», состояния
перекодировки и разбор ответа ffprobe.
"""
import io
import json
import os
import time

import pytest
from PIL import Image


@pytest.fixture
def cache(app, monkeypatch, tmp_path):
    """Свой кэш на каждый тест: иначе обложки переезжают между тестами."""
    root = tmp_path / "cache"
    monkeypatch.setattr(app, "CACHE_DIR", str(root))
    monkeypatch.setattr(app, "FRAME_DIR", str(root / "frames"))
    monkeypatch.setattr(app, "PROXY_DIR", str(root / "proxy"))
    monkeypatch.setattr(app, "POSTER_WARM", 0)
    for name in ("SCAN", "WARM", "PROXY", "FRAMES"):
        state = getattr(app, name, None)
        if isinstance(state, dict) and "running" in state:
            state["running"] = False
    app.FIX.clear()
    yield root


def jpeg(size=(40, 30), color=(120, 40, 200)):
    im = Image.new("RGB", size, color)
    buf = io.BytesIO()
    im.save(buf, "JPEG")
    return buf.getvalue()


def video_file(path, size=4096):
    with open(str(path), "wb") as fh:
        fh.write(b"\0" * size)
    return str(path)


# --------------------------------------------------------------- run_timeout ---
def test_run_timeout_returns_stdout(app):
    assert app.run_timeout(["echo", "привет"], 5).strip() == "привет".encode()


def test_run_timeout_missing_binary(app):
    assert app.run_timeout(["/nonexistent/ffmpeg"], 5) is None


def test_run_timeout_kills_hung_process(app):
    started = time.time()
    assert app.run_timeout(["sleep", "5"], 0.2) is None
    assert time.time() - started < 3


# ------------------------------------------------------------- ffprobe/probe ---
def test_ffprobe_json_reads_json(app, monkeypatch):
    monkeypatch.setattr(app, "run_timeout",
                        lambda cmd, t: json.dumps({"streams": [{"width": 1920}]}).encode())
    data = app.ffprobe_json("/x.mp4", ["-show_streams"])
    assert data["streams"][0]["width"] == 1920


def test_ffprobe_json_reports_timeout(app, monkeypatch):
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: None)
    data = app.ffprobe_json("/x.mp4", [])
    assert data["err"] == "ffprobe: таймаут" and data["w"] is None


def test_ffprobe_json_survives_garbage(app, monkeypatch):
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: b"not json at all")
    assert app.ffprobe_json("/x.mp4", []) is None
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: b"")
    assert app.ffprobe_json("/x.mp4", []) is None


def test_probe_video_reads_size_duration_and_date(app, monkeypatch):
    payload = {"streams": [{"width": 1280, "height": 720}],
               "format": {"duration": "12.5",
                          "tags": {"creation_time": "2020-04-15T18:02:11.000000Z"}}}
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: json.dumps(payload).encode())
    meta = app.probe_video("/x.mp4")
    assert (meta["w"], meta["h"], meta["dur"]) == (1280, 720, 12.5)
    assert meta["taken"] == 1586973731.0


def test_probe_video_ignores_dates_from_the_future(app, monkeypatch):
    """Битый creation_time у конвертеров уводил ролик в начало ленты навсегда."""
    payload = {"streams": [{"width": 640, "height": 480}],
               "format": {"duration": "3", "tags": {"creation_time": "2036-01-01T00:00:00Z"}}}
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: json.dumps(payload).encode())
    meta = app.probe_video("/x.mp4")
    assert meta["taken"] is None and meta["dur"] == 3.0


def test_probe_video_without_streams_or_duration(app, monkeypatch):
    payload = {"streams": [{"codec_name": "h264"}], "format": {"duration": "nope"}}
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: json.dumps(payload).encode())
    meta = app.probe_video("/x.mp4")
    assert meta["w"] is None and meta["dur"] is None and meta["err"] is None


def test_probe_video_passes_timeout_through(app, monkeypatch):
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: None)
    assert app.probe_video("/x.mp4")["err"] == "ffprobe: таймаут"


def test_probe_video_unreadable_file(app, monkeypatch):
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: b"{}")
    assert app.probe_video("/x.mp4")["err"] == "ffprobe: файл не читается"


# -------------------------------------------------------- место съёмки (GPS) ---
def test_cities_and_nearest_city(app, monkeypatch, tmp_path):
    path = tmp_path / "cities.tsv"
    path.write_text("Омск\t54.99\t73.37\tОмск\t1178391\n"
                    "Тара\t56.89\t74.37\tТара\t28000\n"
                    "битая строка\n"
                    "Кривые\tне\tчисла\tx\t0\n", encoding="utf-8")
    monkeypatch.setattr(app, "CITIES_FILE", str(path))
    monkeypatch.setattr(app, "_CITIES", None)
    monkeypatch.setattr(app, "_CITY_POP", None)

    assert app.nearest_city(54.9912, 73.3712) == "Омск"
    assert app.nearest_city(55.9, 39.0) == ""          # вокруг пусто
    assert app.nearest_city(None, None) == ""
    assert app.city_population("омск") == 1178391
    assert app.city_population("Адмиралтейский") == 0
    assert app.city_radius(1000000) == app.CITY_SPRAWL_KM
    assert app.city_radius(60000) == app.CITY_MID_KM
    assert app.city_radius(1000) == app.CITY_MAX_KM


def test_cities_without_dictionary(app, monkeypatch):
    monkeypatch.setattr(app, "CITIES_FILE", "/nonexistent/cities.tsv")
    monkeypatch.setattr(app, "_CITIES", None)
    assert app.cities() == ([], {})
    assert app.nearest_city(54.99, 73.37) == ""


class FakeExif:
    def __init__(self, gps):
        self._gps = gps
        self._ifd = {0x8825: gps}

    def get_ifd(self, tag):
        return self._ifd.get(tag) or {}


def test_exif_gps_reads_minutes_and_hemisphere(app):
    ex = FakeExif({1: "S", 2: (55.0, 30.0, 0.0), 3: "W", 4: (37.0, 15.0, 0.0)})
    lat, lon = app._exif_gps(ex)
    assert lat == -55.5 and lon == -37.25


def test_exif_gps_treats_zero_as_missing(app):
    """Телефон с включённой геометкой, но без спутников пишет 0,0."""
    assert app._exif_gps(FakeExif({1: "N", 2: (0.0, 0.0, 0.0),
                                  3: "E", 4: (0.0, 0.0, 0.0)})) == (None, None)


def test_exif_gps_without_block_or_numbers(app):
    assert app._exif_gps(FakeExif({})) == (None, None)
    assert app._exif_gps(FakeExif({2: "нет", 4: None})) == (None, None)
    assert app._exif_gps(object()) == (None, None)


# ----------------------------------------------------------------- read_meta ---
def test_read_meta_takes_datetime_original(app, tmp_path):
    path = tmp_path / "a.jpg"
    exif = Image.Exif()
    exif[36867] = "2020:05:01 10:00:00"
    Image.new("RGB", (30, 20), (5, 5, 5)).save(str(path), "JPEG", exif=exif)
    meta = app.read_meta(str(path))
    assert meta["w"] == 30 and meta["h"] == 20 and meta["err"] is None
    assert meta["taken"] == app.datetime(2020, 5, 1, 10, 0, 0).timestamp()


def test_read_meta_on_broken_photo(app, tmp_path):
    path = tmp_path / "broken.jpg"
    path.write_bytes("не jpeg".encode())
    meta = app.read_meta(str(path))
    assert meta["w"] is None and meta["err"]


def test_read_meta_routes_video_to_ffprobe(app, tmp_path, monkeypatch):
    path = video_file(tmp_path / "clip.mp4", 100)
    monkeypatch.setattr(app, "run_timeout",
                        lambda cmd, t: json.dumps({"streams": [], "format": {}}).encode())
    assert app.read_meta(path)["dur"] is None


# ------------------------------------------------------------------- обложки ---
def test_poster_cache_key_changes_with_file(app, cache, tmp_path):
    path = video_file(tmp_path / "v.mp4")
    first = app.poster_cache(path, 400)
    assert first and os.path.dirname(first).startswith(str(cache))
    os.utime(path, (1, 1))
    assert app.poster_cache(path, 400) != first
    assert app.poster_cache(str(tmp_path / "nope.mp4"), 400) is None


def test_render_poster_runs_ffmpeg_and_caches(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    payload = jpeg((400, 300))
    calls = []
    monkeypatch.setattr(app, "run_timeout",
                        lambda cmd, t: calls.append(cmd) or payload)
    assert app.render_poster(path, 400) == payload
    assert calls and "ffmpeg" in calls[0][0]
    # Второй раз — из кэша, без запуска процесса.
    calls.clear()
    assert app.render_poster(path, 400) == payload
    assert calls == []


def test_render_poster_tries_every_approach(app, cache, tmp_path, monkeypatch):
    """Точный seek не сработал — пробуем первую точку, потом обычный seek."""
    path = video_file(tmp_path / "v.mp4")
    calls = []

    def fake(cmd, t):
        calls.append(cmd)
        return b"tiny" if len(calls) < 4 else jpeg()

    monkeypatch.setattr(app, "run_timeout", fake)
    assert app.render_poster(path, 200)
    assert len(calls) == 4


def test_render_poster_gives_up_quietly(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: b"")
    assert app.render_poster(path, 400) is None
    assert app.render_poster(str(tmp_path / "gone.mp4"), 400) is None


def test_placeholder_is_jpeg_and_cached(app, monkeypatch):
    monkeypatch.setattr(app, "_PLACEHOLDER", [None])
    data = app.placeholder(64)
    assert data.startswith(b"\xff\xd8")
    assert app.placeholder(64) is data


# --------------------------------------------------------------- render/render ---
def test_render_photo_makes_thumb_and_reuses_cache(app, cache, tmp_path):
    path = tmp_path / "a.jpg"
    Image.new("RGB", (800, 600), (10, 200, 30)).save(str(path), "JPEG")
    data = app.render(str(path), 200)
    assert data.startswith(b"\xff\xd8")
    assert app.render(str(path), 200) == data
    assert app.render(str(tmp_path / "nope.jpg"), 200) is None


def test_render_video_goes_through_poster(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(app, "render_poster", lambda p, s, st=None: b"poster")
    assert app.render(path, 400) == b"poster"


def test_render_crop_cuts_face(app, cache, tmp_path):
    path = tmp_path / "a.jpg"
    Image.new("RGB", (400, 300), (200, 100, 50)).save(str(path), "JPEG")
    assert app.render_crop(str(path), (0.3, 0.3, 0.6, 0.6), 96).startswith(b"\xff\xd8")
    # Микроскопическая рамка — отдаём None, а не кашу из пикселей.
    assert app.render_crop(str(path), (0.500, 0.500, 0.501, 0.501), 96) is None
    assert app.render_crop(str(tmp_path / "nope.jpg"), (0.1, 0.1, 0.5, 0.5), 96) is None


# --------------------------------------------------------------------- прокси ---
def test_needs_proxy_by_codec_and_pixel_format(app):
    assert app.needs_proxy("mjpeg", "yuvj420p") is True
    assert app.needs_proxy("h264", "yuv420p") is False
    assert app.needs_proxy("h264", "yuv420p10le") is True
    assert app.needs_proxy("hevc", "yuv422p") is True
    assert app.needs_proxy(None, None) is False


def test_make_proxy_transcodes_and_keeps_atomically(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    dst = app.proxy_file(path)

    def fake(cmd, t):
        with open(cmd[-1], "wb") as fh:
            fh.write(b"x" * 2048)

    monkeypatch.setattr(app, "run_timeout", fake)
    assert app.make_proxy(path) is True
    assert os.path.isfile(dst) and app.proxy_ready(path) is True
    assert not os.path.exists(dst + ".part.mp4")


def test_make_proxy_rejects_empty_result(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    monkeypatch.setattr(app, "run_timeout",
                        lambda cmd, t: open(cmd[-1], "wb").close())
    assert app.make_proxy(path) is False
    assert not os.path.exists(app.proxy_file(path) + ".part.mp4")


def test_make_proxy_survives_garbage_command(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")

    def boom(cmd, t):
        raise OSError("ffmpeg сломался")

    monkeypatch.setattr(app, "run_timeout", boom)
    assert app.make_proxy(path) is False


def test_video_fix_start_and_state(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    monkeypatch.setattr(app, "make_proxy", lambda p: True)

    import threading as _t

    class Thread:
        def __init__(self, target=None, daemon=None, **kw):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr(_t, "Thread", Thread)
    assert app.video_fix_state(path) == "none"
    assert app.video_fix_start(path) == "running"
    assert app.video_fix_state(path) == "done"


def test_video_fix_remembers_failure_and_does_not_restart(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    monkeypatch.setattr(app, "make_proxy", lambda p: False)
    import threading as _t

    class Thread:
        def __init__(self, target=None, daemon=None, **kw):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr(_t, "Thread", Thread)
    app.video_fix_start(path)
    assert app.video_fix_state(path) == "fail"
    # Повторный запрос по уже обработанному файлу ничего не запускает заново.
    assert app.video_fix_start(path) == "running"


def test_video_fix_short_circuits_on_ready_proxy(app, cache, tmp_path):
    path = video_file(tmp_path / "v.avi")
    dst = app.proxy_file(path)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as fh:
        fh.write(b"x" * 10)
    assert app.video_fix_state(path) == "done"
    assert app.video_fix_start(path) == "done"


def test_warm_proxies_marks_every_state(app, cache, tmp_path, monkeypatch):
    """Три ролика: перекодировать, не требовать, потерян."""
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    old = video_file(tmp_path / "old.avi")
    fine = video_file(tmp_path / "fine.mp4")
    gone = str(tmp_path / "gone.avi")
    with app.db() as conn:
        conn.execute("DELETE FROM photos")
        for p, name in ((old, "old.avi"), (fine, "fine.mp4"), (gone, "gone.avi")):
            conn.execute("INSERT INTO photos(path, root, rel, name, ext, size,"
                         " mtime, kind) VALUES (?,?,?,?,?,1,1,'video')",
                         (p, str(tmp_path), "", name, os.path.splitext(name)[1]))
        conn.commit()

    def probe(path, args):
        if path == old:
            return {"streams": [{"codec_name": "mjpeg", "pix_fmt": "yuvj420p"}]}
        return {"streams": [{"codec_name": "h264", "pix_fmt": "yuv420p"}]}

    monkeypatch.setattr(app, "ffprobe_json", probe)
    monkeypatch.setattr(app, "make_proxy", lambda p: True)
    app.PROXY.update(done=0, fail=0, skip=0, total=0)
    app.warm_proxies()
    assert app.PROXY["done"] == 1 and app.PROXY["skip"] == 2
    with app.db() as conn:
        states = {r["path"]: r["state"] for r in conn.execute(
            "SELECT path, state FROM proxy")}
    assert states[old] == "done" and states[fine] == "skip" and states[gone] == "gone"


def test_warm_proxies_skips_already_checked(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    path = video_file(tmp_path / "v.mp4")
    with app.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute("DELETE FROM proxy")
        conn.execute("INSERT INTO photos(path, root, rel, name, ext, size, mtime,"
                     " kind) VALUES (?,?,'','v.mp4','.mp4',1,1,'video')",
                     (path, str(tmp_path)))
        conn.execute("INSERT INTO proxy(path, state, ts) VALUES (?, 'skip', 1)", (path,))
        conn.commit()
    called = []
    monkeypatch.setattr(app, "ffprobe_json", lambda p, a: called.append(p))
    app.warm_proxies()
    assert called == []


def test_warm_posters_prepares_missing_sizes(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    path = video_file(tmp_path / "v.mp4")
    with app.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute("INSERT INTO photos(path, root, rel, name, ext, size, mtime,"
                     " kind) VALUES (?,?,'','v.mp4','.mp4',1,1,'video')",
                     (path, str(tmp_path)))
        conn.commit()
    made = []
    monkeypatch.setattr(app, "render_poster",
                        lambda p, s, st=None: made.append(s) or b"img")
    app.WARM.update(total=0, done=0)
    app.warm_posters()
    assert sorted(made) == sorted([app.THUMB_SIZE, app.TV_THUMB_SIZE])
    assert app.WARM["total"] == 1 and app.WARM["done"] == 1


def test_warm_posters_waits_for_scan(app, cache, tmp_path, monkeypatch):
    """Грелка не начинает работу, пока идёт скан: один ffmpeg на машину."""
    ticks = []

    def fake_sleep(s):
        ticks.append(s)
        if len(ticks) > 3:
            app.SCAN["running"] = False

    app.SCAN["running"] = True
    monkeypatch.setattr(app.time, "sleep", fake_sleep)
    app.warm_posters()
    assert ticks[:2] == [5, 5]


# ---------------------------------------------------------------------- кадры ---
def test_frame_times_edges(app, monkeypatch):
    monkeypatch.setattr(app, "FRAME_N", 3)
    assert app.frame_times(0) == [2.0]
    assert app.frame_times(None) == [2.0]
    assert app.frame_times(3) == [1.5]           # короткий ролик — середина
    mid = app.frame_times(100)
    assert len(mid) == 3 and mid[0] == 15.0 and mid[1] == 50.0 and mid[2] == 85.0
    monkeypatch.setattr(app, "FRAME_N", 1)
    assert app.frame_times(100) == [50.0]


def test_grab_frame_uses_first_working_attempt(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    calls = []

    def fake(cmd, t):
        calls.append(cmd)
        return b"tiny" if len(calls) == 1 else jpeg()

    monkeypatch.setattr(app, "run_timeout", fake)
    assert app.grab_frame(path, 5).startswith(b"\xff\xd8")
    assert len(calls) == 2
    monkeypatch.setattr(app, "run_timeout", lambda cmd, t: None)
    assert app.grab_frame(path, 5) is None


def test_make_frames_writes_and_skips_existing(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(app, "FRAME_N", 3)
    monkeypatch.setattr(app, "grab_frame", lambda p, t: jpeg())
    assert app.make_frames(7, path, 100) == 3
    for idx in range(3):
        assert os.path.isfile(app.frame_file(7, idx))
    # Второй проход не переснимает готовое.
    calls = []
    monkeypatch.setattr(app, "grab_frame", lambda p, t: calls.append(t) or jpeg())
    assert app.make_frames(7, path, 100) == 3
    assert calls == []


def test_make_frames_marks_broken_video(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "bad.mp4")
    monkeypatch.setattr(app, "grab_frame", lambda p, t: None)
    assert app.make_frames(9, path, 30) == 0
    assert os.path.isfile(app.frame_marker(9))


def test_warm_frames_takes_frames_for_videos(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    good = video_file(tmp_path / "good.mp4")
    bad = video_file(tmp_path / "bad.mp4")
    with app.db() as conn:
        conn.execute("DELETE FROM photos")
        for pid, p, name, dur in ((101, good, "good.mp4", 20.0),
                                  (102, bad, "bad.mp4", 20.0)):
            conn.execute("INSERT INTO photos(id, path, root, rel, name, ext, size,"
                         " mtime, kind, dur) VALUES (?,?,?,'',?,'.mp4',1,1,"
                         "'video',?)", (pid, p, str(tmp_path), name, dur))
        conn.commit()
    monkeypatch.setattr(app, "grab_frame",
                        lambda p, t: jpeg() if p == good else None)
    app.FRAMES.update(done=0, total=0, failed=0)
    app.warm_frames()
    assert app.FRAMES["total"] == 2 and app.FRAMES["done"] == 2
    assert app.FRAMES["failed"] == 1
    assert os.path.isfile(app.frame_file(101, 0))
    assert os.path.isfile(app.frame_marker(102))


def test_warm_frames_skips_already_done(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(app.time, "sleep", lambda s: None)
    good = video_file(tmp_path / "good.mp4")
    with app.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute("INSERT INTO photos(id, path, root, rel, name, ext, size,"
                     " mtime, kind, dur) VALUES (201,?,?,'','x.mp4','.mp4',1,1,"
                     "'video',10)", (good, str(tmp_path)))
        conn.commit()
    os.makedirs(os.path.dirname(app.frame_file(201, 0)), exist_ok=True)
    with open(app.frame_file(201, 0), "wb") as fh:
        fh.write(b"ready")
    calls = []
    monkeypatch.setattr(app, "make_frames", lambda *a: calls.append(a) or 1)
    app.warm_frames()
    assert calls == [] and app.FRAMES["total"] == 0


# --------------------------------------------------------------- загрузка фото ---
def test_upsert_photo_inserts_then_updates(app, cache, tmp_path):
    root = tmp_path / "vova"
    root.mkdir()
    app.ROOTS_ORIG = app.ROOTS
    old = app.ROOTS
    app.ROOTS = [str(root)]
    try:
        path = root / "a.jpg"
        Image.new("RGB", (50, 40), (1, 2, 3)).save(str(path), "JPEG")
        with app.db() as conn:
            conn.execute("DELETE FROM photos")
            pid = app.upsert_photo(conn, str(path))
            assert pid
            row = conn.execute("SELECT * FROM photos WHERE id = ?", (pid,)).fetchone()
            assert row["root"] == str(root) and row["w"] == 50 and row["geo_tried"] == 1
            # Второй раз — та же строка, а не дубль.
            time.sleep(0.01)
            Image.new("RGB", (60, 50), (1, 2, 3)).save(str(path), "JPEG")
            assert app.upsert_photo(conn, str(path)) == pid
            assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
            assert conn.execute("SELECT w FROM photos").fetchone()["w"] == 60
    finally:
        app.ROOTS = old


def test_upsert_photo_keeps_hand_set_date(app, cache, tmp_path):
    root = tmp_path / "vova"
    root.mkdir()
    old = app.ROOTS
    app.ROOTS = [str(root)]
    try:
        path = root / "a.jpg"
        Image.new("RGB", (10, 10)).save(str(path), "JPEG")
        with app.db() as conn:
            conn.execute("DELETE FROM photos")
            pid = app.upsert_photo(conn, str(path))
            conn.execute("UPDATE photos SET taken = 555, taken_fixed = 1 WHERE id = ?",
                         (pid,))
            conn.commit()
            time.sleep(0.01)
            Image.new("RGB", (11, 11)).save(str(path), "JPEG")
            app.upsert_photo(conn, str(path))
            assert conn.execute("SELECT taken FROM photos WHERE id = ?",
                                (pid,)).fetchone()["taken"] == 555
    finally:
        app.ROOTS = old


def test_read_meta_gps_goes_into_upsert(app, cache, tmp_path, monkeypatch):
    """Координаты из EXIF сразу превращаются в город при заведении строки."""
    root = tmp_path / "vova"
    root.mkdir()
    cities = tmp_path / "cities.tsv"
    cities.write_text("Омск\t54.99\t73.37\tОмск\t1178391\n", encoding="utf-8")
    monkeypatch.setattr(app, "CITIES_FILE", str(cities))
    monkeypatch.setattr(app, "_CITIES", None)
    monkeypatch.setattr(app, "_CITY_POP", None)
    old = app.ROOTS
    app.ROOTS = [str(root)]
    try:
        path = root / "a.jpg"
        Image.new("RGB", (10, 10)).save(str(path), "JPEG")
        monkeypatch.setattr(app, "read_meta",
                            lambda p: {"w": 10, "h": 10, "taken": None, "dur": None,
                                       "err": None, "lat": 54.9912, "lon": 73.3712})
        with app.db() as conn:
            conn.execute("DELETE FROM photos")
            pid = app.upsert_photo(conn, str(path))
            row = conn.execute("SELECT place, place_fold FROM photos WHERE id = ?",
                               (pid,)).fetchone()
        assert row["place"] == "Омск" and row["place_fold"]
    finally:
        app.ROOTS = old
