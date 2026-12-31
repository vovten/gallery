"""Сканер, уборка корзины и уборка пропавших файлов — без сети и без ffmpeg.

Это самая «железная» часть сервера: она ходит по диску, читает EXIF и удаляет
строки. Тесты подсовывают настоящие файлы во временное дерево и проверяют, что
строка появилась, обновилась, исчезла — и что предохранители не дают снести
архив целиком.
"""
import os
import time

from gallery import runtime as rt
from gallery import geo as geo
from gallery import db as db
from gallery import settings_store as st
from gallery import scanner as sc
from gallery import maintenance as mt

import pytest


@pytest.fixture
def tree(app, monkeypatch, tmp_path):
    """Своё фото-дерево и своя корзина на каждый тест."""
    root = tmp_path / "vova"
    other = tmp_path / "ksusha"
    root.mkdir()
    other.mkdir()
    trash = tmp_path / "trash"
    trash.mkdir()
    monkeypatch.setattr(rt, "ROOTS", [str(root), str(other)])
    monkeypatch.setattr(rt, "TRASH_DIR", str(trash))
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.commit()
    yield {"root": root, "other": other, "trash": trash}


def photo(path, color=(200, 120, 60), size=(64, 48)):
    from PIL import Image
    im = Image.new("RGB", size, color)
    im.save(str(path), "JPEG")
    return str(path)


def test_scan_adds_updates_and_forgets(app, tree):
    p = photo(tree["root"] / "a.jpg")
    assert sc.scan() is True
    with db.db() as conn:
        row = conn.execute("SELECT * FROM photos WHERE path = ?", (p,)).fetchone()
    assert row and row["kind"] == "photo" and row["w"] == 64
    assert rt.SCAN["added"] == 1

    # Второй проход: файл не менялся — строку не трогаем.
    sc.scan()
    assert rt.SCAN["updated"] == 0 and rt.SCAN["added"] == 0

    # Файл переписали — размер/mtime другие, строка обновилась.
    time.sleep(0.01)
    photo(tree["root"] / "a.jpg", color=(10, 10, 200), size=(100, 90))
    sc.scan()
    assert rt.SCAN["updated"] == 1
    with db.db() as conn:
        assert conn.execute("SELECT w FROM photos WHERE path = ?",
                            (p,)).fetchone()["w"] == 100

    # Файл убрали — скан обязан убрать строку, иначе в ленте чёрная плитка.
    os.unlink(p)
    sc.scan()
    assert rt.SCAN["removed"] == 1
    with db.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 0


def test_scan_ignores_junk_and_hidden_dirs(app, tree):
    (tree["root"] / "@cache").mkdir()
    photo(tree["root"] / "@cache" / "thumb.jpg")
    (tree["root"] / ".hidden").mkdir()
    photo(tree["root"] / ".hidden" / "x.jpg")
    with open(str(tree["root"] / "Thumbs.db"), "wb") as fh:
        fh.write(b"x")
    photo(tree["root"] / ".@__thumb_preview.jpg")
    (tree["root"] / "readme.txt").write_text("не фото")
    photo(tree["root"] / "ok.jpg")

    sc.scan()
    with db.db() as conn:
        names = [r["name"] for r in conn.execute("SELECT name FROM photos")]
    assert names == ["ok.jpg"]


def test_scan_does_not_reread_ffprobe_timeout(app, tree, monkeypatch):
    """Файл, на котором ffprobe уже висел, не должен тормозить каждый скан."""
    p = photo(tree["root"] / "clip.mp4" if False else tree["root"] / "a.jpg")
    assert sc.scan() is True
    with db.db() as conn:
        conn.execute("UPDATE photos SET err = 'ffprobe: таймаут' WHERE path = ?", (p,))
        conn.commit()

    calls = []
    monkeypatch.setattr(sc, "read_meta", lambda path: calls.append(path) or {})
    sc.scan()
    assert calls == []

    # А файл с другой ошибкой перечитываем: вдруг уже читается.
    with db.db() as conn:
        conn.execute("UPDATE photos SET err = 'ffprobe: файл не читается'"
                     " WHERE path = ?", (p,))
        conn.commit()
    sc.scan()
    assert calls == [p]


def test_scan_counts_meta_errors(app, tree, monkeypatch):
    photo(tree["root"] / "bad.jpg")
    monkeypatch.setattr(sc, "read_meta",
                        lambda path: {"w": None, "h": None, "taken": None,
                                      "dur": None, "err": "битый файл"})
    sc.scan()
    assert rt.SCAN["errors"] == 1
    with db.db() as conn:
        row = conn.execute("SELECT err FROM photos").fetchone()
    assert row["err"] == "битый файл"


def test_scan_refuses_to_run_twice(app, tree):
    rt.SCAN["running"] = True
    try:
        assert sc.scan() is False
    finally:
        rt.SCAN["running"] = False


def test_scan_keeps_hand_set_date(app, tree):
    """taken_fixed: дату правил человек — скан её не перезаписывает."""
    p = photo(tree["root"] / "a.jpg")
    sc.scan()
    with db.db() as conn:
        conn.execute("UPDATE photos SET taken = 12345, taken_fixed = 1"
                     " WHERE path = ?", (p,))
        conn.commit()
    time.sleep(0.01)
    photo(tree["root"] / "a.jpg", color=(1, 2, 3), size=(70, 70))
    sc.scan()
    with db.db() as conn:
        assert conn.execute("SELECT taken FROM photos WHERE path = ?",
                            (p,)).fetchone()["taken"] == 12345


def test_forget_paths_removes_linked_rows(app, tree):
    p = photo(tree["root"] / "a.jpg")
    sc.scan()
    with db.db() as conn:
        pid = conn.execute("SELECT id FROM photos").fetchone()["id"]
        conn.execute("INSERT INTO favorites(user_id, photo_id, ts) VALUES (1, ?, 1)",
                     (pid,))
        conn.execute("INSERT INTO photo_notes(photo_id, user_id, text, created,"
                     " text_fold) VALUES (?, 1, 'x', 1, 'x')", (pid,))
        conn.commit()
        assert sc.forget_paths(conn, [p]) == 1
        assert conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM photo_notes").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 0


def test_forget_ids_of_unknown_photo_is_noop(app):
    with db.db() as conn:
        assert sc.forget_ids(conn, [999999]) == 1


def test_purge_trash_removes_only_old_files(app, tree):
    old = tree["trash"] / "2024-01-01"
    old.mkdir()
    stale = old / "1_a.jpg"
    stale.write_bytes(b"x" * 100)
    past = time.time() - 40 * 86400
    os.utime(str(stale), (past, past))
    fresh = tree["trash"] / "new.jpg"
    fresh.write_bytes(b"y" * 10)
    os.symlink(str(fresh), str(tree["trash"] / "link.jpg"))

    files, total = mt.purge_trash(30)
    assert (files, total) == (1, 100)
    assert not stale.exists()
    assert fresh.exists()
    assert os.path.islink(str(tree["trash"] / "link.jpg"))
    # Пустая папка дня ушла вместе с файлом.
    assert not old.exists()


def test_purge_trash_refuses_to_touch_photo_roots(app, tree):
    """Один неверный PHOTO_TRASH не должен выкашивать архив."""
    app.TRASH_DIR_ORIG = rt.TRASH_DIR
    bad = os.path.join(str(tree["root"]), "trash")
    os.makedirs(bad)
    (open(os.path.join(bad, "keep.jpg"), "wb")).close()
    # TRASH_DIR уже подменён фикстурой — подменяем на папку внутри корня.
    mod = app
    old = mod.TRASH_DIR
    mod.TRASH_DIR = bad
    try:
        assert mod.purge_trash(1) == (0, 0)
        assert os.path.exists(os.path.join(bad, "keep.jpg"))
    finally:
        mod.TRASH_DIR = old


def test_purge_trash_without_folder(app, monkeypatch):
    monkeypatch.setattr(rt, "TRASH_DIR", "/nonexistent/trash")
    assert mt.purge_trash(1) == (0, 0)


def test_prune_missing_removes_rows_without_files(app, tree):
    """Пропала папка целиком (удалено с телефона) — строки уходят."""
    day = tree["root"] / "2024"
    day.mkdir()
    photo(day / "a.jpg")
    photo(tree["root"] / "b.jpg")
    sc.scan()
    with db.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 2
    import shutil
    shutil.rmtree(str(day))
    assert mt.prune_missing() == 1
    with db.db() as conn:
        names = [r["name"] for r in conn.execute("SELECT name FROM photos")]
    assert names == ["b.jpg"]


def test_prune_missing_refuses_on_mass_disappearance(app, tree):
    """Пропало почти всё — это отвалившийся диск, а не уборка."""
    import shutil
    day = tree["root"] / "2024"
    day.mkdir()
    for i in range(60):
        (day / ("%d.jpg" % i)).write_bytes(b"x")
    photo(tree["root"] / "keep.jpg")
    sc.scan()
    with db.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 61
    shutil.rmtree(str(day))
    assert mt.prune_missing() == 0
    with db.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 61


def test_prune_missing_gives_up_when_roots_are_gone(app, tree, monkeypatch):
    photo(tree["root"] / "a.jpg")
    sc.scan()
    monkeypatch.setattr(app.os.path, "isdir", lambda p: False)
    assert mt.prune_missing() == 0


def test_prune_missing_on_empty_db(app, tree):
    assert mt.prune_missing() == 0


def test_scan_config_defaults_and_clamping(app):
    with db.db() as conn:
        cfg = sc.scan_config(conn)
    assert cfg["mode"] in ("off", "interval")
    assert cfg["at"] == "04:00" and cfg["tz"] == 360

    with db.db() as conn:
        st.set_setting(conn, "scan_mode", "ежедневно")   # мусор вместо режима
        st.set_setting(conn, "scan_every", "10")          # меньше минимума
        st.set_setting(conn, "scan_at", "25:99")          # не время
        st.set_setting(conn, "scan_tz", "9999")           # не часовой пояс
        st.set_setting(conn, "scan_last", "вчера")
        cfg = sc.scan_config(conn)
    assert cfg["every"] == rt.SCAN_EVERY_MIN
    assert cfg["at"] == "04:00" and cfg["tz"] == 840 and cfg["last"] == 0.0

    with db.db() as conn:
        st.set_setting(conn, "scan_mode", "daily")
        st.set_setting(conn, "scan_every", "0")
        st.set_setting(conn, "scan_tz", "-9999")
        cfg = sc.scan_config(conn)
    assert cfg["mode"] == "daily" and cfg["every"] == 0 and cfg["tz"] == -720


def test_scan_due_interval_and_daily(app):
    now = 1715300000.0
    assert sc.scan_due({"mode": "off"}, now) is False
    assert sc.scan_due({"mode": "interval", "every": 100, "last": now - 99}, now) is False
    assert sc.scan_due({"mode": "interval", "every": 100, "last": now - 101}, now) is True
    assert sc.scan_due({"mode": "interval", "every": 0, "last": 0}, now) is False

    # daily: 04:00 по Омску (UTC+6) = 22:00 UTC предыдущих суток.
    cfg = {"mode": "daily", "at": "04:00", "tz": 360, "last": 0}
    target = now + 360 * 60 - ((now + 360 * 60) % 86400) - 360 * 60 + 4 * 3600
    assert sc.scan_due(cfg, target - 60) is False
    assert sc.scan_due(cfg, target + 60) is True
    assert sc.scan_due(dict(cfg, last=target + 1), target + 60) is False


def test_trash_config_and_due(app):
    with db.db() as conn:
        cfg = mt.trash_config(conn)
    # Удаление файлов само не включается.
    assert cfg["mode"] == "off" and cfg["days"] == 30

    with db.db() as conn:
        st.set_setting(conn, "trash_mode", "interval")
        st.set_setting(conn, "trash_every", "5")
        st.set_setting(conn, "trash_days", "0")
        st.set_setting(conn, "trash_at", "nope")
        cfg = mt.trash_config(conn)
    assert cfg["every"] == mt.TRASH_EVERY_MIN
    assert cfg["days"] == 1 and cfg["at"] == "05:00"

    with db.db() as conn:
        st.set_setting(conn, "trash_days", "99999")
        assert mt.trash_config(conn)["days"] == mt.TRASH_DAYS_MAX

    now = 1715300000.0
    assert mt.trash_due({"mode": "off"}, now) is False
    assert mt.trash_due({"mode": "interval", "every": 10, "last": now - 11}, now) is True
    assert mt.trash_due({"mode": "interval", "every": 0, "last": 0}, now) is False
    daily = {"mode": "daily", "at": "05:00", "tz": 0, "last": 0}
    target = now - (now % 86400) + 5 * 3600
    assert mt.trash_due(daily, target + 1) is True
    assert mt.trash_due(daily, target - 1) is False


def test_scan_config_public_shape(app):
    out = mt.scan_config_public(sc.scan_config(db.db()))
    assert {"mode", "every", "at", "tz", "geo", "trash", "scan"} <= set(out)
    assert out["geo"]["left"] is not None
    assert out["trash"]["every_min"] == mt.TRASH_EVERY_MIN
    assert "running" in out["scan"]


def test_geo_loop_fills_place(app, tree, monkeypatch):
    """Досчёт места съёмки: файл получил координаты → появился город."""
    cities = tree["root"].parent / "cities.tsv"
    cities.write_text("Омск\t54.99\t73.37\tОмск\t1178391\n"
                      "Тара\t56.89\t74.37\tТара\t28000\n", encoding="utf-8")
    monkeypatch.setattr(geo, "CITIES_FILE", str(cities))
    monkeypatch.setattr(geo, "_CITIES", None)
    monkeypatch.setattr(geo, "_CITY_POP", None)
    monkeypatch.setattr(app.time, "sleep", lambda s: None)

    p = photo(tree["root"] / "a.jpg")
    sc.scan()
    with db.db() as conn:
        conn.execute("UPDATE photos SET geo_tried = 0, lat = NULL, place = NULL,"
                     " place_fold = NULL")
        conn.commit()
    monkeypatch.setattr(sc, "read_meta",
                        lambda path: {"lat": 54.9912, "lon": 73.3712,
                                      "taken": None, "w": 1, "h": 1, "err": None})
    rt.GEO.update(done=0, left=0, places=0)
    sc.geo_loop()
    with db.db() as conn:
        row = conn.execute("SELECT place, place_fold, geo_tried FROM photos"
                           " WHERE path = ?", (p,)).fetchone()
    assert row["place"] == "Омск" and row["geo_tried"] == 1
    assert rt.GEO["done"] == 1 and rt.GEO["places"] == 1 and rt.GEO["running"] is False


def test_geo_loop_without_dictionary(app, monkeypatch):
    monkeypatch.setattr(geo, "CITIES_FILE", "/nonexistent/cities.tsv")
    rt.GEO.update(running=False, done=0, left=0, places=0)
    sc.geo_loop()
    assert rt.GEO["running"] is False


def test_geo_loop_nothing_to_do(app, tree, monkeypatch, tmp_path):
    cities = tmp_path / "cities.tsv"
    cities.write_text("Омск\t54.99\t73.37\tОмск\t1178391\n", encoding="utf-8")
    monkeypatch.setattr(geo, "CITIES_FILE", str(cities))
    with db.db() as conn:
        conn.execute("DELETE FROM photos")
        conn.commit()
    sc.geo_loop()
    assert rt.GEO["running"] is False


def _stop_after(sleeps):
    """Подменить time.sleep так, чтобы бесконечный цикл завершился сам."""
    state = {"n": 0}

    def fake(s):
        state["n"] += 1
        if state["n"] > sleeps:
            raise SystemExit("стоп")
    return fake


def test_trash_loop_runs_purge_once(app, tree, monkeypatch):
    with db.db() as conn:
        st.set_setting(conn, "trash_mode", "interval")
        st.set_setting(conn, "trash_every", "3600")
        st.set_setting(conn, "trash_last", "0")
        st.set_setting(conn, "trash_days", "1")
    old = tree["trash"] / "2020-01-01"
    old.mkdir()
    f = old / "x.jpg"
    f.write_bytes(b"z" * 7)
    past = time.time() - 10 * 86400
    os.utime(str(f), (past, past))

    monkeypatch.setattr(app.time, "sleep", _stop_after(2))
    with pytest.raises(SystemExit):
        mt.trash_loop()
    with db.db() as conn:
        assert int(st.get_setting(conn, "trash_last_files")) == 1
        assert int(st.get_setting(conn, "trash_last_bytes")) == 7
    assert not f.exists()


def test_scan_loop_uses_schedule(app, tree, monkeypatch):
    with db.db() as conn:
        st.set_setting(conn, "scan_mode", "interval")
        st.set_setting(conn, "scan_every", "1")
        st.set_setting(conn, "scan_last", "0")
        conn.commit()
    photo(tree["root"] / "a.jpg")
    monkeypatch.setattr(app.time, "sleep", _stop_after(3))
    with pytest.raises(SystemExit):
        mt.scan_loop()
    with db.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1


def test_scan_async_is_single_flight(app, tree, monkeypatch):
    monkeypatch.setattr(app.threading, "Thread",
                        lambda **kw: type("T", (), {"start": lambda self: None})())
    rt.SCAN["running"] = False
    assert mt.scan_async() is True
    rt.SCAN["running"] = True
    try:
        assert mt.scan_async() is False
    finally:
        rt.SCAN["running"] = False
