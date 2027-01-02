"""География: ближайший город по координатам.

Города берём из файла-справочника (`CITIES_FILE`), а не из базы: справочник
меняется раз в год и не должен ездить в бэкапе вместе с фотографиями.
Координаты округляем до километра — точнее для подписи «Омск» не нужно.
"""

import io
import math

from .config import settings
from .textutil import fold2

# ------------------------------------------------------------------ место съёмки
# Справочник городов (geonames cities15000, имена по-русски) лежит в /data.
# Обратного геокодера в интернете не спрашиваем: один раз загрузили в память
# и ищем ближайший город по сетке 1°. Файла нет — фича тихо выключается.
CITIES_FILE = settings.cities_file
CITY_MAX_KM = 30.0        # дальше города не называем, только координаты
CITY_SPRAWL_KM = 60.0      # пригород миллионника: Омск в 41 км от центра — Омск
CITY_MID_KM = 45.0         # город от 50 тыс. — пригороды чуть шире обычного
CITY_BIG = 50000          # крупный город перебивает ближний посёлок
CITY_BIG_BONUS = 8.0      # …если он не дальше чем на столько км

_CITIES = None


def _dist_km(lat1, lon1, lat2, lon2):
    """Расстояние по большому кругу — для «какой город ближе» хватает."""
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(dlon / 2) ** 2)
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(a)))


def cities():
    """(список (широта, долгота, имя, население), сетка 1° → индексы)."""
    global _CITIES
    if _CITIES is not None:
        return _CITIES
    arr, grid = [], {}
    try:
        with io.open(CITIES_FILE, encoding="utf-8") as fh:
            for line in fh:
                f = line.rstrip("\n").split("\t")
                if len(f) < 5:
                    continue
                try:
                    la, lo = float(f[1]), float(f[2])
                    pop = int(f[4] or 0)
                except ValueError:
                    continue
                idx = len(arr)
                arr.append((la, lo, f[0], pop))
                grid.setdefault((int(math.floor(la)), int(math.floor(lo))),
                                []).append(idx)
        print("cities: %d из %s" % (len(arr), CITIES_FILE), flush=True)
    except OSError as exc:
        print("cities: нет справочника (%s)" % exc, flush=True)
    _CITIES = (arr, grid)
    return _CITIES


def city_radius(pop):
    """Докуда город ещё «этот город»: у миллионника пригороды далеко."""
    if pop >= 500000:
        return CITY_SPRAWL_KM
    if pop >= CITY_BIG:
        return CITY_MID_KM
    return CITY_MAX_KM


def nearest_city(lat, lon, max_km=CITY_MAX_KM):
    """Название ближайшего города или пустая строка, если вокруг пусто."""
    if lat is None or lon is None:
        return ""
    arr, grid = cities()
    if not arr:
        return ""
    key = (int(math.floor(lat)), int(math.floor(lon)))
    best = None
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for idx in grid.get((key[0] + dy, key[1] + dx), ()):
                la, lo, name, pop = arr[idx]
                d = _dist_km(lat, lon, la, lo)
                if d > max_km and d > city_radius(pop):
                    continue
                # Крупный город чуть в стороне важнее деревни под ногами:
                # снимок в пригороде Омска должен называться Омском.
                score = d - (CITY_BIG_BONUS if pop >= CITY_BIG else 0.0)
                if best is None or score < best[0]:
                    best = (score, name)
    return best[1] if best else ""


_CITY_POP = None


def city_population(name):
    """Население города по справочнику; 0 — если это не город (район, село).

    Нужен, чтобы поездку по Питеру и пригородам подписать «Санкт-Петербург»,
    а не «Адмиралтейский»: обратный геокодер иногда отдаёт район.
    """
    global _CITY_POP
    if _CITY_POP is None:
        _CITY_POP = {}
        arr, _grid = cities()
        for _la, _lo, nm, pop in arr:
            _CITY_POP.setdefault(fold2(nm), pop)
    return _CITY_POP.get(fold2(name or ""), 0)


def _exif_gps(ex):
    """GPS из EXIF. Возвращает (широта, долгота) или (None, None).

    Внимание: числа приходят в градусах-минутах-секундах и с буквой полушария
    отдельно (S/W — минус). Ноль-ноль тоже считаем «нет координат»: так пишут
    телефоны, у которых геометка включена, но спутники не поймались.
    """
    try:
        raw = ex.get_ifd(0x8825) if hasattr(ex, "get_ifd") else None
        if not raw:
            return None, None

        def dms(v):
            try:
                d, m, sec = v
                return float(d) + float(m) / 60.0 + float(sec) / 3600.0
            except (TypeError, ValueError):
                return None

        lat, lon = dms(raw.get(2)), dms(raw.get(4))
        if lat is None or lon is None:
            return None, None
        if str(raw.get(1, "N")).upper().startswith("S"):
            lat = -lat
        if str(raw.get(3, "E")).upper().startswith("W"):
            lon = -lon
        if abs(lat) < 0.01 and abs(lon) < 0.01:
            return None, None
        return round(lat, 6), round(lon, 6)
    except Exception:
        return None, None
