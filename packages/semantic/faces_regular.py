#!/usr/bin/env python3
"""Регулярное распознавание лиц: новые фото и новые видео → существующие кластеры.

Зачем: разовый разбор лиц был на снимках, а ролики к нему не попадали — поиск
по имени («Ксюша») не находил видео. Теперь это постоянная функция приложения:
таймер faces-regular.timer раз в два часа приносит всё, что появилось после
прошлого прогона, и привязывает найденные лица к уже названным кластерам.

Как устроено:
  • список медиа — /api/photos с пагинацией (полная выборка только когда
    изменился total, иначе два лёгких запроса);
  • фото качаем как превью 1600 px по /img/preview/?p=…;
  • кадры видео читаем прямо из кэша галереи на NAS (exec-cat), потому что
    ffmpeg живёт только там;
  • эталоны — центроиды кластеров из semantic.db (таблица face_centroid,
    засевается из разового разбора и дальше пополняется сам);
  • привязки пишем одной пачкой в живую базу через docker exec внутрь
    контейнера gallery (/opt/face_apply.py).

Новые люди не создают новых кластеров: привязка идёт только к тем, кому имя
уже дали. Прогресс — в semantic.db (face_media_done).

Запуск: /usr/bin/python3 faces_regular.py [--seed-only] [--limit N] [--dry-run]
"""
import json
import os
import sqlite3
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np

CODE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
SEM = os.path.join(BASE, "semantic.db")
LOCK = os.path.join(BASE, "faces_regular.lock")
MEMBERS_CSV = "/home/vovten/.openclaw/workspace/out/face_members_fix.csv"

API = "http://192.168.1.51:8091"
COOKIE = "gallery_sid=L9FiBf-WVVdP8Qoa8-z_cbiCP90n-T5n6d9oB1N3dp8"

NAS = ("192.168.1.51", 9222, "ananas", "MolotAn23")
FRAMES_HOST = "/Volume1/gallery/cache/frames"   # /cache/frames в контейнере
APPLY_HOST = "/Volume1/gallery/face_apply.py"   # туда кладём скрипт заливки
DOCKER = "/Volume1/@apps/DockerEngine/dockerd/bin/docker"

PAGE = 500
MAX_PER_RUN = 400          # медиа за прогон: не занимаем машину на часы
FRAMES_PER_VIDEO = 3

MIN_DET = 0.55
MIN_AREA = 0.0015
MIN_COS_PHOTO = 0.52       # снимок целиком — можно строже
MIN_COS_VIDEO = 0.48       # кадр 400 px и часто в движении
MIN_MARGIN = 0.02
MIN_COS_GROUP = 0.52     # среднее лицо группы → известный кластер (мягче, чем одно лицо)
MAX_TRIES = 6              # сколько раз ждать кадры ролика, прежде чем махнуть рукой

# Тот же скрипт живёт в контейнере как /opt/face_apply.py. Держим его здесь
# строкой: так обновление приложения не требует помнить про NAS.
APPLY_SRC = r'''
import base64, json, sqlite3, sys

DB = "/data/gallery.db"
payload = json.load(sys.stdin) or {}
rows = payload.get("members") or []
new = payload.get("clusters") or []
c = sqlite3.connect(DB, timeout=30)
clusters = {int(r[0]) for r in c.execute("SELECT id FROM face_cluster")}
seq = c.execute("SELECT COALESCE(MAX(face_id), 0) FROM face_member").fetchone()[0]
new_ids = []
for cl in new:
    box = [float(v) for v in (cl.get("box") or [0, 0, 0, 0])]
    # идемпотентность: если такой же безымянный кластер уже есть (тот же
    # кадр, та же рамка), второй раз не создаём. Иначе падение между
    # заливкой и записью эталона плодило бы клона человека.
    same = c.execute(
        "SELECT id FROM face_cluster WHERE photo_id = ? AND name IS NULL"
        " AND ABS(COALESCE(x1,0) - ?) < 12 AND ABS(COALESCE(y1,0) - ?) < 12"
        " AND ABS(COALESCE(x2,0) - ?) < 12 AND ABS(COALESCE(y2,0) - ?) < 12"
        " LIMIT 1",
        (int(cl["photo_id"]), box[0], box[1], box[2], box[3])).fetchone()
    if same:
        cid = int(same[0])
    else:
        cur = c.execute(
            "INSERT INTO face_cluster(size, photo_id, x1, y1, x2, y2, name)"
            " VALUES(?,?,?,?,?,?,NULL)",
            (int(cl.get("size") or 1), int(cl["photo_id"]), box[0], box[1], box[2], box[3]))
        cid = int(cur.lastrowid)
    clusters.add(cid)
    new_ids.append(cid)
    # члены нового кластера приходят прямо в его описании
    rows = rows + [{"cluster": cid, "photo_id": p} for p in cl.get("members") or []]
members = {(int(a), int(b)) for a, b in c.execute("SELECT cluster_id, photo_id FROM face_member")}
add, dup, gone = [], 0, []
for r in rows:
    cid, pid = int(r["cluster"]), int(r["photo_id"])
    if cid not in clusters:
        if cid not in gone:
            gone.append(cid)
        continue
    if (cid, pid) in members:
        dup += 1
        continue
    members.add((cid, pid))
    add.append((cid, pid))
grow = {}
for cid, pid in add:
    seq += 1
    c.execute("INSERT INTO face_member(face_id, cluster_id, photo_id) VALUES(?,?,?)", (seq, cid, pid))
    grow[cid] = grow.get(cid, 0) + 1
for cid, n in grow.items():
    c.execute("UPDATE face_cluster SET size = COALESCE(size,0) + ? WHERE id = ?", (n, cid))
c.commit()
c.close()
print(json.dumps({"added": len(add), "dup": dup, "gone": len(gone),
                  "gone_ids": gone,
                  "clusters": len(new_ids), "new_ids": new_ids}))
'''


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def lock():
    import fcntl
    fh = open(LOCK, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log("уже идёт другой прогон — выходим")
        sys.exit(0)
    return fh


# ------------------------------------------------------------------ API
def api(path, params=None, raw=False, timeout=90):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Cookie": COOKIE})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if raw else json.loads(data)


def cluster_ids():
    """Все живые id кластеров лиц (админский список, постранично)."""
    out, off = set(), 0
    while True:
        d = api("/api/admin/faces", {"limit": 2000, "offset": off, "min_size": 1})
        rows = d.get("clusters") or []
        for r in rows:
            out.add(int(r["id"]))
        off += len(rows)
        if not rows or off >= int(d.get("total") or 0):
            break
    return out


def prune_centroids(c, alive):
    """Выкинуть эталоны удалённых кластеров — после слияния их id умирают.

    Иначе следующий прогон привязывал бы лицо к мёртвому id, заливка
    отвечала бы «gone», и человек тихо терял бы новые фото.
    """
    have = [int(r[0]) for r in c.execute("SELECT cluster_id FROM face_centroid")]
    dead = [i for i in have if i not in alive]
    if dead:
        c.executemany("DELETE FROM face_centroid WHERE cluster_id = ?",
                      [(i,) for i in dead])
        c.commit()
        log("эталонов удалено (кластеры слиты/убраны):", len(dead))
    return len(dead)


def count_of(kind):
    d = api("/api/photos", {"kind": kind, "limit": 1})
    return int(d.get("total") or 0)


def fetch_all(kind):
    """Все id и пути выбранного типа. Полная выборка — только при смене total."""
    out, off = [], 0
    while True:
        d = api("/api/photos", {"kind": kind, "limit": PAGE, "offset": off})
        items = d.get("items") or []
        for it in items:
            out.append({"id": int(it["id"]), "kind": it.get("kind") or kind,
                        "path": it.get("path") or "", "dur": it.get("duration") or 0})
        off += PAGE
        if not items or off >= int(d.get("total") or 0):
            break
    return out


# ------------------------------------------------------------------ NAS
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
    ch = t.open_session()
    try:
        ch.settimeout(30)
        ch.exec_command("cat '%s'" % path)
        data = ch.makefile("rb").read(limit)
        return data if data else None
    except Exception:  # noqa: BLE001
        return None
    finally:
        try:
            ch.close()
        except Exception:
            pass


def nas_run(t, cmd, stdin=None, timeout=180):
    ch = t.open_session()
    try:
        ch.settimeout(timeout)
        ch.exec_command(cmd)
        if stdin is not None:
            ch.sendall(stdin)
            try:
                ch.shutdown_write()
            except Exception:  # noqa: BLE001
                pass
        out = ch.makefile("rb").read().decode("utf-8", "replace")
        err = ch.makefile_stderr("rb").read().decode("utf-8", "replace")
        return out, err
    finally:
        try:
            ch.close()
        except Exception:
            pass


def ensure_apply_script(t):
    """Скрипт заливки должен лежать в контейнере. Кладём, если изменился."""
    import base64
    data = APPLY_SRC.encode()
    out, _ = nas_run(t, "wc -c < %s 2>/dev/null || echo 0" % APPLY_HOST)
    if out.strip() == str(len(data)):
        return
    b64 = base64.b64encode(data).decode()
    nas_run(t, "rm -f %s.b64" % APPLY_HOST)
    for i in range(0, len(b64), 18000):
        nas_run(t, "printf '%%s' '%s' >> %s.b64" % (b64[i:i + 18000], APPLY_HOST))
    nas_run(t, "base64 -d %s.b64 > %s && rm -f %s.b64" % (APPLY_HOST, APPLY_HOST, APPLY_HOST))
    out, err = nas_run(t, "%s cp %s gallery:/opt/face_apply.py && %s exec gallery "
                          "sh -c 'wc -c < /opt/face_apply.py'" % (DOCKER, APPLY_HOST, DOCKER))
    log("скрипт заливки обновлён:", out.strip() or err.strip()[-200:])


def make_frames(t, pid, path, dur):
    """Нарезать кадры самому, если грелка галереи до ролика ещё не дошла.

    Иначе новое видео ждало бы перезапуска контейнера (FRAME_WARM работает
    только на старте). ffmpeg живёт в контейнере, поэтому — docker exec.
    Кадры нужны обоим: и лицам, и смысловому поиску по видео.
    """
    if not dur or dur <= 0 or not path:
        return False
    safe = path.replace("'", "'\\''")
    parts = []
    for i, frac in enumerate((0.15, 0.5, 0.85)):
        ss = max(0.0, dur * frac)
        parts.append("ffmpeg -nostdin -loglevel error -ss %.2f -i '%s' -frames:v 1"
                     " -vf scale=400:-2 -q:v 3 -y /cache/frames/%d/%d.jpg"
                     % (ss, safe, pid, i))
    cmd = "mkdir -p /cache/frames/%d && " % pid + " && ".join(parts)
    nas_run(t, "%s exec gallery sh -c \"%s\"" % (DOCKER, cmd.replace('"', '\\"')), timeout=240)
    return True


def apply_members(t, payload):
    """Одна пачка (привязки + новые кластеры) в живую базу — json по stdin."""
    if not payload.get("members") and not payload.get("clusters"):
        return None
    ensure_apply_script(t)
    data = json.dumps(payload).encode()
    out, err = nas_run(t, "%s exec -i gallery python3 /opt/face_apply.py" % DOCKER,
                       stdin=data, timeout=300)
    out = out.strip()
    if not out:
        log("заливка не ответила:", err.strip()[-300:])
        return None
    try:
        return json.loads(out.splitlines()[-1])
    except Exception:  # noqa: BLE001
        log("ответ заливки:", out[-300:])
        return None


# ------------------------------------------------------------------ эталоны
def seed_centroids(c):
    """Первый запуск: собрать центроиды из разового разбора фото."""
    import csv
    emb = {}
    for fid, blob in c.execute("SELECT id, emb FROM faces"):
        if not blob:
            continue
        v = np.frombuffer(blob, dtype=np.float32).astype(np.float32)
        n = np.linalg.norm(v)
        if n > 0:
            emb[int(fid)] = v / n
    groups = {}
    if os.path.exists(MEMBERS_CSV):
        with open(MEMBERS_CSV, newline="") as fh:
            for row in csv.reader(fh):
                if len(row) < 3:
                    continue
                fid, cid = int(row[0]), int(row[1])
                if fid in emb:
                    groups.setdefault(cid, []).append(emb[fid])
    rows = []
    for cid, arr in groups.items():
        if len(arr) < 2:
            continue
        s = np.sum(np.stack(arr), axis=0).astype(np.float32)
        rows.append((cid, len(arr), s.tobytes()))
    c.executemany("INSERT OR REPLACE INTO face_centroid(cluster_id, n, vec) VALUES(?,?,?)", rows)
    c.commit()
    log("эталоны засеяны: кластеров", len(rows), "лиц", len(emb))
    return len(rows)


class Centroids:
    def __init__(self, c):
        c.execute("CREATE TABLE IF NOT EXISTS face_centroid("
                  "cluster_id INTEGER PRIMARY KEY, n INTEGER, vec BLOB)")
        if not c.execute("SELECT COUNT(*) FROM face_centroid").fetchone()[0]:
            seed_centroids(c)
        self.ids, vecs, self.counts = [], [], {}
        for cid, n, blob in c.execute("SELECT cluster_id, n, vec FROM face_centroid"):
            self.ids.append(int(cid))
            vecs.append(np.frombuffer(blob, dtype=np.float32))
            self.counts[int(cid)] = int(n or 0)
        self.ids = np.array(self.ids, dtype=np.int64)
        self.sum = (np.stack(vecs) if vecs else np.zeros((0, 512), np.float32))
        self.refresh()

    def refresh(self):
        nrm = np.linalg.norm(self.sum, axis=1, keepdims=True)
        nrm[nrm == 0] = 1
        self.mat = (self.sum / nrm).astype(np.float32)

    def pick(self, e, min_cos):
        if not len(self.ids):
            return None
        sims = self.mat @ e
        if len(sims) < 3:
            order = np.argsort(-sims)
            best = float(sims[order[0]])
            second = float(sims[order[1]]) if len(order) > 1 else 0.0
            if best < min_cos or best - second < MIN_MARGIN:
                return None
            return int(self.ids[order[0]]), best
        order = np.argpartition(-sims, 2)[:2]
        order = order[np.argsort(-sims[order])]
        best, second = int(self.ids[order[0]]), float(sims[order[1]])
        cos = float(sims[order[0]])
        if cos < min_cos or cos - second < MIN_MARGIN:
            return None
        return best, cos

    def learn(self, cid, e):
        """Уточняем центроид новым лицом — чтобы кластер дрейфовал за человеком."""
        idx = np.where(self.ids == cid)[0]
        if not len(idx):
            return
        i = int(idx[0])
        self.sum[i] += e
        self.counts[cid] += 1
        self.refresh()

    def flush(self, c):
        rows = [(cid, int(self.counts[cid]), self.sum[i].astype(np.float32).tobytes())
                for i, cid in enumerate(self.ids.tolist())]
        c.executemany("UPDATE face_centroid SET n = ?, vec = ? WHERE cluster_id = ?",
                      [(n, v, cid) for cid, n, v in rows])
        c.commit()


# ------------------------------------------------------------------ детекция
def make_app():
    os.environ.setdefault("INSIGHTFACE_HOME", os.path.join(BASE, "models/insightface"))
    from insightface.app import FaceAnalysis
    app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"],
                       providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640))
    return app


def detect(app, im):
    """Лица на снимке: эмбеддинг (нормированный), рамка в пикселях, уверенность."""
    from PIL import ImageOps
    im = ImageOps.exif_transpose(im).convert("RGB")
    w, h = im.size
    bgr = np.asarray(im)[:, :, ::-1].copy()
    out = []
    for f in app.get(bgr):
        if float(f.det_score) < MIN_DET:
            continue
        x1, y1, x2, y2 = [float(v) for v in f.bbox]
        if (x2 - x1) * (y2 - y1) / float(w * h) < MIN_AREA:
            continue
        e = f.embedding.astype(np.float32)
        n = np.linalg.norm(e)
        if n <= 0:
            continue
        out.append({"e": e / n, "box": [x1, y1, x2, y2], "det": float(f.det_score)})
    return out


def load_image_bytes(raw):
    import io
    from PIL import Image
    return Image.open(io.BytesIO(raw))


def group_faces(items, thr=0.55):
    """Сгруппировать незнакомцев между собой: один человек на нескольких кадрах.

    Жадный проход по порядку обнаружения: лицо прирастает к группе, если
    косинус с её средним ≥ thr. Группа затем решается одним голосом — так
    размытое лицо в кадре не рождает отдельного «человека».
    """
    groups = []
    for it in items:
        e = it["e"]
        best, bi = -1.0, -1
        for i, (s, _arr) in enumerate(groups):
            n = np.linalg.norm(s)
            if n <= 0:
                continue
            cos = float((s / n) @ e)
            if cos > best:
                best, bi = cos, i
        if bi >= 0 and best >= thr:
            groups[bi][0] += e
            groups[bi][1].append(it)
        else:
            groups.append([e.copy(), [it]])
    return groups


# ------------------------------------------------------------------ прогресс
def ensure_tables(c):
    c.execute("CREATE TABLE IF NOT EXISTS face_media_done("
              "photo_id INTEGER PRIMARY KEY, kind TEXT, status TEXT,"
              "faces INTEGER, matched INTEGER, tries INTEGER DEFAULT 1, ts REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS face_media_meta("
              "kind TEXT PRIMARY KEY, total INTEGER, ts REAL)")
    # Снимок диска: id + путь. Позволяет искать «что ещё не разобрано»
    # без полной пагинации по API — она нужна только когда изменился total.
    c.execute("CREATE TABLE IF NOT EXISTS face_media_seen("
              "photo_id INTEGER PRIMARY KEY, kind TEXT, path TEXT)")
    try:
        c.execute("ALTER TABLE face_media_seen ADD COLUMN dur REAL")
    except Exception:  # noqa: BLE001
        pass
    c.commit()


def main():
    seed_only = "--seed-only" in sys.argv
    dry = "--dry-run" in sys.argv
    limit = MAX_PER_RUN
    if "--limit" in sys.argv:
        try:
            limit = int(sys.argv[sys.argv.index("--limit") + 1])
        except Exception:  # noqa: BLE001
            pass

    keep = lock()  # noqa: F841
    c = sqlite3.connect(SEM, timeout=30)
    ensure_tables(c)

    # «Готово» — все, кроме тех, кого стоит повторить: кадры не успели
    # нарезаться и превью не скачалось — это не «лиц нет», это «в другой раз».
    done = {int(r[0]) for r in c.execute(
        "SELECT photo_id FROM face_media_done WHERE status NOT IN ('frames', 'error')")}
    seeding = not done
    retry = {r[0]: int(r[1]) for r in c.execute(
        "SELECT kind, COUNT(*) FROM face_media_done"
        " WHERE status IN ('frames', 'error') GROUP BY kind")}
    meta = {r[0]: int(r[1]) for r in c.execute("SELECT kind, total FROM face_media_meta")}

    pending = []
    for kind in ("photo", "video"):
        total = count_of(kind)
        if total != meta.get(kind) or seeding or retry.get(kind):
            items = fetch_all(kind)
            log(kind, "на диске", total, "получено", len(items),
                "| повторов", retry.get(kind, 0))
            pending += [it for it in items if it["id"] not in done]
            c.executemany("INSERT OR REPLACE INTO face_media_seen(photo_id, kind, path, dur)"
                          " VALUES(?,?,?,?)",
                          [(it["id"], it["kind"], it["path"], it["dur"]) for it in items])
            c.execute("INSERT OR REPLACE INTO face_media_meta(kind, total, ts) VALUES(?,?,?)",
                      (kind, total, time.time()))
            c.commit()
            if seeding:
                # первый прогон: всё, что уже было, разобрано раньше — только помечаем
                c.executemany(
                    "INSERT OR IGNORE INTO face_media_done"
                    "(photo_id, kind, status, faces, matched, tries, ts) VALUES(?,?,?,?,?,?,?)",
                    [(it["id"], it["kind"], "seed", 0, 0, 1, time.time()) for it in items])
                c.commit()
        else:
            log(kind, "без изменений:", total)

    pending = [p for p in pending if p["id"] not in done]
    # снимок диска может быть новее текущей страницы — добираем из него
    pids = {p["id"] for p in pending}
    for pid, kind, path, dur in c.execute(
            "SELECT photo_id, kind, path, dur FROM face_media_seen"):
        pid = int(pid)
        if pid not in done and pid not in pids:
            pending.append({"id": pid, "kind": kind, "path": path or "",
                            "dur": float(dur or 0)})
            pids.add(pid)
    # слияние кластеров в админке убивает id — эталоны за ними не тянем,
    # иначе следующий прогон привязывает лицо к мёртвому id
    try:
        prune_centroids(c, cluster_ids())
    except urllib.error.URLError as e:
        log("не смог сверить список кластеров:", str(e)[:100])

    if seed_only or not pending:
        log("нечего разбирать" + (" (--seed-only)" if seed_only else ""))
        return

    pending = pending[:limit]
    log("к разбору:", len(pending))

    cents = Centroids(c)
    app = make_app()
    t_nas = None
    if any(p["kind"] == "video" for p in pending):
        t_nas = connect_nas()

    found = []           # (cluster, photo_id, cos) — к известным людям
    unmatched = []       # лица, которым пары не нашлось: {pid, kind, e, box, det}
    statuses = []        # (photo_id, kind, status, faces, matched, tries)
    tried = {int(r[0]): int(r[1] or 0) for r in c.execute(
        "SELECT photo_id, tries FROM face_media_done")}

    # ---- фото: превью 1600 px
    photos = [p for p in pending if p["kind"] == "photo"]
    if photos:
        def one(p):
            try:
                raw = api("/img/preview/", {"p": p["path"]}, raw=True, timeout=120)
                return p, load_image_bytes(raw)
            except Exception as e:  # noqa: BLE001
                log("превью не открылось", p["id"], str(e)[:80])
                return p, None

        t0 = time.time()
        with ThreadPoolExecutor(4) as pool:
            for n, (p, im) in enumerate(pool.map(one, photos), 1):
                if im is None:
                    statuses.append((p["id"], "photo", "error", 0, 0, 1))
                    continue
                faces = detect(app, im)
                hits = []
                for f in faces:
                    hit = cents.pick(f["e"], MIN_COS_PHOTO)
                    if hit:
                        hits.append((hit[0], hit[1], f["e"]))
                    else:
                        unmatched.append({"pid": p["id"], "kind": "photo",
                                          "e": f["e"], "box": f["box"], "det": f["det"]})
                for cid, cos, e in hits:
                    found.append((cid, p["id"], cos))
                statuses.append((p["id"], "photo", "ok", len(faces), len(hits), 1))
                if n % 50 == 0:
                    log("фото %d/%d  %.1f с/шт" % (n, len(photos), (time.time() - t0) / n))

    # ---- видео: кадры из кэша NAS
    videos = [p for p in pending if p["kind"] == "video"]
    if videos and t_nas:
        t0 = time.time()
        for n, p in enumerate(videos, 1):
            pid = p["id"]
            got, embs, hits = 0, 0, []
            for idx in range(FRAMES_PER_VIDEO):
                raw = nas_read(t_nas, "%s/%d/%d.jpg" % (FRAMES_HOST, pid, idx))
                if not raw:
                    continue
                got += 1
                try:
                    im = load_image_bytes(raw)
                except Exception:  # noqa: BLE001
                    continue
                for f in detect(app, im):
                    embs += 1
                    hit = cents.pick(f["e"], MIN_COS_VIDEO)
                    if hit:
                        hits.append((hit[0], hit[1], f["e"]))
                    else:
                        unmatched.append({"pid": pid, "kind": "video",
                                          "e": f["e"], "box": f["box"], "det": f["det"]})
            if got == 0:
                # кадров ещё нет — нарежем сами и перечитаем
                if make_frames(t_nas, pid, p.get("path") or "", float(p.get("dur") or 0)):
                    for idx in range(FRAMES_PER_VIDEO):
                        raw = nas_read(t_nas, "%s/%d/%d.jpg" % (FRAMES_HOST, pid, idx))
                        if not raw:
                            continue
                        got += 1
                        try:
                            im = load_image_bytes(raw)
                        except Exception:  # noqa: BLE001
                            continue
                        for f in detect(app, im):
                            embs += 1
                            hit = cents.pick(f["e"], MIN_COS_VIDEO)
                            if hit:
                                hits.append((hit[0], hit[1], f["e"]))
                            else:
                                unmatched.append({"pid": pid, "kind": "video",
                                                  "e": f["e"], "box": f["box"],
                                                  "det": f["det"]})
            if got == 0:
                # кадры ещё не нарезаны (грелка на NAS) — повторим в следующий раз
                tr = tried.get(pid, 0) + 1
                st = "frames" if tr < MAX_TRIES else "noframes"
                statuses.append((pid, "video", st, 0, 0, tr))
                continue
            best = {}
            for cid, cos, e in hits:
                if cos > best.get(cid, (0, None))[0]:
                    best[cid] = (cos, e)
            for cid, (cos, e) in best.items():
                found.append((cid, pid, cos))
            statuses.append((pid, "video", "ok", embs, len(best), 1))
            if n % 100 == 0:
                log("видео %d/%d  %.2f с/шт" % (n, len(videos), (time.time() - t0) / n))

    log("находок:", len(found), "| незнакомых лиц:", len(unmatched),
        "| медиа разобрано:", len(statuses))

    # ---------- незнакомцы: сначала группируем между собой, потом решаем
    groups = group_faces(unmatched)
    new_clusters = []      # {photo_id, box, size, members, vec}
    for sum_vec, items in groups:
        m = sum_vec / (np.linalg.norm(sum_vec) or 1)
        hit = cents.pick(m, MIN_COS_GROUP)
        pids_here = {it["pid"] for it in items}
        if hit:
            # это тот же человек, просто уверенность была ниже порога по одному лицу
            for pid in pids_here:
                found.append((hit[0], pid, hit[1]))
            continue
        # не наш: новый безымянный кластер — админ даст имя в разделе «люди»
        cover = max(items, key=lambda it: it["det"])
        new_clusters.append({
            "photo_id": cover["pid"],
            "box": [round(v, 1) for v in cover["box"]],
            "size": len(items),
            "members": sorted(pids_here),
            "vec": m.astype(np.float32),
        })
    log("групп незнакомцев:", len(groups), "| из них новых людей:", len(new_clusters))

    if dry:
        per = {}
        for cid, pid, cos in found:
            per[cid] = per.get(cid, 0) + 1
        log("dry-run: кластеров", len(per), "топ", sorted(per.items(), key=lambda x: -x[1])[:5],
            "| новых", len(new_clusters))
        for cl in new_clusters[:5]:
            log("  новый кластер: фото", cl["photo_id"], "лиц", cl["size"],
                "медиа", cl["members"])
        return

    payload = {
        "members": [{"cluster": cid, "photo_id": pid} for cid, pid, cos in found],
        "clusters": [{"photo_id": cl["photo_id"], "box": cl["box"],
                      "size": cl["size"], "members": cl["members"]}
                     for cl in new_clusters],
    }
    if t_nas is None:
        t_nas = connect_nas()
    res = apply_members(t_nas, payload)
    log("заливка:", res)

    # новые кластеры сразу кладём в эталоны, иначе в следующий раз мы создадим
    # их снова — и человек размножится по десятку безымянных записей
    if res and res.get("new_ids"):
        for cid, cl in zip(res["new_ids"], new_clusters):
            c.execute("INSERT OR REPLACE INTO face_centroid(cluster_id, n, vec) VALUES(?,?,?)",
                      (int(cid), int(cl["size"]),
                       (cl["vec"] * float(cl["size"])).astype(np.float32).tobytes()))
        c.commit()

    c.executemany(
        "INSERT OR REPLACE INTO face_media_done"
        "(photo_id, kind, status, faces, matched, tries, ts) VALUES(?,?,?,?,?,?,?)",
        [(pid, kind, st, faces, match, tr, time.time())
         for pid, kind, st, faces, match, tr in statuses])
    c.commit()

    # центроиды не трогаем: эталон — разовый разбор фото, на нём и держится
    # стабильность имён. Уточнение «на лету» уводило бы кластер от человека.
    c.close()
    log("готово")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.URLError as e:
        # NAS спит, роутер моргнул — это не баг джоба. Молчим и ждём
        # следующего запуска таймера, иначе systemd рисует «сломан». 
        log("галерея недоступна, попробуем позже:", str(e)[:120])
        sys.exit(0)
    except Exception:
        traceback.print_exc()
        raise
