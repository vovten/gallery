"""Строковая нормализация и разбор мелочей: пути, имена файлов, даты."""

import os
import re

from . import runtime as rt

# ------------------------------------------------------------------ helpers ---
def safe_path(path):
    try:
        real = os.path.realpath(path)
    except OSError:
        return None
    for root in rt.ROOTS:
        rroot = os.path.realpath(root)
        if real == rroot or real.startswith(rroot + os.sep):
            return real
    return None


def like_prefix(value):
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def fold(value):
    """Регистронезависимая форма для сравнения имён.

    Встроенный LIKE в SQLite понимает регистр только для латиницы: «вова»
    не найдёт «ВОВА.JPG». Поэтому нормализуем обе стороны сами. Оставляем
    только буквы и цифры — так «ова» находится и в «Вова.jpg», и в
    «IMG_2020_ВОВА.JPG», где мешают подчёркивания.
    """
    return "".join(ch for ch in str(value or "").lower() if ch.isalnum())


def fold2(value):
    """Как fold(), но «ё» считается «е».

    Люди пишут и «тёща», и «теща», и «Серёжа», и «Сережа». Для имён и ролей
    это одно и то же слово, поэтому ключи сравнения приводим к «е».
    Для имён файлов fold() не трогаем: name_fold в базе уже посчитан старым
    правилом, и менять его на ходу — значит потерять половину совпадений.
    """
    return fold(value).replace("ё", "е")


def notes_match_sql(text):
    """Условие «в заметке есть все слова запроса» + параметры.

    Нужно отдельно от LIKE по name_fold: заметки — свободный текст, там есть
    пробелы, падежи и «ё». Поэтому слова режем сами, слова короче трёх букв
    игнорируем (предлоги «на», «в» только шумят), а для длинных слов пробуем
    основу без последней буквы: «даче» находит «дача», «елке» — «ёлка»
    (fold2 уже свёл ё к е). Возвращает (sql, params) или (None, []).
    """
    words = [fold2(w) for w in re.split(r"[^0-9A-Za-z\u0410-\u044f\u0401\u0451]+",
                                        str(text or "")) if w]
    words = [w for w in words if len(w) >= 3]
    if not words:
        return None, []
    parts, params = [], []
    for w in words:
        opts = ["%" + like_prefix(w) + "%"]
        if len(w) >= 5:
            opts.append("%" + like_prefix(w[:-1]) + "%")
        parts.append("(" + " OR ".join(
            ["text_fold LIKE ? ESCAPE '\\'"] * len(opts)) + ")")
        params.extend(opts)
    sql = ("id IN (SELECT photo_id FROM photo_notes WHERE "
           + " AND ".join(parts) + ")")
    return sql, params


def parse_birth(raw):
    """Дата рождения → ISO. Год можно не указывать: «14.05» → «--05-14».

    Принимаем «14.05.1962», «14.05», «14/05/1962», «1962-05-14».
    Возвращает None, если разобрать не удалось.
    """
    txt = " ".join(str(raw or "").split())
    if not txt:
        return ""
    txt = txt.replace("/", ".").replace(",", ".")
    parts = [p for p in txt.split(".") if p]
    day = month = year = None
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        if len(parts[0]) == 4:          # 1962.05.14
            year, month, day = parts
        else:                            # 14.05.1962
            day, month, year = parts
    elif len(parts) == 2 and all(p.isdigit() for p in parts):
        day, month = parts
    elif "-" in txt:                     # 1962-05-14 или 05-14
        seg = txt.split("-")
        if len(seg) == 3 and all(p.isdigit() for p in seg):
            year, month, day = seg
        elif len(seg) == 2 and all(p.isdigit() for p in seg):
            month, day = seg
        else:
            return None
    else:
        return None
    if day is None or month is None:
        return None
    try:
        d, m = int(day), int(month)
    except ValueError:
        return None
    if not (1 <= d <= 31 and 1 <= m <= 12):
        return None
    if year is not None:
        y = int(year)
        if not (1850 <= y <= 2100):
            return None
        return "%04d-%02d-%02d" % (y, m, d)
    return "--%02d-%02d" % (m, d)


def human_size(num):
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return ("%.0f %s" % (num, unit)) if unit == "B" else ("%.1f %s" % (num, unit))
        num /= 1024.0
    return str(num)


def dir_size(path):
    total = 0
    for dirpath, _dirnames, filenames in os.walk(path):
        for fn in filenames:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    return total
