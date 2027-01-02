"""База: подключение и схема.

Одна SQLite-база на весь сервер. Схему дополняем миграциями «на месте»:
у людей уже есть база на 40 ГБ фотографий, пересоздавать её нельзя.
Каждая миграция идемпотентна — «добавь колонку, если её нет».
"""

import os
import sqlite3

from . import auth, runtime as rt, uploads
from .names import rebuild_name_forms
from .textutil import fold, fold2

# ---------------------------------------------------------------- database ---
def db():
    conn = sqlite3.connect(rt.DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.create_function("fold", 1, fold, deterministic=True)
    return conn


def init_db():
    parent = os.path.dirname(rt.DB_PATH)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with db() as conn:
        uploads.ensure_schema(conn)
        conn.execute(
            """CREATE TABLE IF NOT EXISTS photos (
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
                   err TEXT,
                   name_fold TEXT
               )"""
        )
        # Готовая свёрнутая форма имени: fold() — питоновская функция, и любой
        # запрос с fold(name) заставляет SQLite прогонять её по всем строкам
        # (24 806 → 250–500 мс). Колонка считается один раз при вставке.
        cols = [r[1] for r in conn.execute("PRAGMA table_info(photos)")]
        if "name_fold" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN name_fold TEXT")
            cols.append("name_fold")
        # kind: 'photo' или 'video'. dur — длительность видео в секундах.
        # Колонки добавляются миграцией: база уже живёт с 25 тысячами строк.
        if "kind" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN kind TEXT NOT NULL"
                         " DEFAULT 'photo'")
            cols.append("kind")
        if "dur" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN dur REAL")
            cols.append("dur")
        # hidden: файл скрыт от всех, кроме админа. Сам файл остаётся на месте —
        # это не корзина: снять галочку можно в любой момент, и ничего не пропадёт.
        if "hidden" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
            cols.append("hidden")
        # taken_fixed: дату правил человек (админка). Скан такую строку не перезаписывает:
        # EXIF в файле остаётся прежним, а показанная дата — та, что поставили руками.
        if "taken_fixed" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN taken_fixed INTEGER NOT NULL DEFAULT 0")
            cols.append("taken_fixed")
        # Место съёмки: координаты из EXIF и ближайший город из справочника
        # (data/cities_ru.tsv). place_fold — свёрнутое имя города, по нему ищет
        # строка поиска; lat/lon отдаём клиенту, он показывает их в просмотре.
        if "lat" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN lat REAL")
            cols.append("lat")
        if "lon" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN lon REAL")
            cols.append("lon")
        if "place" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN place TEXT")
            cols.append("place")
        if "place_fold" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN place_fold TEXT")
            cols.append("place_fold")
        # geo_tried: файл уже смотрели на предмет координат. Нужен, чтобы
        # досчёт после обновления не перечитывал 28 тысяч файлов при каждом
        # старте — у большинства снимков GPS нет вовсе.
        if "geo_tried" not in cols:
            conn.execute("ALTER TABLE photos ADD COLUMN geo_tried INTEGER NOT NULL DEFAULT 0")
            cols.append("geo_tried")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_hidden ON photos(hidden)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_kind ON photos(kind)")
        # Кэш перекодированных копий: path → состояние (done/fail/skip/gone).
        # Отдельная таблица, потому что к сканированию она отношения не имеет.
        conn.execute("CREATE TABLE IF NOT EXISTS proxy ("
                     " path TEXT PRIMARY KEY, state TEXT NOT NULL,"
                     " ts REAL NOT NULL, codec TEXT)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_name_fold"
                     " ON photos(name_fold)")
        if conn.execute("SELECT COUNT(*) FROM photos WHERE name_fold IS NULL"
                        ).fetchone()[0]:
            conn.executemany(
                "UPDATE photos SET name_fold = ? WHERE id = ?",
                [(fold(r[1]), r[0]) for r in conn.execute(
                    "SELECT id, name FROM photos WHERE name_fold IS NULL")])
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_taken ON photos(taken)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_mtime ON photos(mtime)")
        # Галерея всегда листает по COALESCE(taken, mtime) DESC. Без индекса
        # на выражении SQLite сортирует все 24 806 строк на каждый лист:
        # 40 мс на первом, 103 мс на шестом тысяче. С индексом — 1 и 12 мс.
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_sort"
                     " ON photos(COALESCE(taken, mtime) DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photos_root ON photos(root)")
        # Публичные ссылки на отдельные фото: живут вне сессии, отдаются без входа.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS shares (
                   token TEXT PRIMARY KEY,
                   path TEXT NOT NULL,
                   name TEXT NOT NULL,
                   created REAL NOT NULL,
                   expires REAL NOT NULL,
                   created_by INTEGER,
                   views INTEGER NOT NULL DEFAULT 0
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_shares_path ON shares(path)")
        # Глобальные настройки (одна строка на ключ). Правит только админ.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS settings (
                   key TEXT PRIMARY KEY,
                   value TEXT NOT NULL
               )"""
        )
        # Оценки «это документ/скан/схема». Считаются офлайн (на хосте),
        # сюда только импортируются: в контейнере нет ни numpy, ни torch.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS doc_flags (
                   photo_id INTEGER PRIMARY KEY,
                   score REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_doc_flags_score ON doc_flags(score)")
        # Оценки обученного фильтра мусора. ОТДЕЛЬНАЯ таблица от doc_flags:
        # doc_flags — ручная офлайн-модель документов, trash_flags — центроид
        # на ручных отметках админа. Шкалы разные, смешивать нельзя.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS trash_flags (
                   photo_id INTEGER PRIMARY KEY,
                   score REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_trash_flags_score"
                     " ON trash_flags(score)")
        # Ручные отметки администратора: «это мусор» / «это не мусор».
        # label 1 = мусор, 0 = явно не мусор (защита от ложных срабатываний).
        # По этим отметкам на хосте обучается классификатор, результат едет
        # обратно в doc_flags. Здесь только хранилище, никаких вычислений.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS doc_label (
                   photo_id INTEGER PRIMARY KEY,
                   label INTEGER NOT NULL,
                   created REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_doc_label_label ON doc_label(label)")
        # Избранное: личные закладки. Ключ (пользователь, файл) — у каждого свой
        # список, поэтому user_id обязателен: «сердечко» Вовы не должно всплывать
        # у Ксюши. Отдельная таблица, а не колонка в photos: фото пересканируются
        # и строки перезаписываются, закладки при этом должны выжить.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS favorites (
                   user_id INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (user_id, photo_id)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_favorites_user ON favorites(user_id, ts DESC)")
        # Заметки к фото и видео: общие на всю семью, с автором. Отдельная
        # таблица, а не колонка в photos: строки фото перезаписывает скан,
        # а заметки должны выжить. Видны всем, кому видно само фото.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS photo_notes (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   photo_id INTEGER NOT NULL,
                   user_id INTEGER NOT NULL,
                   text TEXT NOT NULL,
                   created REAL NOT NULL,
                   updated REAL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photo_notes_photo"
                     " ON photo_notes(photo_id, created)")
        # Нормализованный текст заметки: по нему идёт поиск, иначе «Ёлка»
        # не находится запросом «елка», а «ПОЕЗДКА» — запросом «поездка».
        cols = [r[1] for r in conn.execute("PRAGMA table_info(photo_notes)")]
        if "text_fold" not in cols:
            conn.execute("ALTER TABLE photo_notes"
                         " ADD COLUMN text_fold TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_photo_notes_fold"
                     " ON photo_notes(text_fold)")
        # Бэкфилл: заметки, написанные до появления колонки, иначе поиск их
        # не увидит. Один раз, по пустому text_fold.
        if conn.execute("SELECT COUNT(*) FROM photo_notes WHERE text_fold = ''"
                        ).fetchone()[0]:
            conn.executemany(
                "UPDATE photo_notes SET text_fold = ? WHERE id = ?",
                [(fold2(r[1]), r[0]) for r in conn.execute(
                    "SELECT id, text FROM photo_notes WHERE text_fold = ''")])
        # Виртуальные альбомы: не папки на диске, а списки фото в базе.
        # owner_id IS NULL — общий альбом (создаёт только админ), иначе личный.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS albums (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   title TEXT NOT NULL,
                   owner_id INTEGER,
                   created_ts REAL NOT NULL
               )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_photos (
                   album_id INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (album_id, photo_id)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_photos_photo ON album_photos(photo_id)")
        # visible_all: владелец сам открыл альбом всем. По умолчанию закрыт —
        # альбомы личные, пока человек не решил иначе.
        acols = [r[1] for r in conn.execute("PRAGMA table_info(albums)")]
        if "visible_all" not in acols:
            conn.execute("ALTER TABLE albums ADD COLUMN visible_all INTEGER NOT NULL DEFAULT 0")
        # Альбом, который человек спрятал у себя: чужой альбом открыли всем или
        # выдали доступ, а видеть его в своей полке он не хочет. Скрытие личное:
        # на других не влияет, вернуть можно в настройках → «Просмотр» (30.12).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_hidden (
                   user_id INTEGER NOT NULL,
                   album_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (user_id, album_id)
               )"""
        )
        # Кому выдан доступ к альбому (админ раздаёт вручную).
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_access (
                   album_id INTEGER NOT NULL,
                   user_id INTEGER NOT NULL,
                   ts REAL NOT NULL,
                   PRIMARY KEY (album_id, user_id)
               )"""
        )
        # Гостевые ссылки на альбом: /g/<токен> без входа. Пароль (если задан)
        # лежит хешем, expires = NULL — бессрочно, can_upload — можно ли досылать.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_links (
                   token TEXT PRIMARY KEY,
                   album_id INTEGER NOT NULL,
                   created REAL NOT NULL,
                   expires REAL,
                   password TEXT,
                   can_upload INTEGER NOT NULL DEFAULT 1,
                   created_by INTEGER,
                   views INTEGER NOT NULL DEFAULT 0,
                   uploads INTEGER NOT NULL DEFAULT 0
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_links_album"
                     " ON album_links(album_id)")
        # События: «собрать альбом из этого дня?» Событие считается на лету
        # из дат, мест и пауз; в базе живут только два следа — какие события
        # человек отклонил («Не надо») и какой альбом из какого события вырос.
        # Ключ события: ev:<начало в секундах>:<город>. Он не зависит от
        # порядка обхода, поэтому отклонение переживает пересчёт.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS event_skip (
                   key TEXT PRIMARY KEY,
                   created REAL NOT NULL
               )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS album_events (
                   album_id INTEGER PRIMARY KEY,
                   key TEXT NOT NULL,
                   start_ts REAL NOT NULL,
                   end_ts REAL NOT NULL,
                   place TEXT,
                   created REAL NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_album_events_key"
                     " ON album_events(key)")
        # Кластеры лиц. Считаются офлайн на хосте (InsightFace + greedy centroid),
        # сюда импортируются. Имя кластера задаёт админ, оно же — метка человека.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS face_cluster (
                   id INTEGER PRIMARY KEY,
                   size INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL,
                   x1 REAL, y1 REAL, x2 REAL, y2 REAL,
                   name TEXT
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_cluster_size ON face_cluster(size DESC)")
        # Дата рождения человека: по ней ищется «день рождения мамы».
        # Храним ISO-дату; год может отсутствовать — тогда «--05-14».
        cols_fc = {r[1] for r in conn.execute("PRAGMA table_info(face_cluster)")}
        if "birth" not in cols_fc:
            conn.execute("ALTER TABLE face_cluster ADD COLUMN birth TEXT")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS face_member (
                   face_id INTEGER PRIMARY KEY,
                   cluster_id INTEGER NOT NULL,
                   photo_id INTEGER NOT NULL
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_member_cl ON face_member(cluster_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_member_photo ON face_member(photo_id)")
        # Псевдонимы: у одного человека может быть несколько имён («Вова»,
        # «Владимир», «Вовка»). Храним каждое отдельно, чтобы поиск не склеивал
        # соседние слова из строки «Вова, Владимир».
        conn.execute(
            """CREATE TABLE IF NOT EXISTS face_alias (
                   cluster_id INTEGER NOT NULL,
                   alias TEXT NOT NULL,
                   alias_fold TEXT NOT NULL,
                   PRIMARY KEY (cluster_id, alias_fold)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_face_alias_fold ON face_alias(alias_fold)")
        # Формы имён: падежи и «домашние» варианты. Нужны, чтобы «Вовы»
        # находило Вову точно, без нечёткого угадывания.
        conn.execute(
            """CREATE TABLE IF NOT EXISTS name_form (
                   form_fold TEXT NOT NULL,
                   cluster_id INTEGER NOT NULL,
                   alias_fold TEXT NOT NULL,
                   PRIMARY KEY (form_fold, cluster_id)
               )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_name_form_fold ON name_form(form_fold)")
        # Родня на пользователя: «мама» у Вовы — Галя, у Ксюши — Баба Ната.
        # Ключ — тройка (пользователь, термин, человек): одно и то же слово
        # бывает у двух людей сразу — два брата, две бабушки. С прежним ключом
        # (пользователь, термин) второй молча затирал первого, и в редакторе
        # это выглядело как «ввожу роль, а она исчезает».
        conn.execute(
            """CREATE TABLE IF NOT EXISTS user_kin (
                   user_id INTEGER NOT NULL,
                   term TEXT NOT NULL,
                   term_fold TEXT NOT NULL,
                   cluster_id INTEGER NOT NULL,
                   PRIMARY KEY (user_id, term_fold, cluster_id)
               )"""
        )
        # Старая база: ключ без cluster_id. Перекладываем и меняем схему.
        pk_cols = [r[1] for r in conn.execute("PRAGMA table_info(user_kin)")
                   if r[5]]
        if "cluster_id" not in pk_cols:
            conn.execute("ALTER TABLE user_kin RENAME TO user_kin_old")
            conn.execute(
                """CREATE TABLE user_kin (
                       user_id INTEGER NOT NULL,
                       term TEXT NOT NULL,
                       term_fold TEXT NOT NULL,
                       cluster_id INTEGER NOT NULL,
                       PRIMARY KEY (user_id, term_fold, cluster_id)
                   )"""
            )
            conn.execute(
                "INSERT OR IGNORE INTO user_kin(user_id, term, term_fold, cluster_id)"
                " SELECT user_id, term, term_fold, cluster_id FROM user_kin_old"
            )
            conn.execute("DROP TABLE user_kin_old")
        # Разовое заполнение для имён, заданных до появления псевдонимов.
        have = conn.execute("SELECT COUNT(*) FROM face_alias").fetchone()[0]
        if not have:
            for cid, name in conn.execute(
                    "SELECT id, name FROM face_cluster "
                    "WHERE name IS NOT NULL AND name <> ''").fetchall():
                conn.execute(
                    "INSERT OR IGNORE INTO face_alias VALUES (?, ?, ?)",
                    (cid, name, fold(name)))
        # Формы пересобираем при каждом старте: их десятки на кластер, зато
        # таблица не разъезжается с правилами после правки кода (было:
        # «тёщой» вместо «тёщей» до повторного сохранения имени).
        for (cid,) in conn.execute(
                "SELECT DISTINCT cluster_id FROM face_alias").fetchall():
            rebuild_name_forms(conn, cid)
        conn.commit()
    with db() as conn:
        auth.init_auth(conn)
