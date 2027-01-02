#!/usr/bin/env python3
"""Бэкфилл семантического индекса галереи.

Этапы:
  fetch  — скачать оригиналы с NAS (SFTP, 4 потока), отрендерить 1600 и 400, удалить оригинал
  faces  — InsightFace по 1600px
  vec    — SigLIP 2 по 400px -> sqlite-vec

Все этапы идемпотентны: прогресс в semantic.db, повторный запуск продолжает с места.
"""
import argparse
import hashlib
import json
import os
import queue
import sqlite3
import sys
import threading
import time
import traceback

CODE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
DB = os.path.join(BASE, "semantic.db")
R1600 = os.path.join(BASE, "renders/1600")
R400 = os.path.join(BASE, "renders/400")
TMP = os.path.join(BASE, "tmp")
NAS = ("192.168.1.51", 9333, "ananas", "MolotAn23")

# контейнерный префикс -> хостовый путь на NAS
ROOT_MAP = {
    "/photos/user": "/Volume1/User",
    "/photos/public": "/Volume1/public_photo_video",
    "/photos/media": "/Volume1/Media/photo",
}

# список фото заберём с NAS один раз и положим локально
PHOTOS_JSON = os.path.join(BASE, "photos_index.json")


try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HAVE_HEIF = True
except Exception:
    HAVE_HEIF = False

# По умолчанию Pillow рубит всё выше ~179 Мпикс (DecompressionBombError).
# В архиве есть панорамы на 200 Мпикс — без этого они попадали в «битые».
from PIL import Image as _PILImage
_PILImage.MAX_IMAGE_PIXELS = 400_000_000


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def db():
    conn = sqlite3.connect(DB, timeout=60)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS face_done(
            photo_id INTEGER PRIMARY KEY, n_faces INTEGER, ts REAL)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS vec_done(
            photo_id INTEGER PRIMARY KEY, ts REAL)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS faces(
            id INTEGER PRIMARY KEY AUTOINCREMENT, photo_id INTEGER,
            x1 REAL, y1 REAL, x2 REAL, y2 REAL, score REAL, emb BLOB)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_faces_photo ON faces(photo_id)")
    conn.execute("CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)")
    conn.commit()
    return conn


# ---------------------------------------------------------------- fetch ----

def sftp_host_path(container_path):
    for pref, host in ROOT_MAP.items():
        if container_path.startswith(pref):
            return host + container_path[len(pref):]
    return None


# SSH-exec, не SFTP: sftp-сервер на 9333 НЕ показывает /Volume1/User
# (17050 из 24792 фото), а exec-cat читает всё. 6 потоков дают 11.3 МБ/с.
SSH = ("192.168.1.51", 9222, "ananas", "MolotAn23")
CHANNEL_TIMEOUT = 60  # сек на чтение одного файла; больше — считаем канал мёртвым


def _connect():
    """Транспорт с keepalive. Без keepalive NAS рвёт простаивающие сессии молча.

    NAS отбивает частые переподключения (AuthenticationException), поэтому
    пробуем несколько раз с нарастающей паузой.
    """
    import paramiko
    last = None
    for attempt in range(6):
        try:
            t = paramiko.Transport(SSH[:2])
            t.connect(username=SSH[2], password=SSH[3])
            t.set_keepalive(15)
            t.sock.settimeout(CHANNEL_TIMEOUT)
            return t
        except Exception as e:
            last = e
            try:
                t.close()
            except Exception:
                pass
            time.sleep(min(2 ** attempt, 20))
    raise last


def _fetch_one(t, hpath, part):
    """Один файл. Возвращает число байт. Бросает при любой проблеме."""
    ch = t.open_session()
    try:
        ch.settimeout(CHANNEL_TIMEOUT)
        ch.exec_command("cat '%s'" % hpath)
        n = 0
        f = ch.makefile("rb")
        with open(part, "wb") as out:
            while True:
                b = f.read(1 << 20)
                if not b:
                    break
                out.write(b)
                n += len(b)
        rc = ch.recv_exit_status()
        if rc != 0 or n == 0:
            raise IOError("rc=%s bytes=%s" % (rc, n))
        return n
    finally:
        try:
            ch.close()
        except Exception:
            pass


def downloader(q, outdir, stats, stop, lock):
    """Качалка с переподключением.

    Грабля 18:40: шесть каналов разом повисли в poll — NAS молча закрыл сессии,
    а у сокета не было таймаута, и чтение висело вечно (6 потоков в poll, файлы
    .part не растут). Лечится keepalive + settimeout + переподключением.
    """
    t = None
    while not stop.is_set():
        try:
            pid, cpath, size = q.get(timeout=5)
        except queue.Empty:
            break
        hpath = sftp_host_path(cpath)
        if not hpath:
            with lock:
                stats["skip"] += 1
            continue
        dest = os.path.join(outdir, "%d.bin" % pid)
        part = dest + ".part"
        for attempt in (1, 2, 3):
            try:
                if t is None or not t.is_active():
                    t = _connect()
                n = _fetch_one(t, hpath, part)
                os.replace(part, dest)
                with lock:
                    stats["bytes"] += n
                    stats["ok"] += 1
                break
            except Exception as e:
                # канал/транспорт мог умереть — пересоздаём и пробуем ещё раз
                try:
                    t.close()
                except Exception:
                    pass
                try:
                    t = _connect()
                except Exception:
                    time.sleep(2 * attempt)
                if attempt == 3:
                    with lock:
                        stats["fail"] += 1
                    log("dl fail", pid, type(e).__name__, str(e)[:80])
                    for p_ in (part, dest):
                        try:
                            os.unlink(p_)
                        except OSError:
                            pass
    if t is not None:
        try:
            t.close()
        except Exception:
            pass


def render_bytes(src, size):
    """Ресайз в JPEG. Свой, без кэша: app.render() писал бы 6.5 ГБ в tmpcache."""
    from PIL import Image, ImageOps
    import io
    with Image.open(src) as im:
        try:
            im.draft("RGB", (size * 2, size * 2))
        except Exception:
            pass
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGB")
        im.thumbnail((size, size), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82, optimize=True)
        return buf.getvalue()


def stage_fetch(limit=None, batch=240, workers=6):
    """Конвейер: качаем и рендерим одновременно.

    Потоки-загрузчики кладут файлы в TMP, отдельный поток-рендерер их подбирает
    по мере появления. Раньше было последовательно (ждали всю пачку, потом рендер) —
    замедление почти вдвое, потому что сеть и CPU простаивали по очереди.
    """
    os.makedirs(R1600, exist_ok=True)
    os.makedirs(R400, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)

    photos = json.load(open(PHOTOS_JSON))
    conn = db()
    done = {r[0] for r in conn.execute("select photo_id from face_done")}
    todo = [p for p in photos if p["id"] not in done]
    if limit:
        todo = todo[:limit]
    total = len(todo)
    if not total:
        # пустой список — не повод падать: range() с шагом 0 ниже
        log("fetch: нечего качать")
        return
    log(f"fetch: {total} фото к обработке (уже готово {len(done)})")

    t_start = time.time()
    batch = total if total <= batch else batch
    processed = 0

    for start in range(0, total, batch):
        chunk = todo[start:start + batch]
        chunk_ids = {p["id"] for p in chunk}
        q = queue.Queue()
        for p in chunk:
            q.put((p["id"], p["path"], p["size"]))
        stats = {"ok": 0, "fail": 0, "skip": 0, "bytes": 0}
        stop = threading.Event()
        lock = threading.Lock()
        rendered = []
        bad = []
        render_done = threading.Event()

        def render_loop():
            seen = set()
            last_progress = time.time()
            while True:
                remaining = chunk_ids - seen
                if not remaining:
                    break
                # watchdog: качалки умерли и очередь пуста, а файлов всё нет
                if not any(t.is_alive() for t in ths) and q.empty():
                    # даём последний шанс уже лежащим файлам
                    time.sleep(0.5)
                    if not any(os.path.exists(os.path.join(TMP, "%d.bin" % p))
                               for p in (chunk_ids - seen)):
                        log("render: качалки кончились, необработанных файлов нет")
                        break
                progressed = False
                for pid in list(remaining):
                    src = os.path.join(TMP, "%d.bin" % pid)
                    if not os.path.exists(src):
                        continue
                    seen.add(pid)
                    progressed = True
                    last_progress = time.time()
                    try:
                        d16 = render_bytes(src, 1600)
                        d4 = render_bytes(src, 400)
                        if d16:
                            with open(os.path.join(R1600, "%d.jpg" % pid), "wb") as fh:
                                fh.write(d16)
                        if d4:
                            with open(os.path.join(R400, "%d.jpg" % pid), "wb") as fh:
                                fh.write(d4)
                        rendered.append((pid, d16 is not None, d4 is not None))
                    except Exception as e:
                        log("render fail", pid, type(e).__name__, str(e)[:80])
                        # Помечаем обработанным только НЕ-картиночные ошибки.
                        # DecompressionBombError — это огромная панорама, не битый файл:
                        # такие надо пересчитать, подняв MAX_IMAGE_PIXELS.
                        if type(e).__name__ != "DecompressionBombError":
                            bad.append(pid)
                    finally:
                        try:
                            os.unlink(src)
                        except OSError:
                            pass
                if not progressed:
                    time.sleep(0.02)
            render_done.set()

        rth = threading.Thread(target=render_loop, daemon=True)
        ths = [threading.Thread(target=downloader,
                               args=(q, TMP, stats, stop, lock), daemon=True)
               for _ in range(workers)]
        rth.start()
        [t.start() for t in ths]
        [t.join() for t in ths]
        stop.set()
        rth.join()

        conn.executemany(
            "INSERT OR REPLACE INTO face_done(photo_id, n_faces, ts) VALUES(?,?,?)",
            [(pid, -1, time.time()) for pid, ok16, ok4 in rendered if ok16]
            + [(pid, 0, time.time()) for pid in bad])
        conn.commit()

        processed += sum(1 for _pid, ok16, _ok4 in rendered if ok16)
        el = time.time() - t_start
        rate = processed / max(el, 1e-9)
        eta = (total - processed) / rate if rate > 0 else 0
        log(f"fetch {processed}/{total}  dl={stats['ok']}ok/{stats['fail']}fail  "
            f"{stats['bytes']/1e6:.0f}MB  {rate:.2f}/s  eta={eta/60:.0f}m")
        conn.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('fetch_progress',?)",
                     (json.dumps({"done": processed, "total": total,
                                  "updated": int(time.time())}),))
        conn.commit()

    conn.close()
    log("fetch: DONE", processed)


# ---------------------------------------------------------------- faces ----

def stage_faces(limit=None):
    import numpy as np
    from insightface.app import FaceAnalysis
    from PIL import Image, ImageOps

    conn = db()
    todo_rows = conn.execute("""
        SELECT photo_id FROM face_done WHERE n_faces = -1 ORDER BY photo_id""").fetchall()
    todo = [r[0] for r in todo_rows]
    if limit:
        todo = todo[:limit]
    total = len(todo)
    log(f"faces: {total} фото")

    app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"],
                       providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640))

    t0 = time.time()
    done = 0
    nf = 0
    for pid in todo:
        p = os.path.join(R1600, "%d.jpg" % pid)
        if not os.path.isfile(p):
            conn.execute("DELETE FROM face_done WHERE photo_id=?", (pid,))
            continue
        try:
            im = Image.open(p).convert("RGB")
            bgr = np.array(im)[:, :, ::-1].copy()
            faces = app.get(bgr)
        except Exception as e:
            log("face fail", pid, type(e).__name__, str(e)[:80])
            conn.execute("UPDATE face_done SET n_faces=0 WHERE photo_id=?", (pid,))
            done += 1
            continue
        rows = []
        for f in faces:
            if f.det_score < 0.5:
                continue
            e = f.embedding
            n = float(np.linalg.norm(e))
            if n <= 0:
                continue
            e = (e / n).astype("float32")
            x1, y1, x2, y2 = [float(v) for v in f.bbox]
            rows.append((pid, x1, y1, x2, y2, float(f.det_score), e.tobytes()))
        conn.executemany(
            "INSERT INTO faces(photo_id,x1,y1,x2,y2,score,emb) VALUES(?,?,?,?,?,?,?)", rows)
        conn.execute("UPDATE face_done SET n_faces=? WHERE photo_id=?", (len(rows), pid))
        nf += len(rows)
        done += 1
        if done % 50 == 0:
            conn.commit()
            el = time.time() - t0
            rate = done / el
            log(f"faces {done}/{total}  найдено {nf}  {rate:.2f} photo/s  "
                f"eta={(total-done)/rate/60:.0f}m")
    conn.commit()
    conn.close()
    log(f"faces: DONE {done} фото, {nf} лиц")


# ------------------------------------------------------------------ vec ----

def stage_vec(limit=None):
    import numpy as np
    import sqlite_vec
    import torch
    from transformers import SiglipModel, AutoProcessor
    from PIL import Image
    import torch.nn.functional as F

    os.environ.setdefault("HF_HOME", os.path.join(BASE, "models"))
    torch.set_num_threads(6)

    conn = db()
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS photo_vec USING vec0(
            photo_id INTEGER PRIMARY KEY, embedding float[768])""")
    conn.commit()

    done = {r[0] for r in conn.execute("select photo_id from vec_done")}
    rows = conn.execute("SELECT photo_id FROM face_done WHERE n_faces != -1 ORDER BY photo_id").fetchall()
    todo = [r[0] for r in rows if r[0] not in done and
            os.path.isfile(os.path.join(R400, "%d.jpg" % r[0]))]
    if limit:
        todo = todo[:limit]
    total = len(todo)
    log(f"vec: {total} фото (уже {len(done)})")

    model = SiglipModel.from_pretrained("google/siglip2-base-patch16-224",
                                        dtype=torch.float32).eval()
    proc = AutoProcessor.from_pretrained("google/siglip2-base-patch16-224")

    t0 = time.time()
    BS = 8
    for i in range(0, total, BS):
        chunk = todo[i:i + BS]
        imgs, pids = [], []
        for pid in chunk:
            try:
                imgs.append(Image.open(os.path.join(R400, "%d.jpg" % pid)).convert("RGB"))
                pids.append(pid)
            except Exception:
                pass
        if not imgs:
            continue
        inp = proc(images=imgs, return_tensors="pt")
        with torch.no_grad():
            o = model.get_image_features(**inp)
        v = o if torch.is_tensor(o) else o.pooler_output
        v = F.normalize(v, dim=-1).numpy().astype("float32")
        conn.executemany(
            "INSERT OR REPLACE INTO photo_vec(photo_id, embedding) VALUES(?,?)",
            [(int(pid), v[j].tobytes()) for j, pid in enumerate(pids)])
        conn.executemany("INSERT OR REPLACE INTO vec_done(photo_id, ts) VALUES(?,?)",
                         [(int(pid), time.time()) for pid in pids])
        if (i // BS) % 10 == 0:
            conn.commit()
            d = min(i + BS, total)
            el = time.time() - t0
            rate = d / el
            log(f"vec {d}/{total}  {rate:.2f} img/s  eta={(total-d)/rate/60:.0f}m")
    conn.commit()
    conn.close()
    log("vec: DONE")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["fetch", "faces", "vec"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--batch", type=int, default=240)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    try:
        if a.stage == "fetch":
            stage_fetch(a.limit, a.batch, a.workers)
        elif a.stage == "faces":
            stage_faces(a.limit)
        else:
            stage_vec(a.limit)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
