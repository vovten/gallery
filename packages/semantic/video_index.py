#!/usr/bin/env python3
"""Семантический индекс для видео: кадры → векторы SigLIP 2.

SigLIP не умеет видео, поэтому из каждого ролика берём несколько кадров
(их делает ffmpeg на NAS, см. FRAME_WARM в app.py галереи) и кладём в индекс
вектор каждого кадра. При поиске сервер берёт максимум по кадрам одного
ролика — «есть ли хоть один похожий кадр».

Кадры забираем прямо из кэша галереи на NAS по SSH (exec-cat): тянуть 258 ГБ
видео на PC ради трёх кадров — бессмысленно, а ffmpeg на PC нет.

Идемпотентно: прогресс в semantic.db (video_done), повторный запуск
продолжает с места. Запускается таймером раз в 10 минут, можно и вручную.
"""
import fcntl
import json
import os
import sqlite3
import sys
import time

import numpy as np

CODE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
DB = os.path.join(BASE, "semantic.db")
VIDEOS_JSON = os.path.join(BASE, "videos_index.json")
LOCK = os.path.join(BASE, "video_index.lock")
SEARCH_URL = "http://127.0.0.1:8092/reload"

NAS = ("192.168.1.51", 9222, "ananas", "MolotAn23")
# /cache в контейнере = /Volume1/gallery/cache на NAS
FRAMES_HOST = "/Volume1/gallery/cache/frames"

BATCH = 8
MAX_PER_RUN = 400          # чтобы один прогон не занимал машину на часы
FRAMES_PER_VIDEO = 3


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def db():
    conn = sqlite3.connect(DB, timeout=60)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS video_done(
            photo_id INTEGER PRIMARY KEY, n_frames INTEGER, ts REAL)""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS video_frames(
            frame_id INTEGER PRIMARY KEY, photo_id INTEGER, idx INTEGER, ts REAL)""")
    conn.commit()
    return conn


def connect_nas():
    import paramiko
    last = None
    for attempt in range(6):
        t = None
        try:
            t = paramiko.Transport(NAS[:2])
            t.connect(username=NAS[2], password=NAS[3])
            t.set_keepalive(15)
            return t
        except Exception as e:  # noqa: BLE001
            last = e
            try:
                if t:
                    t.close()
            except Exception:
                pass
            time.sleep(min(2 ** attempt, 20))
    raise last


def nas_read(t, path, limit=4 << 20):
    """Прочитать файл с NAS через exec-cat. None — файла нет."""
    ch = t.open_session()
    try:
        ch.settimeout(30)
        ch.exec_command("cat '%s'" % path)
        f = ch.makefile("rb")
        data = f.read(limit)
        return data if data else None
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            ch.close()
        except Exception:
            pass


def nas_exists(t, path):
    ch = t.open_session()
    try:
        ch.settimeout(20)
        ch.exec_command("test -e '%s' && echo 1 || echo 0" % path)
        return ch.makefile("rb").read(16).strip() == b"1"
    except Exception:  # noqa: BLE001
        return False
    finally:
        try:
            ch.close()
        except Exception:
            pass


def nas_list(t, cmd):
    ch = t.open_session()
    try:
        ch.settimeout(60)
        ch.exec_command(cmd)
        return ch.makefile("rb").read().decode("utf-8", "replace").split()
    except Exception:  # noqa: BLE001
        return []
    finally:
        try:
            ch.close()
        except Exception:
            pass


def ready_videos(t):
    """Какие ролики уже отдали кадры: папка с полным набором или метка .none.

    Список берём одним `ls` — иначе на 4 тысячи роликов уходило бы 12 тысяч
    SSH-сессий за прогон, и почти все впустую.
    """
    ready = {}
    base = nas_list(t, "ls -1 %s" % FRAMES_HOST)
    for name in base:
        if not name.isdigit():
            continue
        pid = int(name)
        files = nas_list(t, "ls -1a %s/%d" % (FRAMES_HOST, pid))
        if ".none" in files:
            ready[pid] = 0
        else:
            n = len([f for f in files if f[:-4].isdigit() and f.endswith(".jpg")])
            if n >= FRAMES_PER_VIDEO:
                ready[pid] = n
    return ready


def load_videos():
    with open(VIDEOS_JSON) as f:
        return json.load(f)


def main():
    if not os.path.isfile(VIDEOS_JSON):
        log("video: нет videos_index.json — сначала refresh_index.py")
        return 1

    lock_fh = open(LOCK, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("video: уже идёт другой прогон")
        return 0

    os.environ.setdefault("HF_HOME", os.path.join(BASE, "models"))
    os.environ.setdefault("OMP_NUM_THREADS", "6")

    import torch
    import torch.nn.functional as F
    from PIL import Image
    import io
    from transformers import AutoProcessor, SiglipModel

    torch.set_num_threads(6)

    conn = db()
    done = {r[0] for r in conn.execute("select photo_id from video_done")}
    videos = load_videos()
    t_nas = connect_nas()
    ready = ready_videos(t_nas)
    log("video: кадры готовы у %d роликов, в индексе %d"
        % (len(ready), len(done)))

    # ролики, у которых кадров нет: галерея их ещё не сняла (или не смогла)
    for pid, n in ready.items():
        if n == 0 and pid not in done:
            conn.execute(
                "INSERT OR REPLACE INTO video_done(photo_id, n_frames, ts) VALUES(?,?,?)",
                (pid, 0, time.time()))
    conn.commit()
    done = {r[0] for r in conn.execute("select photo_id from video_done")}

    todo = [v for v in videos
            if int(v["id"]) not in done and ready.get(int(v["id"]), 0) > 0]
    if not todo:
        log("video: новых кадров нет")
        conn.close()
        return 0
    todo = todo[:MAX_PER_RUN]
    log("video: к индексации %d роликов" % len(todo))

    model = SiglipModel.from_pretrained("google/siglip2-base-patch16-224",
                                        dtype=torch.float32).eval()
    proc = AutoProcessor.from_pretrained("google/siglip2-base-patch16-224")

    t0 = time.time()
    made = 0
    skipped = 0
    pending = []   # (photo_id, idx, PIL.Image)

    def flush():
        nonlocal made
        if not pending:
            return
        imgs = [p[2] for p in pending]
        inp = proc(images=imgs, return_tensors="pt")
        with torch.no_grad():
            o = model.get_image_features(**inp)
        v = o if torch.is_tensor(o) else o.pooler_output
        v = F.normalize(v, dim=-1).numpy().astype("float32")
        rows, frames, ids = [], [], set()
        for j, (pid, idx, _im) in enumerate(pending):
            fid = int(pid) * 10 + int(idx)
            rows.append((fid, v[j].tobytes()))
            frames.append((fid, int(pid), int(idx), time.time()))
            ids.add(int(pid))
        conn.executemany(
            "INSERT OR REPLACE INTO video_frames(frame_id, photo_id, idx, ts)"
            " VALUES(?,?,?,?)", frames)
        conn.executemany(
            "INSERT OR REPLACE INTO video_vec(frame_id, embedding) VALUES(?,?)",
            rows)
        conn.commit()
        made += len(pending)
        pending.clear()
        return ids

    # виртуальная таблица векторов
    import sqlite_vec
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS video_vec USING vec0(
            frame_id INTEGER PRIMARY KEY, embedding float[768])""")
    conn.commit()

    per_video_counts = {}
    for n, v in enumerate(todo, 1):
        pid = int(v["id"])
        got = 0
        for idx in range(FRAMES_PER_VIDEO):
            raw = nas_read(t_nas, "%s/%d/%d.jpg" % (FRAMES_HOST, pid, idx))
            if not raw:
                continue
            try:
                im = Image.open(io.BytesIO(raw)).convert("RGB")
            except Exception:  # noqa: BLE001
                continue
            pending.append((pid, idx, im))
            got += 1
            if len(pending) >= BATCH:
                flush()
        per_video_counts[pid] = got
        if got < FRAMES_PER_VIDEO:
            skipped += 1
        if n % 50 == 0:
            conn.commit()
            el = time.time() - t0
            rate = n / el if el else 0
            log("video %d/%d  %.2f роликов/с  кадров %d"
                % (n, len(todo), rate, made))

    flush()
    for pid, got in per_video_counts.items():
        if got:
            conn.execute(
                "INSERT OR REPLACE INTO video_done(photo_id, n_frames, ts) VALUES(?,?,?)",
                (pid, got, time.time()))
    conn.commit()
    conn.close()
    try:
        t_nas.close()
    except Exception:
        pass

    log("video: кадров добавлено %d, роликов без кадров %d, за %.0f с"
        % (made, skipped, time.time() - t0))

    # говорим серверу поиска перечитать индекс
    try:
        import urllib.request
        urllib.request.urlopen(SEARCH_URL, data=b"{}", timeout=120).read()
        log("video: индекс перезагружен")
    except Exception as e:  # noqa: BLE001
        log("video: /reload не ответил (%s)" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
