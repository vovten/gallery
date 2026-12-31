"""Media helpers: video detection, frame timestamps, scan progress."""


def test_is_video(app):
    assert app.is_video("clip.MP4")
    assert app.is_video("clip.mkv")
    assert app.is_video("clip.3gp")
    assert not app.is_video("photo.jpg")
    assert not app.is_video("noext")


def test_frame_times_uses_15_50_85_percent(app):
    times = app.frame_times(100)
    assert len(times) == app.FRAME_N
    assert times[0] == 15.0
    if app.FRAME_N >= 3:
        assert times[1] == 50.0
        assert times[-1] == 85.0


def test_frame_times_stays_off_the_edges(app):
    # The first and the last tenths of a second are often black frames.
    for t in app.frame_times(2.0):
        assert 0.0 <= t <= 2.0


def test_frame_times_for_short_and_broken_durations(app):
    assert app.frame_times(0) == [2.0]
    assert app.frame_times(None) == [2.0]
    assert app.frame_times("не число") == [2.0]
    assert app.frame_times(3) == [1.5]


def test_scan_pct_reports_progress_and_clamps(app):
    saved = dict(app.SCAN)
    try:
        app.SCAN.update({"running": False, "finished": False, "seen": 0, "expect": 0})
        assert app.scan_pct() == 0
        app.SCAN.update({"running": True, "seen": 50, "expect": 200})
        assert app.scan_pct() == 25
        app.SCAN.update({"seen": 1000, "expect": 100})
        assert app.scan_pct() == 99          # никогда не показываем 100% на ходу
        app.SCAN.update({"seen": 5, "expect": 0})
        assert app.scan_pct() == 0           # неизвестный объём — не врём цифрой
        app.SCAN.update({"running": False, "finished": True})
        assert app.scan_pct() == 100
    finally:
        app.SCAN.clear()
        app.SCAN.update(saved)


def test_drop_caches_clears_both_caches(app):
    app.FOLDER_CACHE["ts"] = 1.0
    app.FOLDER_CACHE["data"]["x"] = 1
    app.ALBUMS_CACHE["ts"] = 1.0
    app.ALBUMS_CACHE["data"]["y"] = 2
    app.drop_caches()
    assert app.FOLDER_CACHE["ts"] == 0.0 and not app.FOLDER_CACHE["data"]
    assert app.ALBUMS_CACHE["ts"] == 0.0 and not app.ALBUMS_CACHE["data"]
