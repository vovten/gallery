"""Медиа-конвейер: обложки, прокси-копии, кадры для смыслового поиска.

На этой машине нет ни ffmpeg, ни ffprobe, и это нормально: тесты подменяют
запуск процесса и проверяют то, что действительно наше — кэш по ключу
путь+mtime+размер, порядок попыток, метки «снимать нечего», состояния
перекодировки и разбор ответа ffprobe.
"""
import io
import json
import os
import struct
import time

from gallery import runtime as rt
from gallery import db as db
from gallery import geo as geo
from gallery import scanner as sc
from gallery import media as md

from datetime import datetime as dt

import pytest
from PIL import Image


@pytest.fixture
def cache(app, monkeypatch, tmp_path):
    """Свой кэш на каждый тест: иначе обложки переезжают между тестами."""
    root = tmp_path / "cache"
    monkeypatch.setattr(rt, "CACHE_DIR", str(root))
    monkeypatch.setattr(md, "FRAME_DIR", str(root / "frames"))
    monkeypatch.setattr(md, "PROXY_DIR", str(root / "proxy"))
    monkeypatch.setattr(md, "FAST_DIR", str(root / "faststart"))
    monkeypatch.setattr(md, "POSTER_WARM", 0)
    for name in ("SCAN", "WARM", "PROXY", "FRAMES"):
        state = getattr(app, name, None)
        if isinstance(state, dict) and "running" in state:
            state["running"] = False
    md.FIX.clear()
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
    assert sc.run_timeout(["echo", "привет"], 5).strip() == "привет".encode()


def test_run_timeout_missing_binary(app):
    assert sc.run_timeout(["/nonexistent/ffmpeg"], 5) is None


def test_run_timeout_kills_hung_process(app):
    started = time.time()
    assert sc.run_timeout(["sleep", "5"], 0.2) is None
    assert time.time() - started < 3


# ------------------------------------------------------------- ffprobe/probe ---
def test_ffprobe_json_reads_json(app, monkeypatch):
    monkeypatch.setattr(sc, "run_timeout",
                        lambda cmd, t: json.dumps({"streams": [{"width": 1920}]}).encode())
    data = sc.ffprobe_json("/x.mp4", ["-show_streams"])
    assert data["streams"][0]["width"] == 1920


def test_ffprobe_json_reports_timeout(app, monkeypatch):
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: None)
    data = sc.ffprobe_json("/x.mp4", [])
    assert data["err"] == "ffprobe: таймаут" and data["w"] is None


def test_ffprobe_json_survives_garbage(app, monkeypatch):
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: b"not json at all")
    assert sc.ffprobe_json("/x.mp4", []) is None
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: b"")
    assert sc.ffprobe_json("/x.mp4", []) is None


def test_probe_video_reads_size_duration_and_date(app, monkeypatch):
    payload = {"streams": [{"width": 1280, "height": 720}],
               "format": {"duration": "12.5",
                          "tags": {"creation_time": "2020-04-15T18:02:11.000000Z"}}}
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: json.dumps(payload).encode())
    meta = sc.probe_video("/x.mp4")
    assert (meta["w"], meta["h"], meta["dur"]) == (1280, 720, 12.5)
    assert meta["taken"] == 1586973731.0


def test_probe_video_ignores_dates_from_the_future(app, monkeypatch):
    """Битый creation_time у конвертеров уводил ролик в начало ленты навсегда."""
    payload = {"streams": [{"width": 640, "height": 480}],
               "format": {"duration": "3", "tags": {"creation_time": "2036-01-01T00:00:00Z"}}}
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: json.dumps(payload).encode())
    meta = sc.probe_video("/x.mp4")
    assert meta["taken"] is None and meta["dur"] == 3.0


def test_probe_video_without_streams_or_duration(app, monkeypatch):
    payload = {"streams": [{"codec_name": "h264"}], "format": {"duration": "nope"}}
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: json.dumps(payload).encode())
    meta = sc.probe_video("/x.mp4")
    assert meta["w"] is None and meta["dur"] is None and meta["err"] is None


def test_probe_video_passes_timeout_through(app, monkeypatch):
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: None)
    assert sc.probe_video("/x.mp4")["err"] == "ffprobe: таймаут"


def test_probe_video_unreadable_file(app, monkeypatch):
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: b"{}")
    assert sc.probe_video("/x.mp4")["err"] == "ffprobe: файл не читается"


# -------------------------------------------------------- место съёмки (GPS) ---
def test_cities_and_nearest_city(app, monkeypatch, tmp_path):
    path = tmp_path / "cities.tsv"
    path.write_text("Омск\t54.99\t73.37\tОмск\t1178391\n"
                    "Тара\t56.89\t74.37\tТара\t28000\n"
                    "битая строка\n"
                    "Кривые\tне\tчисла\tx\t0\n", encoding="utf-8")
    monkeypatch.setattr(geo, "CITIES_FILE", str(path))
    monkeypatch.setattr(geo, "_CITIES", None)
    monkeypatch.setattr(geo, "_CITY_POP", None)

    assert geo.nearest_city(54.9912, 73.3712) == "Омск"
    assert geo.nearest_city(55.9, 39.0) == ""          # вокруг пусто
    assert geo.nearest_city(None, None) == ""
    assert geo.city_population("омск") == 1178391
    assert geo.city_population("Адмиралтейский") == 0
    assert geo.city_radius(1000000) == geo.CITY_SPRAWL_KM
    assert geo.city_radius(60000) == geo.CITY_MID_KM
    assert geo.city_radius(1000) == geo.CITY_MAX_KM


def test_cities_without_dictionary(app, monkeypatch):
    monkeypatch.setattr(geo, "CITIES_FILE", "/nonexistent/cities.tsv")
    monkeypatch.setattr(geo, "_CITIES", None)
    assert geo.cities() == ([], {})
    assert geo.nearest_city(54.99, 73.37) == ""


class FakeExif:
    def __init__(self, gps):
        self._gps = gps
        self._ifd = {0x8825: gps}

    def get_ifd(self, tag):
        return self._ifd.get(tag) or {}


def test_exif_gps_reads_minutes_and_hemisphere(app):
    ex = FakeExif({1: "S", 2: (55.0, 30.0, 0.0), 3: "W", 4: (37.0, 15.0, 0.0)})
    lat, lon = geo._exif_gps(ex)
    assert lat == -55.5 and lon == -37.25


def test_exif_gps_treats_zero_as_missing(app):
    """Телефон с включённой геометкой, но без спутников пишет 0,0."""
    assert geo._exif_gps(FakeExif({1: "N", 2: (0.0, 0.0, 0.0),
                                  3: "E", 4: (0.0, 0.0, 0.0)})) == (None, None)


def test_exif_gps_without_block_or_numbers(app):
    assert geo._exif_gps(FakeExif({})) == (None, None)
    assert geo._exif_gps(FakeExif({2: "нет", 4: None})) == (None, None)
    assert geo._exif_gps(object()) == (None, None)


# ----------------------------------------------------------------- read_meta ---
def test_read_meta_takes_datetime_original(app, tmp_path):
    path = tmp_path / "a.jpg"
    exif = Image.Exif()
    exif[36867] = "2020:05:01 10:00:00"
    Image.new("RGB", (30, 20), (5, 5, 5)).save(str(path), "JPEG", exif=exif)
    meta = sc.read_meta(str(path))
    assert meta["w"] == 30 and meta["h"] == 20 and meta["err"] is None
    assert meta["taken"] == dt(2020, 5, 1, 10, 0, 0).timestamp()


def test_read_meta_on_broken_photo(app, tmp_path):
    path = tmp_path / "broken.jpg"
    path.write_bytes("не jpeg".encode())
    meta = sc.read_meta(str(path))
    assert meta["w"] is None and meta["err"]


def test_read_meta_routes_video_to_ffprobe(app, tmp_path, monkeypatch):
    path = video_file(tmp_path / "clip.mp4", 100)
    monkeypatch.setattr(sc, "run_timeout",
                        lambda cmd, t: json.dumps({"streams": [], "format": {}}).encode())
    assert sc.read_meta(path)["dur"] is None


# ------------------------------------------------------------------- обложки ---
def test_poster_cache_key_changes_with_file(app, cache, tmp_path):
    path = video_file(tmp_path / "v.mp4")
    first = md.poster_cache(path, 400)
    assert first and os.path.dirname(first).startswith(str(cache))
    os.utime(path, (1, 1))
    assert md.poster_cache(path, 400) != first
    assert md.poster_cache(str(tmp_path / "nope.mp4"), 400) is None


def test_render_poster_runs_ffmpeg_and_caches(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    payload = jpeg((400, 300))
    calls = []
    monkeypatch.setattr(sc, "run_timeout",
                        lambda cmd, t: calls.append(cmd) or payload)
    assert md.render_poster(path, 400) == payload
    assert calls and "ffmpeg" in calls[0][0]
    # Второй раз — из кэша, без запуска процесса.
    calls.clear()
    assert md.render_poster(path, 400) == payload
    assert calls == []


def test_render_poster_tries_every_approach(app, cache, tmp_path, monkeypatch):
    """Точный seek не сработал — пробуем первую точку, потом обычный seek."""
    path = video_file(tmp_path / "v.mp4")
    calls = []

    def fake(cmd, t):
        calls.append(cmd)
        return b"tiny" if len(calls) < 4 else jpeg()

    monkeypatch.setattr(sc, "run_timeout", fake)
    assert md.render_poster(path, 200)
    assert len(calls) == 4


def test_render_poster_gives_up_quietly(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: b"")
    assert md.render_poster(path, 400) is None
    assert md.render_poster(str(tmp_path / "gone.mp4"), 400) is None


def test_placeholder_is_jpeg_and_cached(app, monkeypatch):
    monkeypatch.setattr(md, "_PLACEHOLDER", [None])
    data = md.placeholder(64)
    assert data.startswith(b"\xff\xd8")
    assert md.placeholder(64) is data


# --------------------------------------------------------------- render/render ---
def test_render_photo_makes_thumb_and_reuses_cache(app, cache, tmp_path):
    path = tmp_path / "a.jpg"
    Image.new("RGB", (800, 600), (10, 200, 30)).save(str(path), "JPEG")
    data = md.render(str(path), 200)
    assert data.startswith(b"\xff\xd8")
    assert md.render(str(path), 200) == data
    assert md.render(str(tmp_path / "nope.jpg"), 200) is None


def test_render_video_goes_through_poster(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(md, "render_poster", lambda p, s, st=None: b"poster")
    assert md.render(path, 400) == b"poster"


def test_render_crop_cuts_face(app, cache, tmp_path):
    path = tmp_path / "a.jpg"
    Image.new("RGB", (400, 300), (200, 100, 50)).save(str(path), "JPEG")
    assert md.render_crop(str(path), (0.3, 0.3, 0.6, 0.6), 96).startswith(b"\xff\xd8")
    # Микроскопическая рамка — отдаём None, а не кашу из пикселей.
    assert md.render_crop(str(path), (0.500, 0.500, 0.501, 0.501), 96) is None
    assert md.render_crop(str(tmp_path / "nope.jpg"), (0.1, 0.1, 0.5, 0.5), 96) is None


# --------------------------------------------------------------------- прокси ---
def test_needs_proxy_by_codec_and_pixel_format(app):
    assert md.needs_proxy("mjpeg", "yuvj420p") is True
    assert md.needs_proxy("h264", "yuv420p") is False
    assert md.needs_proxy("h264", "yuv420p10le") is True
    assert md.needs_proxy("hevc", "yuv422p") is True
    assert md.needs_proxy(None, None) is False


def test_make_proxy_transcodes_and_keeps_atomically(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    dst = md.proxy_file(path)

    def fake(cmd, t):
        with open(cmd[-1], "wb") as fh:
            fh.write(b"x" * 2048)

    monkeypatch.setattr(sc, "run_timeout", fake)
    assert md.make_proxy(path) is True
    assert os.path.isfile(dst) and md.proxy_ready(path) is True
    assert not os.path.exists(dst + ".part.mp4")


def test_make_proxy_rejects_empty_result(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    monkeypatch.setattr(sc, "run_timeout",
                        lambda cmd, t: open(cmd[-1], "wb").close())
    assert md.make_proxy(path) is False
    assert not os.path.exists(md.proxy_file(path) + ".part.mp4")


def test_make_proxy_survives_garbage_command(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")

    def boom(cmd, t):
        raise OSError("ffmpeg сломался")

    monkeypatch.setattr(sc, "run_timeout", boom)
    assert md.make_proxy(path) is False


def test_video_fix_start_and_state(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    monkeypatch.setattr(md, "make_proxy", lambda p: True)

    import threading as _t

    class Thread:
        def __init__(self, target=None, daemon=None, **kw):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr(_t, "Thread", Thread)
    assert md.video_fix_state(path) == "none"
    assert md.video_fix_start(path) == "running"
    assert md.video_fix_state(path) == "done"


def test_video_fix_remembers_failure_and_does_not_restart(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.avi")
    monkeypatch.setattr(md, "make_proxy", lambda p: False)
    import threading as _t

    class Thread:
        def __init__(self, target=None, daemon=None, **kw):
            self._target = target

        def start(self):
            self._target()

    monkeypatch.setattr(_t, "Thread", Thread)
    md.video_fix_start(path)
    assert md.video_fix_state(path) == "fail"
    # Повторный запрос по уже обработанному файлу ничего не запускает заново.
    assert md.video_fix_start(path) == "running"


def test_video_fix_short_circuits_on_ready_proxy(app, cache, tmp_path):
    path = video_file(tmp_path / "v.avi")
    dst = md.proxy_file(path)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(dst, "wb") as fh:
        fh.write(b"x" * 10)
    assert md.video_fix_state(path) == "done"
    assert md.video_fix_start(path) == "done"


def test_warm_proxies_marks_every_state(app, cache, tmp_path, monkeypatch):
    """Три ролика: перекодировать, не требовать, потерян."""
    monkeypatch.setattr(time, "sleep", lambda s: None)
    old = video_file(tmp_path / "old.avi")
    fine = video_file(tmp_path / "fine.mp4")
    gone = str(tmp_path / "gone.avi")
    with db.db() as conn:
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

    monkeypatch.setattr(sc, "ffprobe_json", probe)
    monkeypatch.setattr(md, "make_proxy", lambda p: True)
    md.PROXY.update(done=0, fail=0, skip=0, total=0)
    md.warm_proxies()
    assert md.PROXY["done"] == 1 and md.PROXY["skip"] == 2
    with db.db() as conn:
        states = {r["path"]: r["state"] for r in conn.execute(
            "SELECT path, state FROM proxy")}
    assert states[old] == "done" and states[fine] == "skip" and states[gone] == "gone"


def test_warm_proxies_skips_already_checked(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    path = video_file(tmp_path / "v.mp4")
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute("DELETE FROM proxy")
        conn.execute("INSERT INTO photos(path, root, rel, name, ext, size, mtime,"
                     " kind) VALUES (?,?,'','v.mp4','.mp4',1,1,'video')",
                     (path, str(tmp_path)))
        conn.execute("INSERT INTO proxy(path, state, ts) VALUES (?, 'skip', 1)", (path,))
        conn.commit()
    called = []
    monkeypatch.setattr(sc, "ffprobe_json", lambda p, a: called.append(p))
    md.warm_proxies()
    assert called == []


def test_warm_posters_prepares_missing_sizes(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    path = video_file(tmp_path / "v.mp4")
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute("INSERT INTO photos(path, root, rel, name, ext, size, mtime,"
                     " kind) VALUES (?,?,'','v.mp4','.mp4',1,1,'video')",
                     (path, str(tmp_path)))
        conn.commit()
    made = []
    monkeypatch.setattr(md, "render_poster",
                        lambda p, s, st=None: made.append(s) or b"img")
    md.WARM.update(total=0, done=0)
    md.warm_posters()
    assert sorted(made) == sorted([rt.THUMB_SIZE, rt.TV_THUMB_SIZE])
    assert md.WARM["total"] == 1 and md.WARM["done"] == 1


def test_warm_posters_waits_for_scan(app, cache, tmp_path, monkeypatch):
    """Грелка не начинает работу, пока идёт скан: один ffmpeg на машину."""
    ticks = []

    def fake_sleep(s):
        ticks.append(s)
        if len(ticks) > 3:
            rt.SCAN["running"] = False

    rt.SCAN["running"] = True
    monkeypatch.setattr(time, "sleep", fake_sleep)
    md.warm_posters()
    assert ticks[:2] == [5, 5]


# ------------------------------------------------------------ быстрый старт ---
def atom(kind, payload=b""):
    """Один атом MP4: размер, тип, содержимое."""
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def test_moov_first_reads_atom_order(app, tmp_path):
    fast = tmp_path / "fast.mp4"
    fast.write_bytes(atom(b"ftyp", b"isom") + atom(b"moov", b"\0" * 32)
                     + atom(b"mdat", b"\0" * 64))
    assert md.moov_first(str(fast)) is True

    late = tmp_path / "late.mp4"
    late.write_bytes(atom(b"ftyp", b"isom") + atom(b"mdat", b"\0" * 64)
                     + atom(b"moov", b"\0" * 32))
    assert md.moov_first(str(late)) is False


def test_moov_first_handles_sixty_four_bit_size(app, tmp_path):
    # 64-битный размер: «1» в поле и настоящая длина в следующих 8 байтах
    mdat = struct.pack(">I", 1) + b"mdat" + struct.pack(">Q", 1 + 8 + 8 + 64) + b"\0" * 64
    path = tmp_path / "big.mp4"
    path.write_bytes(atom(b"ftyp", b"isom") + mdat + atom(b"moov", b"\0" * 32))
    assert md.moov_first(str(path)) is False


def test_moov_first_true_for_truncated_and_missing(app, tmp_path):
    assert md.moov_first(str(tmp_path / "nope.mp4")) is True
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\0\1")
    assert md.moov_first(str(broken)) is True


def test_needs_fast_only_for_mp4_family_with_late_moov(app, tmp_path, monkeypatch):
    monkeypatch.setattr(md, "FAST_MAX", 10 * 1024 * 1024)
    late = tmp_path / "late.mp4"
    late.write_bytes(atom(b"ftyp", b"isom") + atom(b"mdat", b"\0" * 64)
                     + atom(b"moov", b"\0" * 32))
    assert md.needs_fast(str(late)) is True

    # не mp4 — копия не нужна
    avi = tmp_path / "v.avi"
    avi.write_bytes(late.read_bytes())
    assert md.needs_fast(str(avi)) is False

    # уже с moov в начале
    fast = tmp_path / "fast.mp4"
    fast.write_bytes(atom(b"ftyp", b"isom") + atom(b"moov", b"\0" * 32)
                     + atom(b"mdat", b"\0" * 64))
    assert md.needs_fast(str(fast)) is False

    # больше потолка — копию не делаем, диск не резиновый
    monkeypatch.setattr(md, "FAST_MAX", 8)
    assert md.needs_fast(str(late)) is False


def test_make_fast_copies_atomically(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(md, "FAST_DIR", str(cache / "faststart"))
    path = video_file(tmp_path / "v.mp4")
    dst = md.fast_file(path)

    def fake(cmd, t):
        assert "+faststart" in cmd
        assert cmd[cmd.index("-c") + 1] == "copy"
        with open(cmd[-1], "wb") as fh:
            fh.write(b"x" * 2048)

    monkeypatch.setattr(sc, "run_timeout", fake)
    assert md.make_fast(path) is True
    assert os.path.isfile(dst)
    assert not os.path.exists(dst + ".part.mp4")


def test_make_fast_rejects_empty_and_survives_errors(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(md, "FAST_DIR", str(cache / "faststart"))
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(sc, "run_timeout",
                        lambda cmd, t: open(cmd[-1], "wb").close())
    assert md.make_fast(path) is False

    def boom(cmd, t):
        raise OSError("ffmpeg сломался")

    monkeypatch.setattr(sc, "run_timeout", boom)
    assert md.make_fast(path) is False


def test_fast_copy_builds_once_and_reuses(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(md, "FAST_DIR", str(cache / "faststart"))
    monkeypatch.setattr(md, "FAST_MAX", 10 * 1024 * 1024)
    late = tmp_path / "late.mp4"
    late.write_bytes(atom(b"ftyp", b"isom") + atom(b"mdat", b"\0" * 64)
                     + atom(b"moov", b"\0" * 32))
    calls = []

    def fake(cmd, t):
        calls.append(cmd)
        with open(cmd[-1], "wb") as fh:
            fh.write(b"x" * 2048)

    monkeypatch.setattr(sc, "run_timeout", fake)
    first = md.fast_copy(str(late))
    assert first == md.fast_file(str(late)) and os.path.isfile(first)
    assert md.fast_copy(str(late)) == first
    assert len(calls) == 1


def test_fast_copy_none_when_not_needed_or_failed(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(md, "FAST_DIR", str(cache / "faststart"))
    fast = tmp_path / "fast.mp4"
    fast.write_bytes(atom(b"ftyp", b"isom") + atom(b"moov", b"\0" * 32)
                     + atom(b"mdat", b"\0" * 64))
    assert md.fast_copy(str(fast)) is None

    monkeypatch.setattr(md, "needs_fast", lambda p: True)
    monkeypatch.setattr(md, "make_fast", lambda p: False)
    assert md.fast_copy(str(fast)) is None


# ---------------------------------------------------------------------- кадры ---
def test_frame_times_edges(app, monkeypatch):
    monkeypatch.setattr(md, "FRAME_N", 3)
    assert md.frame_times(0) == [2.0]
    assert md.frame_times(None) == [2.0]
    assert md.frame_times(3) == [1.5]           # короткий ролик — середина
    mid = md.frame_times(100)
    assert len(mid) == 3 and mid[0] == 15.0 and mid[1] == 50.0 and mid[2] == 85.0
    monkeypatch.setattr(md, "FRAME_N", 1)
    assert md.frame_times(100) == [50.0]


def test_grab_frame_uses_first_working_attempt(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    calls = []

    def fake(cmd, t):
        calls.append(cmd)
        return b"tiny" if len(calls) == 1 else jpeg()

    monkeypatch.setattr(sc, "run_timeout", fake)
    assert md.grab_frame(path, 5).startswith(b"\xff\xd8")
    assert len(calls) == 2
    monkeypatch.setattr(sc, "run_timeout", lambda cmd, t: None)
    assert md.grab_frame(path, 5) is None


def test_make_frames_writes_and_skips_existing(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "v.mp4")
    monkeypatch.setattr(md, "FRAME_N", 3)
    monkeypatch.setattr(md, "grab_frame", lambda p, t: jpeg())
    assert md.make_frames(7, path, 100) == 3
    for idx in range(3):
        assert os.path.isfile(md.frame_file(7, idx))
    # Второй проход не переснимает готовое.
    calls = []
    monkeypatch.setattr(md, "grab_frame", lambda p, t: calls.append(t) or jpeg())
    assert md.make_frames(7, path, 100) == 3
    assert calls == []


def test_make_frames_marks_broken_video(app, cache, tmp_path, monkeypatch):
    path = video_file(tmp_path / "bad.mp4")
    monkeypatch.setattr(md, "grab_frame", lambda p, t: None)
    assert md.make_frames(9, path, 30) == 0
    assert os.path.isfile(md.frame_marker(9))


def test_warm_frames_takes_frames_for_videos(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    good = video_file(tmp_path / "good.mp4")
    bad = video_file(tmp_path / "bad.mp4")
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        for pid, p, name, dur in ((101, good, "good.mp4", 20.0),
                                  (102, bad, "bad.mp4", 20.0)):
            conn.execute("INSERT INTO photos(id, path, root, rel, name, ext, size,"
                         " mtime, kind, dur) VALUES (?,?,?,'',?,'.mp4',1,1,"
                         "'video',?)", (pid, p, str(tmp_path), name, dur))
        conn.commit()
    monkeypatch.setattr(md, "grab_frame",
                        lambda p, t: jpeg() if p == good else None)
    md.FRAMES.update(done=0, total=0, failed=0)
    md.warm_frames()
    assert md.FRAMES["total"] == 2 and md.FRAMES["done"] == 2
    assert md.FRAMES["failed"] == 1
    assert os.path.isfile(md.frame_file(101, 0))
    assert os.path.isfile(md.frame_marker(102))


def test_warm_frames_skips_already_done(app, cache, tmp_path, monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    good = video_file(tmp_path / "good.mp4")
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute("INSERT INTO photos(id, path, root, rel, name, ext, size,"
                     " mtime, kind, dur) VALUES (201,?,?,'','x.mp4','.mp4',1,1,"
                     "'video',10)", (good, str(tmp_path)))
        conn.commit()
    os.makedirs(os.path.dirname(md.frame_file(201, 0)), exist_ok=True)
    with open(md.frame_file(201, 0), "wb") as fh:
        fh.write(b"ready")
    calls = []
    monkeypatch.setattr(md, "make_frames", lambda *a: calls.append(a) or 1)
    md.warm_frames()
    assert calls == [] and md.FRAMES["total"] == 0


# --------------------------------------------------------------- загрузка фото ---
def test_upsert_photo_inserts_then_updates(app, cache, tmp_path):
    root = tmp_path / "vova"
    root.mkdir()
    app.ROOTS_ORIG = rt.ROOTS
    old = rt.ROOTS
    rt.ROOTS = [str(root)]
    try:
        path = root / "a.jpg"
        Image.new("RGB", (50, 40), (1, 2, 3)).save(str(path), "JPEG")
        with db.db() as conn:
            conn.execute("DELETE FROM photos")
            pid = sc.upsert_photo(conn, str(path))
            assert pid
            row = conn.execute("SELECT * FROM photos WHERE id = ?", (pid,)).fetchone()
            assert row["root"] == str(root) and row["w"] == 50 and row["geo_tried"] == 1
            # Второй раз — та же строка, а не дубль.
            time.sleep(0.01)
            Image.new("RGB", (60, 50), (1, 2, 3)).save(str(path), "JPEG")
            assert sc.upsert_photo(conn, str(path)) == pid
            assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
            assert conn.execute("SELECT w FROM photos").fetchone()["w"] == 60
    finally:
        rt.ROOTS = old


def test_upsert_photo_keeps_hand_set_date(app, cache, tmp_path):
    root = tmp_path / "vova"
    root.mkdir()
    old = rt.ROOTS
    rt.ROOTS = [str(root)]
    try:
        path = root / "a.jpg"
        Image.new("RGB", (10, 10)).save(str(path), "JPEG")
        with db.db() as conn:
            conn.execute("DELETE FROM photos")
            pid = sc.upsert_photo(conn, str(path))
            conn.execute("UPDATE photos SET taken = 555, taken_fixed = 1 WHERE id = ?",
                         (pid,))
            conn.commit()
            time.sleep(0.01)
            Image.new("RGB", (11, 11)).save(str(path), "JPEG")
            sc.upsert_photo(conn, str(path))
            assert conn.execute("SELECT taken FROM photos WHERE id = ?",
                                (pid,)).fetchone()["taken"] == 555
    finally:
        rt.ROOTS = old


def test_read_meta_gps_goes_into_upsert(app, cache, tmp_path, monkeypatch):
    """Координаты из EXIF сразу превращаются в город при заведении строки."""
    root = tmp_path / "vova"
    root.mkdir()
    cities = tmp_path / "cities.tsv"
    cities.write_text("Омск\t54.99\t73.37\tОмск\t1178391\n", encoding="utf-8")
    monkeypatch.setattr(geo, "CITIES_FILE", str(cities))
    monkeypatch.setattr(geo, "_CITIES", None)
    monkeypatch.setattr(geo, "_CITY_POP", None)
    old = rt.ROOTS
    rt.ROOTS = [str(root)]
    try:
        path = root / "a.jpg"
        Image.new("RGB", (10, 10)).save(str(path), "JPEG")
        monkeypatch.setattr(sc, "read_meta",
                            lambda p: {"w": 10, "h": 10, "taken": None, "dur": None,
                                       "err": None, "lat": 54.9912, "lon": 73.3712})
        with db.db() as conn:
            conn.execute("DELETE FROM photos")
            pid = sc.upsert_photo(conn, str(path))
            row = conn.execute("SELECT place, place_fold FROM photos WHERE id = ?",
                               (pid,)).fetchone()
        assert row["place"] == "Омск" and row["place_fold"]
    finally:
        rt.ROOTS = old


def test_bitrate_is_size_over_duration():
    # 100 МБ за 100 с — это 8 Мбит/с
    assert round(md.bitrate_mbps(100_000_000, 100)) == 8


def test_bitrate_needs_both_numbers():
    assert md.bitrate_mbps(0, 100) is None
    assert md.bitrate_mbps(1000, 0) is None
    assert md.bitrate_mbps(None, None) is None


def test_heavy_file_threshold_follows_the_settings(monkeypatch):
    # порог 6 Мбит/с по умолчанию: 50 Мбит/с — тяжело, 3 Мбит/с — нет
    assert md.too_heavy(625_000_000, 100) is True
    assert md.too_heavy(37_500_000, 100) is False
    monkeypatch.setattr(md, "PLAY_MAX_MBPS", 100.0)
    assert md.too_heavy(625_000_000, 100) is False


def test_heavy_file_looks_the_row_up(app, tmp_path):
    path = str(tmp_path / "clip.mp4")
    with open(path, "wb") as fh:
        fh.write(b"0" * 1024)
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute(
            "INSERT INTO photos(path, root, rel, name, ext, size, mtime, kind, dur)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (path, str(tmp_path), "clip.mp4", "clip.mp4", ".mp4",
             625_000_000, 1, "video", 100.0))
        conn.commit()
    assert md.heavy_file(path) is True
    with db.db() as conn:
        conn.execute("UPDATE photos SET dur = 400.0 WHERE path = ?", (path,))
        conn.commit()
    # 625 МБ за 400 с — уже 12 Мбит/с, всё ещё тяжело
    assert md.heavy_file(path) is True
    with db.db() as conn:
        conn.execute("UPDATE photos SET dur = 2000.0 WHERE path = ?", (path,))
        conn.commit()
    assert md.heavy_file(path) is False
    assert md.heavy_file(str(tmp_path / "нет-такого.mp4")) is False


def test_heavy_info_returns_the_duration_too(app, tmp_path):
    path = str(tmp_path / "clip.mp4")
    with open(path, "wb") as fh:
        fh.write(b"0" * 1024)
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.execute(
            "INSERT INTO photos(path, root, rel, name, ext, size, mtime, kind, dur)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (path, str(tmp_path), "clip.mp4", "clip.mp4", ".mp4",
             625_000_000, 1, "video", 100.0))
        conn.commit()
    assert md.heavy_info(path) == (True, 100.0)
    # строки нет — не тяжело и длительность неизвестна
    assert md.heavy_info(str(tmp_path / "нет.mp4")) == (False, 0.0)


def test_fix_wait_grows_with_the_clip_but_has_a_ceiling():
    # секундный ролик — ждём около двух секунд: пережатие быстрее реального времени
    assert round(md.fix_wait_seconds(1), 1) == 2.1
    assert round(md.fix_wait_seconds(7.4), 1) == 5.9
    # длинный ролик не ждём: пережатие минутного 4K идёт минутами
    assert md.fix_wait_seconds(600) == 0.0
    assert md.fix_wait_seconds(0) == 0.0
    assert md.fix_wait_seconds(None) == 0.0
    # если пережатие заведомо не успеет — ждём только на запуск, а не потолок
    assert md.FIX_WAIT_MAX == 7.0
    assert md.fix_wait_seconds(119) == 0.5
    assert md.fix_wait_seconds(20) == 0.5
    # на границе: 1.5 + 0.6 * 10 = 7.5 > потолка, значит тоже не ждём
    assert md.fix_wait_seconds(10) == 0.5
    assert round(md.fix_wait_seconds(8), 2) == 6.3


def test_fix_wait_finds_the_ready_copy(tmp_path, monkeypatch):
    path = str(tmp_path / "clip.mp4")
    copy = tmp_path / "copy.mp4"
    copy.write_bytes(b"x")
    monkeypatch.setattr(md, "proxy_file", lambda _p: str(copy))
    # копия уже лежит — ждать нечего
    assert md.video_fix_wait(path, 10.0) is True


def test_fix_wait_marks_the_request_as_live(tmp_path, monkeypatch):
    path = str(tmp_path / "clip.mp4")
    monkeypatch.setattr(md, "proxy_file", lambda _p: str(tmp_path / "нет.mp4"))
    monkeypatch.setattr(md, "video_fix_start", lambda p: "running")
    seen = []

    def slow_wait(_p, limit):
        # пока запрос ждёт, счётчик живых запросов должен быть поднят
        seen.append(md.HOT["n"])
        return False

    monkeypatch.setattr(md, "fix_wait_seconds", slow_wait)
    before = md.HOT["n"]
    md.video_fix_wait(path, 0.05)
    # после ожидания счётчик возвращается на место, даже если копия не готова
    assert md.HOT["n"] == before


def test_fix_wait_without_a_copy_and_without_time_is_false(tmp_path, monkeypatch):
    path = str(tmp_path / "clip.mp4")
    monkeypatch.setattr(md, "proxy_file", lambda _p: str(tmp_path / "нет.mp4"))
    started = []
    monkeypatch.setattr(md, "video_fix_start", lambda p: started.append(p))
    # нулевой лимит — не запускаем пережатие и не ждём
    assert md.video_fix_wait(path, 0) is False
    assert started == []


def test_hardware_proxy_command_decodes_on_the_gpu():
    cmd = md._proxy_hw("/in.mp4", "/out.mp4")
    text = " ".join(cmd)
    assert "vaapi=va:" + md.HW_DEV in text
    assert "scale_vaapi=" in text and "hwdownload" in text
    # кодирует всё равно процессор: аппаратный кодировщик старых ядер падает
    assert "libx264" in text
    assert cmd[-1] == "/out.mp4"


def test_software_proxy_command_has_no_vaapi():
    text = " ".join(md._proxy_sw("/in.mp4", "/out.mp4"))
    assert "vaapi" not in text and "hwdownload" not in text
    assert "libx264" in text


def test_make_proxy_falls_back_to_the_cpu_when_the_gpu_fails(app, cache, tmp_path,
                                                             monkeypatch):
    dev = tmp_path / "renderD128"
    dev.write_bytes(b"")
    monkeypatch.setattr(md, "HW_DEV", str(dev))
    path = video_file(tmp_path / "v.avi")
    seen = []

    def fake(cmd, t):
        seen.append(" ".join(cmd))
        if "vaapi" in " ".join(cmd):
            raise OSError("видеоядро не умеет этот кодек")
        with open(cmd[-1], "wb") as fh:
            fh.write(b"x" * 2048)

    monkeypatch.setattr(sc, "run_timeout", fake)
    assert md.make_proxy(path) is True
    assert len(seen) == 2 and "vaapi" in seen[0] and "vaapi" not in seen[1]
    assert md.proxy_ready(path) is True
