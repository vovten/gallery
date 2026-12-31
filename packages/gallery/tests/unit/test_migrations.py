"""Миграции схемы: сервер обязан поднимать старую базу, а не требовать новую.

Боевая база живёт с 25 тысячами строк, и «снести и создать заново» — это потеря
дат, скрытий, заметок и родни. Поэтому init_db() не создаёт таблицы, а доводит
существующие: колонки добавляются ALTER'ом, старые значения бэкфиллятся, ключ
user_kin переезжает на новую тройку.

Тесты кладут рядом «базу из прошлого года» и проверяют два свойства: схема
догналась и данные не потерялись.
"""
import sqlite3

from gallery import runtime as rt

from gallery import db as db
from gallery import textutil as tx

import pytest

LEGACY_PHOTOS = """
CREATE TABLE photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    root TEXT NOT NULL,
    rel TEXT NOT NULL,
    name TEXT NOT NULL,
    ext TEXT NOT NULL,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    taken REAL,
    w INTEGER,
    h INTEGER,
    err TEXT
)
;
"""


@pytest.fixture
def legacy(tmp_path, app, monkeypatch):
    """Пустая «старая» база: только таблицы, которые были год назад."""
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    conn.executescript(
        LEGACY_PHOTOS
        + """
        INSERT INTO photos(path, root, rel, name, ext, size, mtime, taken)
        VALUES ('/photos/vova/Ёлка.JPG', '/photos/vova', 'Ёлка.JPG',
                'Ёлка.JPG', 'jpg', 10, 1715300000, NULL);
        CREATE TABLE photo_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            photo_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            created REAL NOT NULL,
            updated REAL
        );
        INSERT INTO photo_notes(photo_id, user_id, text, created)
        VALUES (1, 1, 'Ёлка в Омске', 1715300000);
        CREATE TABLE albums (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            owner_id INTEGER,
            created_ts REAL NOT NULL
        );
        CREATE TABLE album_photos (
            album_id INTEGER NOT NULL,
            photo_id INTEGER NOT NULL,
            ts REAL NOT NULL,
            PRIMARY KEY (album_id, photo_id)
        );
        CREATE TABLE face_cluster (
            id INTEGER PRIMARY KEY,
            size INTEGER NOT NULL,
            photo_id INTEGER NOT NULL,
            x1 REAL, y1 REAL, x2 REAL, y2 REAL,
            name TEXT
        );
        INSERT INTO face_cluster(id, size, photo_id, name)
        VALUES (3, 12, 1, 'Вова');
        CREATE TABLE user_kin (
            user_id INTEGER NOT NULL,
            term TEXT NOT NULL,
            term_fold TEXT NOT NULL,
            cluster_id INTEGER NOT NULL,
            PRIMARY KEY (user_id, term_fold)
        );
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(rt, "DB_PATH", path)
    return path


def columns(app, path, table):
    conn = sqlite3.connect(path)
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
    finally:
        conn.close()


def test_init_db_adds_every_column_the_code_expects(legacy, app):
    db.init_db()
    photos = columns(app, legacy, "photos")
    assert {"name_fold", "kind", "dur", "hidden", "taken_fixed",
            "lat", "lon", "place", "place_fold", "geo_tried"} <= photos
    assert "visible_all" in columns(app, legacy, "albums")
    assert "birth" in columns(app, legacy, "face_cluster")
    assert "text_fold" in columns(app, legacy, "photo_notes")


def test_init_db_backfills_folded_names(legacy, app):
    """Поиск ходит по name_fold; без бэкфилла старая база «не находится»."""
    db.init_db()
    conn = sqlite3.connect(legacy)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT name, name_fold FROM photos WHERE id = 1").fetchone()
        assert row["name_fold"] and row["name_fold"] == tx.fold("Ёлка.JPG")
        note = conn.execute("SELECT text_fold FROM photo_notes WHERE id = 1").fetchone()
        assert note["text_fold"] == tx.fold2("Ёлка в Омске")
    finally:
        conn.close()


def test_init_db_rebuilds_user_kin_without_losing_rows(legacy, app):
    """Ключ user_kin стал тройкой: старые роли должны переехать, а не исчезнуть."""
    conn = sqlite3.connect(legacy)
    conn.execute("INSERT INTO user_kin VALUES (1, 'мама', 'мама', 3)")
    conn.commit()
    conn.close()

    db.init_db()

    conn = sqlite3.connect(legacy)
    conn.row_factory = sqlite3.Row
    try:
        pk = [r[1] for r in conn.execute("PRAGMA table_info(user_kin)") if r[5]]
        assert set(pk) == {"user_id", "term_fold", "cluster_id"}
        rows = conn.execute("SELECT * FROM user_kin").fetchall()
        assert len(rows) == 1 and rows[0]["cluster_id"] == 3
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert "user_kin_old" not in tables
    finally:
        conn.close()


def test_init_db_fills_aliases_from_old_names(legacy, app):
    """До псевдонимов имя жило в face_cluster.name — его надо перенести."""
    db.init_db()
    conn = sqlite3.connect(legacy)
    conn.row_factory = sqlite3.Row
    try:
        alias = conn.execute("SELECT * FROM face_alias WHERE cluster_id = 3").fetchone()
        assert alias["alias"] == "Вова" and alias["alias_fold"] == tx.fold("Вова")
        # Формы имён пересобираются на старте: «Вовы» должно находиться.
        forms = {r[0] for r in conn.execute(
            "SELECT form_fold FROM name_form WHERE cluster_id = 3")}
        assert tx.fold("вовы") in forms
    finally:
        conn.close()


def test_init_db_is_idempotent(legacy, app):
    """Второй старт на уже миграционной базе ничего не ломает и не дублирует."""
    db.init_db()
    db.init_db()
    conn = sqlite3.connect(legacy)
    try:
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_kin").fetchone()[0] == 0
    finally:
        conn.close()
