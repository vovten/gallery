"""Auth for the gallery: users, sessions, per-user directory permissions.

Stdlib only. Password hashing via hashlib.scrypt, session tokens are random
secrets whose SHA-256 (never the token itself) is stored in SQLite.
"""
import hashlib
import hmac
import secrets
import re
import sqlite3
import time

SESSION_COOKIE = "gallery_sid"
SESSION_TTL = 12 * 3600          # без «запомнить» — сессионная кука + 12 ч на сервере
SESSION_TTL_REMEMBER = 30 * 86400

# scrypt: n=2**14, r=8, p=1 — ~50 мс на проверку, память 16 МБ. Разумный дефолт.
SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32


# ------------------------------------------------------------- passwords ---
# Короче — уже подбирается перебором за часы, а галерея открыта в локальной сети.
MIN_PASSWORD = 8


def hash_password(password):
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N,
                        r=SCRYPT_R, p=SCRYPT_P, dklen=SCRYPT_DKLEN,
                        maxmem=64 * 1024 * 1024)
    return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT_N, SCRYPT_R, SCRYPT_P,
                                      salt.hex(), dk.hex())


# Временный пароль диктуют голосом и переписывают с экрана, поэтому без
# похожих символов: без 0/O, 1/l/I.
PWD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def gen_password(length=10):
    """Случайный пароль с буквами и цифрами: «k7Rt-mQ2»-подобный, без дефисов."""
    while True:
        pwd = "".join(secrets.choice(PWD_ALPHABET) for _ in range(length))
        if any(c.isdigit() for c in pwd) and any(c.isalpha() for c in pwd):
            return pwd


def verify_password(password, stored):
    try:
        algo, n, r, p, salt_hex, hash_hex = (stored or "").split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
                            n=int(n), r=int(r), p=int(p),
                            dklen=len(bytes.fromhex(hash_hex)),
                            maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(dk.hex(), hash_hex)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- schema ---
def init_auth(conn):
    conn.execute(
        """CREATE TABLE IF NOT EXISTS users (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               username TEXT NOT NULL UNIQUE COLLATE NOCASE,
               pass_hash TEXT NOT NULL,
               is_admin INTEGER NOT NULL DEFAULT 0,
               disabled INTEGER NOT NULL DEFAULT 0,
               created_at REAL NOT NULL
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS sessions (
               token TEXT PRIMARY KEY,
               user_id INTEGER NOT NULL,
               created REAL NOT NULL,
               expires REAL NOT NULL,
               remember INTEGER NOT NULL DEFAULT 0,
               ua TEXT,
               ip TEXT
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id)")
    # Последняя активность сессии: по ней админка показывает «подключён».
    # Пишем не на каждый запрос, а раз в пару минут — иначе телефоны, которые
    # опрашивают ленту, заливали бы базу мелкими UPDATE.
    cols_sess = {r[1] for r in conn.execute("PRAGMA table_info(sessions)")}
    if "seen" not in cols_sess:
        conn.execute("ALTER TABLE sessions ADD COLUMN seen REAL NOT NULL DEFAULT 0")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS user_roots (
               user_id INTEGER NOT NULL,
               path TEXT NOT NULL,
               PRIMARY KEY (user_id, path)
           )"""
    )
    # Исключения внутри выданных корней: админ отмечает родителя целиком,
    # а отдельные подпапки может вычеркнуть (path — тоже префикс, как у roots).
    conn.execute(
        """CREATE TABLE IF NOT EXISTS user_deny (
               user_id INTEGER NOT NULL,
               path TEXT NOT NULL,
               PRIMARY KEY (user_id, path)
           )"""
    )
    # Персональная настройка поиска: "auto" (по паузе) или "button" (по лупе).
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if "search_mode" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN search_mode TEXT NOT NULL DEFAULT 'auto'")
    # 0 — обычный пользователь: видит всю галерею в пределах своих корней.
    # 1 — «гость альбомов»: видит только фото из альбомов, к которым дан доступ.
    if "albums_only" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN albums_only INTEGER NOT NULL DEFAULT 0")
    # Человеческое имя рядом с логином: «vovten» — это логин, а в списке
    # пользователей хочется видеть «Владимир».
    if "full_name" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN full_name TEXT NOT NULL DEFAULT ''")
    # Логин — это то, чем входят; имя и фамилия — то, как человека зовут.
    # Дата рождения: «1981-11-28» или «--11-28», если год неизвестен.
    if "first_name" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN first_name TEXT NOT NULL DEFAULT ''")
    if "last_name" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN last_name TEXT NOT NULL DEFAULT ''")
    if "birth" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN birth TEXT NOT NULL DEFAULT ''")
    # 1 — человеку разрешено лить фото и видео с телефона (по галочке админа).
    if "phone_upload" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN phone_upload INTEGER NOT NULL DEFAULT 0")
    # Квота в байтах; 0 — дефолт из uploads.py (сейчас 20 ГБ).
    if "phone_quota" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN phone_quota INTEGER NOT NULL DEFAULT 0")
    # 1 — человек может скрывать фото от всех (не админ, без настроек).
    # Выдаётся галочкой в карточке учётки.
    if "can_hide" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN can_hide INTEGER NOT NULL DEFAULT 0")
    # 1 — человек может удалять фото (файл уезжает в корзину на сервере).
    if "can_delete" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN can_delete INTEGER NOT NULL DEFAULT 0")
    # 1 — пароль временный: выдан админом при создании, при входе надо сменить.
    if "must_change" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN must_change INTEGER NOT NULL DEFAULT 0")
    conn.commit()


# ---------------------------------------------------------------- users ---
def norm_birth(value):
    """Дата рождения в одном из двух видов: «1981-11-28» или «--11-28».

    Пустая строка и мусор — это «не знаю», а не ошибка: поле необязательное.
    """
    raw = str(value or "").strip()
    if not raw:
        return ""
    # «1981-11-28» и «--11-28» (год неизвестен) — оба вида допустимы.
    m = re.match(r"^(\d{4})?--?(\d{2})-(\d{2})$", raw)
    if not m:
        m2 = re.match(r"^(\d{2})\.(\d{2})\.(\d{4})$", raw)
        if not m2:
            return ""
        raw = "%s-%s-%s" % (m2.group(3), m2.group(2), m2.group(1))
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", raw)
    year, mon, day = m.group(1) or "", int(m.group(2)), int(m.group(3))
    if not (1 <= mon <= 12 and 1 <= day <= 31):
        return ""
    if year and not (1900 <= int(year) <= 2100):
        return ""
    if year:
        return "%s-%02d-%02d" % (year, mon, day)
    return "--%02d-%02d" % (mon, day)


def person_name(first, last):
    """Как человека показывать в списках: «Владимир Алешков»."""
    return " ".join(x for x in (str(first or "").strip(), str(last or "").strip()) if x)[:64]


def _row_to_user(row, roots, deny=()):
    keys = row.keys()
    return {
        "id": row["id"],
        "username": row["username"],
        "is_admin": bool(row["is_admin"]),
        "disabled": bool(row["disabled"]),
        "created_at": row["created_at"],
        "search_mode": (row["search_mode"] if "search_mode" in keys else "auto") or "auto",
        "albums_only": bool(row["albums_only"]) if "albums_only" in keys else False,
        "full_name": ((row["full_name"] if "full_name" in keys else "") or ""),
        "first_name": ((row["first_name"] if "first_name" in keys else "") or ""),
        "last_name": ((row["last_name"] if "last_name" in keys else "") or ""),
        "birth": ((row["birth"] if "birth" in keys else "") or ""),
        "phone_upload": bool(row["phone_upload"]) if "phone_upload" in keys else False,
        "phone_quota": int(row["phone_quota"] or 0) if "phone_quota" in keys else 0,
        "must_change": bool(row["must_change"]) if "must_change" in keys else False,
        "can_hide": bool(row["can_hide"]) if "can_hide" in keys else False,
        "can_delete": bool(row["can_delete"]) if "can_delete" in keys else False,
        "roots": list(roots),
        "deny": list(deny),
    }


def _deny_for(conn, user_id):
    return [r[0] for r in conn.execute(
        "SELECT path FROM user_deny WHERE user_id = ? ORDER BY path", (user_id,))]


def get_user(conn, user_id):
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row:
        return None
    roots = [r[0] for r in conn.execute(
        "SELECT path FROM user_roots WHERE user_id = ? ORDER BY path", (user_id,))]
    return _row_to_user(row, roots, _deny_for(conn, user_id))


def get_user_by_name(conn, username):
    row = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if not row:
        return None
    roots = [r[0] for r in conn.execute(
        "SELECT path FROM user_roots WHERE user_id = ? ORDER BY path", (row["id"],))]
    return _row_to_user(row, roots, _deny_for(conn, row["id"]))


def list_users(conn):
    out = []
    for row in conn.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE"):
        roots = [r[0] for r in conn.execute(
            "SELECT path FROM user_roots WHERE user_id = ? ORDER BY path", (row["id"],))]
        out.append(_row_to_user(row, roots, _deny_for(conn, row["id"])))
    return out


def count_users(conn):
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(conn, username, password, is_admin=False, albums_only=False,
                full_name="", must_change=False, first_name="", last_name="",
                birth="", can_hide=False, can_delete=False):
    username = (username or "").strip()
    if not (2 <= len(username) <= 32):
        raise ValueError("Имя пользователя: от 2 до 32 символов")
    if len(password or "") < MIN_PASSWORD:
        raise ValueError("Пароль: минимум %d символов" % MIN_PASSWORD)
    try:
        cur = conn.execute(
            "INSERT INTO users (username, pass_hash, is_admin, albums_only,"
            " full_name, must_change, created_at, first_name, last_name, birth,"
            " can_hide, can_delete)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (username, hash_password(password), 1 if is_admin else 0,
             1 if albums_only else 0,
             person_name(first_name, last_name) or " ".join(str(full_name or "").split())[:64],
             1 if must_change else 0, time.time(),
             str(first_name or "").strip()[:32], str(last_name or "").strip()[:32],
             norm_birth(birth), 1 if can_hide else 0, 1 if can_delete else 0),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        # The unique index on username is the only integrity rule here, so this
        # always means "name taken"; the cause is dropped to keep the message clean.
        raise ValueError("Такое имя уже занято") from None
    return get_user(conn, cur.lastrowid)


def update_user(conn, user_id, password=None, is_admin=None, disabled=None,
                search_mode=None, albums_only=None, full_name=None,
                must_change=None, first_name=None, last_name=None, birth=None,
                phone_upload=None, phone_quota=None, can_hide=None, can_delete=None,
                username=None):
    # Логин — то, чем входят, поэтому меняется только с подтверждением админа.
    # Сессии не рвём: токен не зависит от логина, а человека среди ночи
    # выкидывать из приложения из-за переименования незачем.
    if username is not None:
        name = str(username or "").strip()
        if not (2 <= len(name) <= 32):
            raise ValueError("Логин: от 2 до 32 символов")
        if re.search(r"[\s/:\\]", name):
            raise ValueError("В логине не должно быть пробелов и слэшей")
        busy = conn.execute(
            "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE AND id != ?",
            (name, user_id)).fetchone()
        if busy:
            raise ValueError("Такой логин уже занят")
        conn.execute("UPDATE users SET username = ? WHERE id = ?", (name, user_id))
    if password is not None:
        if len(password) < MIN_PASSWORD:
            raise ValueError("Пароль: минимум %d символов" % MIN_PASSWORD)
        conn.execute("UPDATE users SET pass_hash = ? WHERE id = ?",
                     (hash_password(password), user_id))
        # смена пароля разлогинивает все устройства
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    if is_admin is not None:
        conn.execute("UPDATE users SET is_admin = ? WHERE id = ?",
                     (1 if is_admin else 0, user_id))
    if disabled is not None:
        conn.execute("UPDATE users SET disabled = ? WHERE id = ?",
                     (1 if disabled else 0, user_id))
        if disabled:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    if search_mode is not None:
        mode = "button" if search_mode == "button" else "auto"
        conn.execute("UPDATE users SET search_mode = ? WHERE id = ?", (mode, user_id))
    if albums_only is not None:
        conn.execute("UPDATE users SET albums_only = ? WHERE id = ?",
                     (1 if albums_only else 0, user_id))
    if can_hide is not None:
        conn.execute("UPDATE users SET can_hide = ? WHERE id = ?",
                     (1 if can_hide else 0, user_id))
    if can_delete is not None:
        conn.execute("UPDATE users SET can_delete = ? WHERE id = ?",
                     (1 if can_delete else 0, user_id))
    if phone_upload is not None:
        conn.execute("UPDATE users SET phone_upload = ? WHERE id = ?",
                     (1 if phone_upload else 0, user_id))
    if phone_quota is not None:
        try:
            q = max(0, int(phone_quota))
        except (TypeError, ValueError):
            q = 0
        conn.execute("UPDATE users SET phone_quota = ? WHERE id = ?", (q, user_id))
    if first_name is not None or last_name is not None or birth is not None:
        row = conn.execute(
            "SELECT first_name, last_name FROM users WHERE id = ?", (user_id,)).fetchone()
        first = row["first_name"] if first_name is None else str(first_name or "").strip()[:32]
        last = row["last_name"] if last_name is None else str(last_name or "").strip()[:32]
        conn.execute(
            "UPDATE users SET first_name = ?, last_name = ?, full_name = ? WHERE id = ?",
            (first, last, person_name(first, last), user_id))
        if birth is not None:
            conn.execute("UPDATE users SET birth = ? WHERE id = ?",
                         (norm_birth(birth), user_id))
    elif full_name is not None:
        # старый путь: одно поле без разбивки — оставляем для совместимости
        conn.execute("UPDATE users SET full_name = ? WHERE id = ?",
                     (" ".join(str(full_name).split())[:64], user_id))
    if must_change is not None:
        conn.execute("UPDATE users SET must_change = ? WHERE id = ?",
                     (1 if must_change else 0, user_id))
    conn.commit()


def delete_user(conn, user_id):
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_roots WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM user_deny WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()


def set_roots(conn, user_id, roots):
    conn.execute("DELETE FROM user_roots WHERE user_id = ?", (user_id,))
    for path in roots:
        conn.execute("INSERT OR IGNORE INTO user_roots (user_id, path) VALUES (?,?)",
                     (user_id, path))
    conn.commit()


def add_root(conn, user_id, path):
    conn.execute("INSERT OR IGNORE INTO user_roots (user_id, path) VALUES (?,?)",
                 (user_id, path))
    conn.commit()


def remove_root(conn, user_id, path):
    conn.execute("DELETE FROM user_roots WHERE user_id = ? AND path = ?",
                 (user_id, path))
    conn.commit()


def set_deny(conn, user_id, paths):
    """Исключения внутри корней: «всё, что под public, кроме этих папок»."""
    conn.execute("DELETE FROM user_deny WHERE user_id = ?", (user_id,))
    for path in paths:
        conn.execute("INSERT OR IGNORE INTO user_deny (user_id, path) VALUES (?,?)",
                     (user_id, path))
    conn.commit()


# ------------------------------------------------------------- sessions ---
def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(conn, user_id, remember=False, ua="", ip=""):
    purge_sessions(conn)
    token = secrets.token_urlsafe(32)
    ttl = SESSION_TTL_REMEMBER if remember else SESSION_TTL
    now = time.time()
    conn.execute(
        "INSERT INTO sessions (token, user_id, created, expires, remember, ua, ip,"
        " seen) VALUES (?,?,?,?,?,?,?,?)",
        (_token_hash(token), user_id, now, now + ttl,
         1 if remember else 0, (ua or "")[:200], (ip or "")[:64], now),
    )
    conn.commit()
    return token, ttl


def resolve_session(conn, token):
    if not token:
        return None
    row = conn.execute("SELECT * FROM sessions WHERE token = ?",
                       (_token_hash(token),)).fetchone()
    if not row:
        return None
    if row["expires"] < time.time():
        conn.execute("DELETE FROM sessions WHERE token = ?", (row["token"],))
        conn.commit()
        return None
    return row


SEEN_STEP = 120      # как часто обновлять «последняя активность», секунд
ONLINE_WINDOW = 300  # сколько секунд тишины ещё считаем «подключён»


def touch_session(conn, row, step=SEEN_STEP):
    """Отметить активность сессии. Не чаще раза в step секунд."""
    now = time.time()
    if (row["seen"] or 0) > now - step:
        return
    conn.execute("UPDATE sessions SET seen = ? WHERE token = ?",
                 (now, row["token"]))
    conn.commit()


def online_users(conn, window=ONLINE_WINDOW):
    """Кто сейчас на связи: сессия живёт и была активна не позже window назад."""
    now = time.time()
    rows = conn.execute(
        "SELECT user_id, MAX(MAX(seen, created)) AS last FROM sessions"
        " WHERE expires > ? GROUP BY user_id", (now,)).fetchall()
    return {r["user_id"] for r in rows if (r["last"] or 0) >= now - window}


def delete_session(conn, token):
    if token:
        conn.execute("DELETE FROM sessions WHERE token = ?",
                     (_token_hash(token),))
        conn.commit()


def purge_sessions(conn):
    conn.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
    conn.commit()


# ------------------------------------------------------------- bootstrap ---
def ensure_admin(conn, log=print):
    """Первый запуск: если пользователей нет — создаём админа.

    Пароль берём из ADMIN_PASS, иначе генерируем и печатаем в лог контейнера.
    """
    if count_users(conn):
        return None
    from .config import settings

    username = settings.admin_user
    password = settings.admin_pass
    generated = False
    if not password:
        password = secrets.token_urlsafe(12)
        generated = True
    user = create_user(conn, username, password, is_admin=True)
    if generated:
        log("=" * 68)
        log("  СОЗДАН АДМИНИСТРАТОР")
        log("  логин:  %s" % username)
        log("  пароль: %s" % password)
        log("  Смените пароль после первого входа (/admin).")
        log("=" * 68)
    return user
