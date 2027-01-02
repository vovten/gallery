"""Картинки на выдачу: миниатюры, прокси-копии видео, кадры для поиска.

Здесь всё, что превращает файл из архива в то, что реально уходит клиенту.
Рендер ограничен семафорами: NAS отдаёт 550 МБ памяти, а распакованный кадр
на 12 Мпикс — это ~47 МБ, поэтому «сто плиток сразу» = OOM.
"""

import hashlib
import io
import os
import shutil
import struct
import threading
import time

from . import runtime as rt
from .config import settings
from . import scanner as sc
from .db import db

try:
    from PIL import Image, ImageOps
    from PIL import ImageFile
    ImageFile.LOAD_TRUNCATED_IMAGES = True
    Image.MAX_IMAGE_PIXELS = 400_000_000
    HAVE_PIL = True
except ImportError:  # pragma: no cover
    Image = ImageOps = None

# -------------------------------------------------------------- thumbnails ---
# Нечитаемые файлы: вместо 500 отдаём серую заглушку с кодом 200,
# иначе браузер пишет в консоль ошибку на каждую битую фотографию.
_PLACEHOLDER = [None]


def placeholder(size):
    if _PLACEHOLDER[0] is None:
        try:
            im = Image.new("RGB", (size, size), (235, 235, 238))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=70)
            _PLACEHOLDER[0] = buf.getvalue()
        except Exception:
            return None
    return _PLACEHOLDER[0]


def render_crop(path, box, size):
    """Кроп лица из файла, приведённый к квадрату size×size.

    box — доли 0..1 от ширины/высоты кадра. Берём превью, потому что лицо на
    маленьком тамбе не разобрать, а оригинал декодировать дорого.
    """
    if not rt.HAVE_PIL:
        return None
    full = render(path, rt.PREVIEW_SIZE)
    if full is None:
        return None
    try:
        with Image.open(io.BytesIO(full)) as im:
            W, H = im.size
            x1, y1, x2, y2 = box
            # Чуть расширяем рамку: InsightFace даёт тесный bbox без волос.
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            w, h = (x2 - x1) * 1.7, (y2 - y1) * 1.7
            left = max(0, int((cx - w / 2) * W))
            top = max(0, int((cy - h / 2) * H))
            right = min(W, int((cx + w / 2) * W))
            bottom = min(H, int((cy + h / 2) * H))
            if right - left < 8 or bottom - top < 8:
                return None
            crop = im.crop((left, top, right, bottom)).convert("RGB")
        crop.thumbnail((size, size), Image.LANCZOS)
        square = Image.new("RGB", (size, size), (24, 26, 32))
        square.paste(crop, ((size - crop.width) // 2, (size - crop.height) // 2))
        buf = io.BytesIO()
        square.save(buf, "JPEG", quality=86, optimize=True)
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return None


def poster_cache(path, size, st=None):
    """Путь в дисковом кэше для обложки видео (или None, если файла нет).

    Ключ — путь+mtime+размер: перекодированное видео само получит новую обложку.
    """
    if st is None:
        try:
            st = os.stat(path)
        except OSError:
            return None
    key = hashlib.sha1(("%s|%d|%d|%d" % (path, size, st.st_mtime_ns,
                                        st.st_size)).encode()).hexdigest()
    return os.path.join(rt.CACHE_DIR, str(size), key[:2], key + ".jpg")


def render_poster(path, size, st=None):
    """Кадр-обложка видео через ffmpeg, с тем же дисковым кэшем, что у фото.

    Снимаем кадр на 2-й секунде: на нулевой часто чёрный кадр или логотип.

    Главный трюк — `-skip_frame nokey`: декодируем только ключевые кадры.
    На NAS (Celeron J3355 без AVX2) это разница 8,8 с против 0,82 с на файл
    1080p — без него первая прогрузка сетки с видео длилась бы часами.

    Кэш ключуется путём+mtime+размером, так что перекодированное видео
    само получит новую обложку.
    """
    cached = poster_cache(path, size, st)
    if not cached:
        return None
    if os.path.isfile(cached):
        try:
            with open(cached, "rb") as fh:
                return fh.read()
        except OSError:
            pass
    vf = "scale=%d:%d:force_original_aspect_ratio=decrease" % (size, size)
    tail = ["-frames:v", "1", "-vf", vf, "-threads", "2",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "4", "-"]
    # По убыванию скорости: точный кадр на 2-й секунде, первая же точка
    # (для роликов короче двух секунд), потом обычный точный seek для файлов,
    # которые не понимают -skip_frame.
    attempts = [
        ["-skip_frame", "nokey", "-i", path, "-ss", "2"] + tail,
        ["-skip_frame", "nokey", "-i", path] + tail,
        ["-ss", "2", "-i", path] + tail,
        ["-i", path] + tail,
    ]
    with rt.POSTER_SEM:
        if os.path.isfile(cached):
            try:
                with open(cached, "rb") as fh:
                    return fh.read()
            except OSError:
                pass
        data = None
        for args in attempts:
            cmd = ["ffmpeg", "-v", "error", "-nostdin"] + args
            out = sc.run_timeout(cmd, 60)
            if out and len(out) > 200:
                data = out
                break
        if data is None:
            return None
        try:
            os.makedirs(os.path.dirname(cached), exist_ok=True)
            tmp = cached + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, cached)
        except OSError:
            pass
        return data


POSTER_WARM = settings.poster_warm
WARM = {"running": False, "done": 0, "total": 0}

# ------------------------------------------------------------ прокси-копии ---
# Часть архива снята кодеками, которых в Android нет вообще: старые Canon'ы
# пишут MJPEG (последовательность JPEG-кадров), DivX/Xvid — это MPEG-4 ASP,
# есть MJPEG-мыльницы и WMV. Такой файл не откроет ни один плеер на телефоне,
# сколько ни меняй контейнер. Лечится только перекодированием, поэтому один
# раз делаем H.264-копию в 720p и кладём в кэш. Приложение об этом не знает:
# на запрос файла сервер сам отдаёт копию, и ролик просто играет.
PROXY_DIR = settings.proxy_dir
PROXY_WARM = settings.proxy_warm
# Видеоядро NAS: с ним 4K HEVC декодируется быстрее реального времени,
# без него — в шесть раз медленнее.
HW_DEV = "/dev/dri/renderD128"
PROXY = {"running": False, "done": 0, "fail": 0, "skip": 0, "total": 0}

# Кодеки без аппаратного декодера в Android (и без софтового в ExoPlayer).
PROXY_CODECS = {
    "mjpeg", "mpeg1video", "mpeg2video", "mpeg4", "msmpeg4", "msmpeg4v2",
    "msmpeg4v3", "wmv1", "wmv2", "wmv3", "vc1", "flv1", "h263", "h263p",
    "rv30", "rv40", "theora", "dnxhd", "prores", "cinepak", "indeo3",
}


def proxy_file(path):
    """Путь кэша перекодированной копии для файла."""
    key = hashlib.sha1(path.encode("utf-8", "replace")).hexdigest()
    return os.path.join(PROXY_DIR, key[:2], key + ".mp4")


def proxy_ready(path):
    """Есть ли готовая копия (по ней же решается, что отдавать клиенту)."""
    return os.path.isfile(proxy_file(path))


def needs_proxy(codec, pix):
    """Нужна ли перекодировка: кодек или формат пикселей вне аппаратных."""
    codec = (codec or "").lower()
    pix = (pix or "").lower()
    if codec in PROXY_CODECS:
        return True
    # 10/12-битный H.264 (Hi10P) и 4:2:2/4:4:4 — тоже мимо телефонов
    if codec in ("h264", "hevc") and (
            "10le" in pix or "12le" in pix or "422" in pix or "444" in pix):
        return True
    return False


# Потолок битрейта, который ещё тянет телефон в чужой сети: выше него
# ролик пережимается в лёгкую копию.
PLAY_MAX_MBPS = settings.play_max_mbps


def bitrate_mbps(size, dur):
    """Битрейт ролика в Мбит/с. None — длительность неизвестна."""
    try:
        size = float(size or 0)
        dur = float(dur or 0)
    except (TypeError, ValueError):
        return None
    if size <= 0 or dur <= 0:
        return None
    return size * 8.0 / dur / 1e6


def too_heavy(size, dur):
    """Ролик не пролезет в канал телефона: битрейт выше PLAY_MAX_MBPS."""
    rate = bitrate_mbps(size, dur)
    if rate is None:
        return False
    return rate > PLAY_MAX_MBPS


def heavy_file(path):
    """Тяжёлый ли файл — по размеру и длительности из базы."""
    return heavy_info(path)[0]


def heavy_info(path):
    """(тяжёлый ли, длительность) по записи в базе. Длительность 0 — неизвестна."""
    try:
        with db() as conn:
            row = conn.execute("SELECT size, dur FROM photos WHERE path = ?",
                               (path,)).fetchone()
    except Exception:  # noqa: BLE001
        return False, 0.0
    if not row:
        return False, 0.0
    return too_heavy(row["size"], row["dur"]), float(row["dur"] or 0.0)


def _proxy_sw(path, tmp):
    """Пережатие в 720p одними ядрами процессора."""
    return ["nice", "-n", "19", "ffmpeg", "-nostdin", "-loglevel", "error",
            "-y", "-i", path,
            "-map", "0:v:0", "-map", "0:a:0?",
            # На двух ядрах NAS сильно быстрый режим важнее качества:
            # смысл копии — уложиться в 3 Мбит/с, а не сохранить исходник.
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
            # выше 720p не поднимаем: смысл копии — совместимость, а не 4K
            "-vf", "scale=w=min(1280\\,iw):h=-2",
            "-pix_fmt", "yuv420p",
            # Копию смотрит телефон по Wi-Fi или мобильной сети, а не
            # телевизор: держим битрейт около 3 Мбит/с, иначе она снова
            # не пролезет в канал и запнётся.
            "-maxrate", "3M", "-bufsize", "6M",
            "-c:a", "aac", "-b:a", "128k", "-ac", "2",
            "-movflags", "+faststart", tmp]


def _proxy_hw(path, tmp):
    """То же, но декодирование ролика берёт на себя видеоядро.

    4K HEVC на двух ядрах Celeron декодируется в шесть раз медленнее
    реального времени — программное пережатие длинного ролика занимает
    десятки минут. С VAAPI тот же ролик идёт быстрее реального времени,
    кодирует по-прежнему процессор (аппаратный кодировщик старых ядер
    падает), а кадры возвращаются в память через hwdownload.
    """
    return ["nice", "-n", "19", "ffmpeg", "-nostdin", "-loglevel", "error",
            "-y", "-init_hw_device", "vaapi=va:" + HW_DEV,
            "-hwaccel", "vaapi", "-hwaccel_output_format", "vaapi",
            "-i", path,
            "-map", "0:v:0", "-map", "0:a:0?",
            "-vf", "scale_vaapi=w=min(1280\\,iw):h=-2,hwdownload,format=nv12",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "26",
            "-maxrate", "3M", "-bufsize", "6M",
            "-c:a", "aac", "-b:a", "128k", "-ac", "2",
            "-movflags", "+faststart", tmp]


def make_proxy(path):
    """Перекодировать файл в H.264 720p. True — копия готова."""
    dst = proxy_file(path)
    # расширение важно: по нему ffmpeg выбирает мультиплексор (".part" он не понял)
    tmp = dst + ".part.mp4"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        cmds = []
        # Видеоядро может не поднять декодер под этот кодек (10 бит, VP9) —
        # тогда остаётся второй заход по-старому, одними ядрами.
        if os.path.exists(HW_DEV):
            cmds.append(_proxy_hw(path, tmp))
        cmds.append(_proxy_sw(path, tmp))
        for cmd in cmds:
            try:
                sc.run_timeout(cmd, 7200)
            except Exception as exc:  # noqa: BLE001
                print("прокси: %s не вышло (%s)" % (cmd[cmd.index("-i") - 1], exc),
                      flush=True)
                _rm(tmp)
                continue
            if os.path.isfile(tmp) and os.path.getsize(tmp) >= 1024:
                os.replace(tmp, dst)
                return True
            _rm(tmp)
        return False
    except Exception as exc:  # noqa: BLE001
        print("прокси: ошибка на %s (%s)" % (path, exc), flush=True)
        _rm(tmp)
        return False


def _rm(path):
    try:
        os.unlink(path)
    except OSError:
        pass


# ------------------------------------------------------ быстрый старт видео ---
# ExoPlayer (как и любой прогрессивный HTTP-плеер) читает MP4 по порядку и не
# может начать воспроизведение, пока не найдёт атом moov — оглавление с
# индексами кадров. Камера Android пишет его в конец файла, поэтому ролик
# играет только после того, как скачался целиком: сотня мегабайт по Wi-Fi — это
# десятки секунд пустого экрана. Копия с moov в начале (faststart) снимает
# проблему: первые секунды приходят по Range-запросу сразу, остальное качается
# по ходу. Кадры не перекодируются, меняется только порядок атомов.
FAST_DIR = os.path.join(settings.cache_dir, "faststart")
FAST_LOCK = threading.Lock()
FAST_EXTS = (".mp4", ".m4v", ".mov")
# Копия весит столько же, сколько оригинал, и лежит на том же диске, что архив.
FAST_MAX = settings.faststart_max_mb * 1024 * 1024


def fast_file(path):
    """Путь кэша копии с moov в начале."""
    key = hashlib.sha1(path.encode("utf-8", "replace")).hexdigest()
    return os.path.join(FAST_DIR, key[:2], key + ".mp4")


def moov_first(path):
    """Оглавление раньше данных? False — файл играет только целиком."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            pos = 0
            for _ in range(24):
                fh.seek(pos)
                head = fh.read(8)
                if len(head) < 8:
                    return True
                n, kind = struct.unpack(">I4s", head)
                if n == 1:
                    n = struct.unpack(">Q", fh.read(8))[0]
                elif n == 0:
                    n = size - pos
                if kind == b"moov":
                    return True
                if kind == b"mdat":
                    return False
                if n < 8:
                    return True
                pos += n
        return True
    except (OSError, struct.error):
        return True


def needs_fast(path):
    """Нужна ли копия: mp4-семейство с оглавлением после данных."""
    if os.path.splitext(path)[1].lower() not in FAST_EXTS:
        return False
    try:
        size = os.path.getsize(path)
    except OSError:
        return False
    if size <= 0 or size > FAST_MAX:
        return False
    return not moov_first(path)


def make_fast(path):
    """Собрать копию с moov в начале. True — копия готова."""
    dst = fast_file(path)
    tmp = dst + ".part.mp4"
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        cmd = ["nice", "-n", "19", "ffmpeg", "-nostdin", "-loglevel", "error",
               "-y", "-i", path,
               # только перестановка атомов: ни один кадр не декодируется
               "-map", "0", "-c", "copy", "-movflags", "+faststart", tmp]
        sc.run_timeout(cmd, 3600)
        if not os.path.isfile(tmp) or os.path.getsize(tmp) < 1024:
            _rm(tmp)
            return False
        os.replace(tmp, dst)
        return True
    except Exception as exc:  # noqa: BLE001
        print("faststart: ошибка на %s (%s)" % (path, exc), flush=True)
        _rm(tmp)
        return False


def fast_copy(path):
    """Копия с moov в начале, если она нужна и собралась. Иначе None."""
    if not needs_fast(path):
        return None
    dst = fast_file(path)
    if os.path.isfile(dst):
        return dst
    # Второй запрос ждёт первый: два ffmpeg на один файл читают его дважды
    # и пишут один и тот же .part.
    with FAST_LOCK:
        if os.path.isfile(dst):
            return dst
        if not make_fast(path):
            return None
    return dst


# ------------------------------------------- перекодировка по запросу клиента ---
# Бывает, что кодек телефону по силам, а конкретный файл — нет: 4K на 50 Мбит/с
# не тянет ни декодер, ни Wi-Fi, и ExoPlayer падает. Раньше надпись «сервер
# готовит копию» была враньём: копию никто не готовил, и «Повторить» не могло
# ничего изменить. Теперь клиент сам просит перекодировать файл, а мы честно
# говорим, что сервер его перекодирует.
FIX = {}
FIX_LOCK = threading.Lock()
# Один ffmpeg на всю машину: на J3355 два одновременных 4K-декода роняют
# и галерею, и сам ffmpeg. Остальные запросы ждут в очереди и честно
# показывают «перекодирую» — их время придёт.
FIX_SEM = threading.Semaphore(1)


def video_fix_state(path):
    """done — копия есть, running — делается, fail — не вышло, none — не начинали."""
    if proxy_ready(path):
        return "done"
    with FIX_LOCK:
        return FIX.get(path, "none")


def video_fix_start(path):
    """Поставить файл в перекодировку. Повторный вызов не плодит потоки."""
    if proxy_ready(path):
        return "done"
    with FIX_LOCK:
        if FIX.get(path) == "running":
            return "running"
        FIX[path] = "running"

    def work():
        with FIX_SEM:
            ok = make_proxy(path)
        with FIX_LOCK:
            FIX[path] = "done" if ok else "fail"
        try:
            with db() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO proxy(path, state, ts, codec)"
                    " VALUES (?,?,?,?)",
                    (path, "done" if ok else "fail", time.time(), "on-demand"))
                conn.commit()
        except Exception:  # noqa: BLE001
            pass
        print("прокси: по запросу %s — %s"
              % (os.path.basename(path), "готов" if ok else "ошибка"), flush=True)

    threading.Thread(target=work, daemon=True).start()
    return "running"


# Клиент, открывший тяжёлый ролик, получает оригинал и встаёт насмерть: канал
# занят целиком, буфер не набирается, «крутилка» висит до бесконечности. Короткий
# ролик мы успеваем перекодировать, пока клиент ждёт первый кадр, — и тогда первый
# же запрос уходит уже лёгкой копией.
# Ждём не дольше семи секунд: клиент бросает запрос по таймауту чтения, и
# ответ, который придёт позже, до плеера уже не дойдёт.
FIX_WAIT_MAX = 7.0
# Сколько живых запросов ждут копию прямо сейчас. Фоновой грелке это важно: её
# пережатие занимает единственный семафор, и запрос человека стоял бы в очереди
# за десятком роликов, которые никто не просил.
HOT = {"n": 0}


def fix_wait_seconds(dur):
    """Сколько ждать лёгкую копию: короткий ролик пережимается быстрее, чем играет."""
    if not dur or dur <= 0 or dur > 120:
        # Минутный 4K на двух ядрах пережимается минутами — ждать бессмысленно,
        # такой ролик отдаём как есть, копия доедет в фоне.
        return 0.0
    # Пережатие 720p на NAS идёт примерно вдвое быстрее реального времени, плюс
    # полторы секунды на запуск ffmpeg и запись файла.
    estimate = 1.5 + dur * 0.6
    if estimate > FIX_WAIT_MAX:
        # Заведомо не успеет: ждать семь секунд впустую — значит задерживать
        # первый кадр на пустом месте. Пережатие запускаем и отдаём оригинал.
        return 0.5
    return estimate


def video_fix_wait(path, limit):
    """Ждать готовой копии не дольше limit секунд. True — копия есть."""
    if proxy_ready(path):
        return True
    if limit <= 0:
        return False
    with FIX_LOCK:
        HOT["n"] += 1
    try:
        video_fix_start(path)
        # Ждём именно файл, а не поток: пережатие идёт под общим семафором, и
        # «running» может значить, что ролик ещё стоит в очереди за чужим.
        deadline = time.time() + limit
        while time.time() < deadline:
            if proxy_ready(path):
                return True
            with FIX_LOCK:
                if FIX.get(path) == "fail":
                    return False
            time.sleep(0.25)
        return proxy_ready(path)
    finally:
        with FIX_LOCK:
            HOT["n"] -= 1


LIGHT = {"running": False, "done": 0, "fail": 0, "total": 0}


def warm_light():
    """Фон: лёгкие копии для свежих тяжёлых роликов.

    Телефон смотрит галерею через мобильную сеть или слабый Wi-Fi: 4K на
    50 Мбит/с туда не пролезает ни при каком буфере, ролик вечно догоняет
    сам себя. Копию готовим заранее, до просмотра: иначе первый просмотр
    всё равно дёргается, а пережатие длинного 4K идёт минутами.
    """
    if settings.light_warm <= 0:
        return
    LIGHT["running"] = True
    try:
        # Скан, обложки и кадры — вперёд: ffmpeg на NAS один. Но ждём не
        # вечно: очередь кадров может идти часами, а лёгкие копии нужны раньше.
        time.sleep(20)
        for _ in range(40):
            if not (rt.SCAN["running"] or FRAMES["running"] or PROXY["running"]):
                break
            time.sleep(15)
        with db() as conn:
            rows = conn.execute(
                "SELECT path, size, dur FROM photos WHERE kind = 'video'"
                " ORDER BY taken DESC LIMIT ?",
                (max(settings.light_warm * 6, 120),)).fetchall()
        todo = [r["path"] for r in rows
                if too_heavy(r["size"], r["dur"]) and not proxy_ready(r["path"])]
        todo = todo[: settings.light_warm]
        LIGHT["total"] = len(todo)
        if todo:
            print("лёгкие копии: нужно %d" % len(todo), flush=True)
        for i, path in enumerate(todo, 1):
            if not os.path.isfile(path) or proxy_ready(path):
                continue
            # Живой запрос важнее фона: пока кто-то ждёт копию, грелку не пускаем,
            # иначе его ролик встанет в очередь за всем списком.
            for _ in range(120):
                with FIX_LOCK:
                    if HOT["n"] == 0:
                        break
                time.sleep(0.5)
            with FIX_SEM:
                ok = make_proxy(path)
            if ok:
                LIGHT["done"] += 1
            else:
                LIGHT["fail"] += 1
            print("лёгкие копии: %d/%d %s — %s"
                  % (i, len(todo), os.path.basename(path),
                     "готово" if ok else "ошибка"), flush=True)
            # Между файлами — пауза: галерея должна оставаться отзывчивой.
            time.sleep(3)
    except Exception as exc:  # pragma: no cover
        print("лёгкие копии: остановлено (%s)" % exc, flush=True)
    finally:
        LIGHT["running"] = False
        print("лёгкие копии: готово %d, ошибок %d"
              % (LIGHT["done"], LIGHT["fail"]), flush=True)


def warm_proxies():
    """Один проход: найти несовместимые ролики и сделать им копии.

    Работает по одному файлу, с nice 19, и только когда скан и кадры уже
    закончили: ffmpeg на J3355 один, и три задачи одновременно его душат.
    Результат пишется в таблицу proxy, поэтому перезапуск продолжает с места.
    """
    PROXY["running"] = True
    try:
        time.sleep(5)
        while rt.SCAN["running"] or FRAMES["running"]:
            time.sleep(10)
        with db() as conn:
            rows = conn.execute(
                "SELECT p.path AS path FROM photos p"
                " LEFT JOIN proxy x ON x.path = p.path"
                " WHERE p.kind = 'video' AND x.path IS NULL").fetchall()
        todo = [r["path"] for r in rows]
        PROXY["total"] = len(todo)
        if todo:
            print("прокси: проверить %d роликов" % len(todo), flush=True)
        for _i, path in enumerate(todo, 1):
            state, codec = "skip", ""
            if not os.path.isfile(path):
                state = "gone"
            else:
                data = sc.ffprobe_json(path, ["-select_streams", "v:0",
                                           "-show_entries",
                                           "stream=codec_name,pix_fmt"])
                stream = None
                if data and not data.get("err"):
                    streams = data.get("streams") or []
                    stream = streams[0] if streams else None
                if stream:
                    codec = stream.get("codec_name") or ""
                    if needs_proxy(codec, stream.get("pix_fmt")):
                        state = "done" if make_proxy(path) else "fail"
            with db() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO proxy(path, state, ts, codec)"
                    " VALUES (?,?,?,?)", (path, state, time.time(), codec))
                conn.commit()
            if state == "done":
                PROXY["done"] += 1
            elif state == "fail":
                PROXY["fail"] += 1
            else:
                PROXY["skip"] += 1
            if state == "done":
                print("прокси: готов %s" % os.path.basename(path), flush=True)
    except Exception as exc:  # pragma: no cover
        print("прокси: остановлено (%s)" % exc, flush=True)
    finally:
        PROXY["running"] = False
        print("прокси: готово %d, ошибок %d, не требует %d"
              % (PROXY["done"], PROXY["fail"], PROXY["skip"]), flush=True)


def warm_posters():
    """Фоновая подготовка обложек видео (по одной, чтобы не грузить NAS).

    Без этого первая прогрузка сетки с 4000 роликов тянула бы ffmpeg на
    каждую плитку в момент просмотра: 0,8–3 с на кадр даже с -skip_frame nokey.
    Заранее греем только размер сетки (400 px); крупные обложки для лайтбокса
    делаются по требованию — их запрашивают единицы плиток.
    """
    WARM["running"] = True
    try:
        # Скан сам ест CPU и диск — подождём, пока он закончит.
        time.sleep(5)
        while rt.SCAN["running"]:
            time.sleep(5)
        # Кадры для смыслового поиска важнее: один ffmpeg на этой машине
        # упирается в CPU, и две грелки одновременно только мешают друг другу.
        while FRAMES["running"]:
            time.sleep(15)
        with db() as conn:
            rows = conn.execute("SELECT path FROM photos WHERE kind = 'video'")
            paths = [r["path"] for r in rows]
        todo = []
        sizes = [rt.THUMB_SIZE, rt.TV_THUMB_SIZE]
        for p in paths:
            need = []
            for s in sizes:
                c = poster_cache(p, s)
                if c and not os.path.isfile(c):
                    need.append(s)
            if need:
                todo.append((p, need))
        WARM.update(total=len(todo), done=0)
        if todo:
            print("обложки: нужно подготовить %d" % len(todo), flush=True)
        for i, item in enumerate(todo, 1):
            p, need = item
            if not os.path.isfile(p):
                continue
            for s in need:
                render_poster(p, s)
            WARM["done"] = i
            if i % 100 == 0:
                print("обложки: %d/%d" % (i, len(todo)), flush=True)
    except Exception as exc:  # pragma: no cover
        print("обложки: остановлено (%s)" % exc, flush=True)
    finally:
        WARM["running"] = False
        print("обложки: готово %d" % WARM["done"], flush=True)


# ------------------------------------------------------- кадры для смысла ---
# Семантический поиск по видео: SigLIP не умеет видео, поэтому индексируем
# несколько кадров-«ключей» из каждого ролика. Кадры делает ffmpeg здесь, на
# NAS (на PC его нет, а тянуть 258 ГБ видео на PC — безумие), а забирает их
# индексатор на PC прямо из этого кэша по SSH.
FRAME_WARM = settings.frame_warm
FRAME_N = settings.frame_count
FRAME_SIZE = settings.frame_size
FRAME_DIR = os.path.join(rt.CACHE_DIR, "frames")
FRAME_SEM = threading.BoundedSemaphore(1)
# Кадры — фоновая задача: на NAS всего два ядра, и без nice ffmpeg съедает
# их целиком. Тогда HTTP-запросы галереи (в том числе health-чек сервиса
# смыслового поиска с таймаутом 2 с) начинают отваливаться по времени.
NICE = ["nice", "-n", "19"] if shutil.which("nice") else []
FRAMES = {"running": False, "done": 0, "total": 0, "failed": 0, "ts": 0.0}


def frame_file(pid, idx):
    """Кадр номер idx ролика pid. Имя по id, а не по хэшу: индексатору на PC
    нужно найти кадры по photo_id, которое он знает из gallery.db."""
    return os.path.join(FRAME_DIR, str(int(pid)), "%d.jpg" % idx)


def frame_marker(pid):
    """Пустой файл-метка: кадры снять не удалось, повторять не надо."""
    return os.path.join(FRAME_DIR, str(int(pid)), ".none")


def frame_times(dur):
    """Метки времени для кадров: 15%, 50%, 85% длительности.

    Края пропускаем намеренно — в начале часто чёрный кадр или логотип,
    в конце — затемнение.
    """
    try:
        dur = float(dur or 0)
    except (TypeError, ValueError):
        dur = 0.0
    if dur <= 0:
        return [2.0]
    if dur <= 4:
        return [max(0.0, dur / 2.0)]
    out = []
    for i in range(FRAME_N):
        frac = 0.5 if FRAME_N == 1 else 0.15 + 0.7 * (i / (FRAME_N - 1))
        out.append(round(min(max(dur * frac, 0.3), dur - 0.3), 2))
    return out


def grab_frame(path, t):
    """Один кадр на секунде t. Тот же приём, что у обложек: -skip_frame nokey,
    иначе на J3355 один кадр 4K считается десятками секунд."""
    vf = "scale=%d:%d:force_original_aspect_ratio=decrease" % (FRAME_SIZE, FRAME_SIZE)
    tail = ["-frames:v", "1", "-vf", vf, "-threads", "1",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "5", "-"]
    # Замер на 4K-ролике (3840x2160, 3 мин): -ss ДО -i + -skip_frame nokey —
    # 3,2 с; -ss после -i (как у обложек) — 22,5 с. Разница в том, что входной
    # seek прыгает по индексу контейнера сразу к нужному ключевому кадру, а не
    # декодирует все ключевые кадры от начала файла.
    attempts = [
        ["-skip_frame", "nokey", "-ss", str(t), "-i", path] + tail,
        ["-ss", str(t), "-i", path] + tail,
        ["-skip_frame", "nokey", "-i", path] + tail,
    ]
    for args in attempts:
        out = sc.run_timeout(NICE + ["ffmpeg", "-v", "error", "-nostdin"] + args, 45)
        if out and len(out) > 200:
            return out
    return None


def make_frames(pid, path, dur):
    """Снять все кадры одного ролика. Возвращает, сколько получилось."""
    got = 0
    for idx, t in enumerate(frame_times(dur)):
        dst = frame_file(pid, idx)
        if os.path.isfile(dst):
            got += 1
            continue
        with FRAME_SEM:
            data = grab_frame(path, t)
        if not data:
            continue
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            tmp = dst + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, dst)
            got += 1
        except OSError:
            return got
    if got == 0:
        # Битый ролик: ставим метку, чтобы не долбить его при каждом запуске.
        try:
            os.makedirs(os.path.dirname(frame_marker(pid)), exist_ok=True)
            with open(frame_marker(pid), "w"):
                pass
        except OSError:
            pass
    return got


def warm_frames():
    """Фон: кадры для всех роликов (по одному ffmpeg за раз).

    Обложки специально не ждём: кадры нужны смысловому поиску, а обложка
    и так отрисуется по требованию при первом показе плитки.
    """
    FRAMES["running"] = True
    try:
        time.sleep(10)
        while rt.SCAN["running"]:
            time.sleep(5)
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, dur FROM photos WHERE kind = 'video'").fetchall()
        todo = [(r["id"], r["path"], r["dur"]) for r in rows
                if not os.path.isfile(frame_file(r["id"], 0))
                and not os.path.isfile(frame_marker(r["id"]))]
        FRAMES.update(total=len(todo), done=0)
        if todo:
            print("кадры: нужно снять у %d роликов" % len(todo), flush=True)
        for i, (pid, path, dur) in enumerate(todo, 1):
            if os.path.isfile(path):
                if make_frames(pid, path, dur) == 0:
                    FRAMES["failed"] += 1
            FRAMES["done"] = i
            if i % 50 == 0:
                print("кадры: %d/%d, без кадров %d" % (i, len(todo),
                                                       FRAMES["failed"]), flush=True)
    except Exception as exc:  # pragma: no cover
        print("кадры: остановлено (%s)" % exc, flush=True)
    finally:
        FRAMES["running"] = False
        FRAMES["ts"] = time.time()
        print("кадры: готово %d из %d" % (FRAMES["done"], FRAMES["total"]),
              flush=True)


def render(path, size):
    try:
        st = os.stat(path)
    except OSError:
        return None
    if sc.is_video(path):
        return render_poster(path, size, st)
    key = hashlib.sha1(("%s|%d|%d|%d" % (path, size, st.st_mtime_ns,
                                        st.st_size)).encode()).hexdigest()
    cached = os.path.join(rt.CACHE_DIR, str(size), key[:2], key + ".jpg")
    if os.path.isfile(cached):
        try:
            with open(cached, "rb") as fh:
                return fh.read()
        except OSError:
            pass
    if not rt.HAVE_PIL:
        return None
    # Не больше 3 рендеров одновременно — иначе OOM на слабой машине.
    with rt.RENDER_SEM:
        # Пока ждали очередь, файл мог отрендерить соседний поток.
        if os.path.isfile(cached):
            try:
                with open(cached, "rb") as fh:
                    return fh.read()
            except OSError:
                pass
        try:
            os.makedirs(os.path.dirname(cached), exist_ok=True)
            with Image.open(path) as im:
                # JPEG-декодер умеет отдавать сразу уменьшенную картинку.
                # Просим ровно size, а не size*2: DCT-декодер отдаёт 1/2, 1/4
                # или 1/8 кадра, значит мы получаем кадр в 1–2 раза больше
                # целевого и всё равно дожимаем LANCZOS. Замер на 24 тысячах
                # фото: 1 506 → 489 мс на кадр при PSNR 51–65 дБ (разницы
                # не видно). Память тоже меньше — важно при 1,8 ГБ на NAS.
                try:
                    im.draft("RGB", (size, size))
                except Exception:
                    pass
                im = ImageOps.exif_transpose(im)
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGB")
                im.thumbnail((size, size), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=82, optimize=True)
            data = buf.getvalue()
        except Exception:
            return None
        try:
            tmp = cached + ".%d.tmp" % os.getpid()
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, cached)
        except OSError:
            pass
        return data
