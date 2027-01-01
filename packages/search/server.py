#!/usr/bin/env python3
"""gallery-search — текстовый поиск по фототеке.

Держит SigLIP 2 текстовый энкодер в памяти и отвечает ранжированными
photo_id. Векторы читает из semantic.db (sqlite-vec), но считает косинус
сам по numpy-матрице: 24k x 768 float32 = 71 МБ, это быстрее KNN-запросов.

HTTP API (LAN only):
    GET  /health              -> {"ok":true,"vectors":N,"model":...}
    POST /search  {"q":str, "k":int, "offset":int}
                              -> {"q":..., "top1":float, "results":[{photo_id,cos,score}]}
    GET  /stats               -> распределение скоров последнего запроса и кэш

Запуск:
    ./venv/bin/python server.py --port 8092 --db /path/semantic.db
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import numpy as np

LOG = logging.getLogger("search")
MODEL_ID = "google/siglip2-base-patch16-224"
MAX_QUERY_LEN = 200
MAX_K = 5000

STATE = {
    "model": None,
    "vid_photo": None,    # np.ndarray[int64]  (M,) — ролик для каждого кадра
    "vid_mat": None,      # np.ndarray[float32] (M, 768) — векторы кадров
    "proc": None,
    "ids": None,          # np.ndarray[int64]  (N,)
    "mat": None,          # np.ndarray[float32] (N, 768), L2-нормированные
    "n_faces": None,      # np.ndarray[int16]  (N,)
    "lock": threading.Lock(),
    "started": time.time(),
    "queries": 0,
}
CACHE: dict[str, tuple] = {}
CACHE_MAX = 256


def video_frame_count() -> int:
    """Число векторов кадров видео. Через len(), а не `or []`: numpy-массив
    в логическом контексте падает на пустом и на длинном."""
    vp = STATE.get("vid_photo")
    return 0 if vp is None else int(len(vp))


def load_index(db_path: str) -> None:
    import sqlite3
    import sqlite_vec

    STATE["db"] = db_path
    conn = sqlite3.connect(db_path)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)

    rows = conn.execute(
        "select v.photo_id, v.embedding, coalesce(f.n_faces, 0) "
        "from photo_vec v left join face_done f on f.photo_id = v.photo_id"
    ).fetchall()
    conn.close()
    if not rows:
        raise SystemExit("в semantic.db нет векторов")

    ids = np.empty(len(rows), dtype=np.int64)
    nf = np.empty(len(rows), dtype=np.int16)
    first = rows[0][1]
    dim = len(first) // 4
    mat = np.empty((len(rows), dim), dtype=np.float32)
    for i, (pid, blob, n) in enumerate(rows):
        ids[i] = pid
        nf[i] = n
        mat[i] = np.frombuffer(blob, dtype="float32")

    # на всякий случай нормируем: косинус должен быть честным
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    mat /= np.maximum(norms, 1e-9)

    order = np.argsort(ids)
    STATE["ids"] = ids[order]
    STATE["mat"] = mat[order]
    STATE["n_faces"] = nf[order]
    LOG.info("индекс: %d векторов, размерность %d, %.0f МБ",
             len(ids), dim, mat.nbytes / 1e6)
    load_video_index(conn_path=db_path, dim=dim)


def load_video_index(conn_path: str, dim: int) -> None:
    """Векторы кадров видео: SigLIP смотрит на 3 кадра из ролика.

    Храним отдельной матрицей и при поиске берём максимум по кадрам одного
    photo_id — «похож ли хоть один кадр». Отдельно, потому что фото и кадры
    отвечают на разные вопросы: у фото один вектор, у ролика их несколько.
    """
    import sqlite3

    try:
        import sqlite_vec
        conn = sqlite3.connect(conn_path)
        # vec0 — виртуальная таблица: без загруженного расширения её не видно
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
        # В vec0 объявлены только frame_id и embedding; photo_id не храним
        # отдельной колонкой, он закодирован в frame_id = photo_id*10 + idx
        # (см. video_index.py).
        rows = conn.execute(
            "select frame_id, embedding from video_vec").fetchall()
        conn.close()
    except Exception as exc:  # noqa: BLE001
        LOG.warning("кадры видео: не прочитались (%s)", exc)
        rows = []
    if not rows:
        STATE["vid_photo"] = np.zeros(0, dtype=np.int64)
        STATE["vid_mat"] = np.zeros((0, dim), dtype=np.float32)
        LOG.info("кадры видео: в индексе нет")
        return

    vp = np.empty(len(rows), dtype=np.int64)
    vmat = np.empty((len(rows), dim), dtype=np.float32)
    for i, (fid, blob) in enumerate(rows):
        vp[i] = int(fid) // 10
        vmat[i] = np.frombuffer(blob, dtype="float32")
    vmat /= np.maximum(np.linalg.norm(vmat, axis=1, keepdims=True), 1e-9)
    STATE["vid_photo"] = vp
    STATE["vid_mat"] = vmat
    LOG.info("кадры видео: %d кадров, %d роликов, %.0f МБ",
             len(vp), len(np.unique(vp)), vmat.nbytes / 1e6)


def load_model() -> None:
    import torch
    from transformers import AutoProcessor, SiglipModel

    torch.set_num_threads(int(os.environ.get("SEARCH_THREADS", "4")))
    t0 = time.time()
    model = SiglipModel.from_pretrained(MODEL_ID, dtype=torch.float32).eval()
    proc = AutoProcessor.from_pretrained(MODEL_ID)
    # зрительный ствол нужен только при индексации — здесь он мёртвый груз
    if hasattr(model, "vision_model"):
        del model.vision_model
    STATE["model"] = model
    STATE["proc"] = proc
    LOG.info("модель загружена за %.1f с", time.time() - t0)


def text_vector(q: str) -> np.ndarray:
    import torch
    import torch.nn.functional as F

    proc = STATE["proc"]
    model = STATE["model"]
    inp = proc(text=[q], return_tensors="pt", padding="max_length", truncation=True)
    with torch.no_grad():
        out = model.get_text_features(**inp)
    v = out if torch.is_tensor(out) else out.pooler_output
    v = F.normalize(v, dim=-1)[0].numpy().astype(np.float32)
    return v


def search(q: str, k: int, offset: int) -> dict:
    q = q.strip()
    if not q:
        raise ValueError("пустой запрос")
    if len(q) > MAX_QUERY_LEN:
        q = q[:MAX_QUERY_LEN]
    k = max(1, min(int(k), MAX_K))
    offset = max(0, int(offset))

    key = q.lower()
    with STATE["lock"]:
        # Кэш хранит готовые близости и по фото, и по роликам (агрегат по
        # кадрам): иначе на попадании в кэш текстового вектора уже нет,
        # а видео-часть считать нечем.
        cached = CACHE.get(key)
        if cached is not None:
            cos, vids, vagg = cached
            ids = STATE["ids"]
            nf = STATE["n_faces"]
        else:
            v = text_vector(q)
            ids = STATE["ids"]
            nf = STATE["n_faces"]
            cos = STATE["mat"] @ v
            # Кадры видео: максимум по кадрам одного ролика — «похож ли хоть
            # один кадр». Дальше это просто ещё один голос в общем списке.
            vp = STATE["vid_photo"]
            if vp is not None and len(vp):
                vcos = STATE["vid_mat"] @ v
                vids, inv = np.unique(vp, return_inverse=True)
                vagg = np.full(len(vids), -1.0, dtype=np.float32)
                np.maximum.at(vagg, inv, vcos)
            else:
                vids = np.zeros(0, dtype=np.int64)
                vagg = np.zeros(0, dtype=np.float32)
            if len(CACHE) >= CACHE_MAX:
                CACHE.pop(next(iter(CACHE)))
            CACHE[key] = (cos, vids, vagg)

    if len(vids):
        ids = np.concatenate([ids, vids])
        cos = np.concatenate([cos, vagg])
        nf = np.concatenate([nf, np.zeros(len(vids), dtype=np.int16)])

    n = len(cos)
    # отображение скора: top1 = 100%, 99-й перцентиль = 0%.
    # сырой косинус у SigLIP низкий и людям ничего не говорит.
    p99 = float(np.percentile(cos, 99))
    top1 = float(cos.max())

    idx = np.argpartition(-cos, min(k + offset, n - 1))[: k + offset]
    idx = idx[np.argsort(-cos[idx])][offset:]

    span = (top1 - p99) or 1e-9
    results = []
    for i in idx:
        c = float(cos[i])
        results.append({
            "photo_id": int(ids[i]),
            "cos": round(c, 4),
            "score": round(max(0.0, min(1.0, (c - p99) / span)) * 100, 1),
            "faces": int(nf[i]),
        })
    STATE["queries"] += 1
    return {"q": q, "k": len(results), "offset": offset,
            "p99": round(p99, 4), "top1": round(top1, 4),
            "results": results}


def similar(photo_id: int, k: int, offset: int) -> dict:
    """Похожие на это фото: косинус к его собственному вектору.

    Текст здесь не нужен — вектор кадра уже посчитан индексатором, и вопрос
    «покажи остальное с этого события» решается одним скалярным произведением.
    Видео участвует через максимум по кадрам: «похож ли хоть один кадр».
    """
    k = max(1, min(int(k), MAX_K))
    offset = max(0, int(offset))
    with STATE["lock"]:
        ids = STATE["ids"]
        mat = STATE["mat"]
        nf = STATE["n_faces"]
        pos = int(np.searchsorted(ids, photo_id))
        if pos >= len(ids) or int(ids[pos]) != int(photo_id):
            raise LookupError("нет вектора для этого фото")
        v = mat[pos]
        cos = mat @ v
        vp = STATE["vid_photo"]
        if vp is not None and len(vp):
            vcos = STATE["vid_mat"] @ v
            vids, inv = np.unique(vp, return_inverse=True)
            vagg = np.full(len(vids), -1.0, dtype=np.float32)
            np.maximum.at(vagg, inv, vcos)
        else:
            vids = np.zeros(0, dtype=np.int64)
            vagg = np.zeros(0, dtype=np.float32)

    if len(vids):
        ids = np.concatenate([ids, vids])
        cos = np.concatenate([cos, vagg])
        nf = np.concatenate([nf, np.zeros(len(vids), dtype=np.int16)])

    # Само фото всегда первое (косинус 1.0) — его из выдачи убираем.
    keep = ids != int(photo_id)
    ids = ids[keep]
    cos = cos[keep]
    nf = nf[keep]
    if not len(ids):
        raise LookupError("в индексе только это фото")

    n = len(cos)
    p99 = float(np.percentile(cos, 99))
    top1 = float(cos.max())
    idx = np.argpartition(-cos, min(k + offset, n - 1))[: k + offset]
    idx = idx[np.argsort(-cos[idx])][offset:]

    span = (top1 - p99) or 1e-9
    results = []
    for i in idx:
        c = float(cos[i])
        results.append({
            "photo_id": int(ids[i]),
            "cos": round(c, 4),
            "score": round(max(0.0, min(1.0, (c - p99) / span)) * 100, 1),
            "faces": int(nf[i]),
        })
    STATE["queries"] += 1
    return {"id": int(photo_id), "k": len(results), "offset": offset,
            "p99": round(p99, 4), "top1": round(top1, 4),
            "results": results}


def duplicates(threshold: float = 0.995, min_group: int = 2,
               limit: int = 200, offset: int = 0) -> dict:
    """Группы почти одинаковых фото: косинус выше порога → одна группа.

    Зачем не «повтор файла»: у одной и той же картинки в архиве бывает три
    копии с разными именами, размерами и датами. SigLIP ставит им косинус
    0.999+, а два кадра одной сцены — 0.96…0.99. Поэтому порог по умолчанию
    0.995: ниже — начнут слипаться соседние кадры серии.

    Считаем полную матрицу блоками: 25k x 768 float32, полный проход ~3 с.
    Видео сюда не входит: у ролика три кадра, и «похожесть кадра» про смысл,
    а не про копию.
    """
    with STATE["lock"]:
        ids = STATE["ids"]
        mat = STATE["mat"]
    if ids is None or mat is None:
        raise ValueError("индекс не загружен")

    t = float(threshold)
    if not (0.5 <= t < 1.0):
        raise ValueError("порог должен быть в диапазоне 0.5…0.999")
    t = max(t, 0.5)

    n = len(ids)
    parent = np.arange(n, dtype=np.int64)

    def find(a: int) -> int:
        # путь сжимаем на ходу: без этого на длинных цепочках копится глубина
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = int(parent[a])
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    CH = 1024
    pairs = 0
    cols = np.arange(n)
    for s0 in range(0, n, CH):
        blk = mat[s0:s0 + CH] @ mat.T
        hot = blk >= t
        for r in range(blk.shape[0]):
            gi = s0 + r
            # только верхний треугольник: пара (i,j) и (j,i) — одна и та же
            row = hot[r] & (cols > gi)
            js = np.nonzero(row)[0]
            for j in js:
                union(gi, int(j))
                pairs += 1
    if pairs == 0:
        return {"ok": True, "threshold": t, "pairs": 0, "groups": [],
                "total_groups": 0, "total_photos": 0, "extra": 0}

    roots = np.array([find(i) for i in range(n)], dtype=np.int64)
    buckets: dict[int, list] = {}
    # собираем только те корни, у кого действительно несколько участников
    counts = np.bincount(roots, minlength=n)
    for i in range(n):
        r = int(roots[i])
        if counts[r] < min_group:
            continue
        buckets.setdefault(r, []).append(i)

    groups = []
    for root, members in buckets.items():
        if len(members) < min_group:
            continue
        groups.append({
            "root": int(ids[root]),
            "n": len(members),
            "ids": [int(ids[i]) for i in members[:500]],
        })
    groups.sort(key=lambda g: (-g["n"], g["root"]))
    total_photos = sum(g["n"] for g in groups)
    off = max(0, int(offset))
    # limit = 0 — «все группы одним ответом»: 7 тысяч id это ~70 КБ,
    # зато вызывающий сам сортирует их по размеру и режет на страницы
    lim = len(groups) if int(limit) <= 0 else max(1, min(int(limit), 500))
    page = groups[off:off + lim]
    return {"ok": True, "threshold": t, "pairs": pairs,
            "groups": page, "total_groups": len(groups),
            "total_photos": total_photos,
            "extra": total_photos - len(groups)}


def train_trash(labels: list, threshold: float | None = None) -> dict:
    """Обучить направление «мусор − не мусор» на ручных метках админа.

    labels: [[photo_id, 0|1], ...]. Возвращает score для всех фото в индексе.
    Никакого kNN и никакого обучения весов: разность центроидов в
    L2-нормированном пространстве SigLIP. На 24k векторов — доли секунды.
    """
    ids = STATE["ids"]
    mat = STATE["mat"]
    if ids is None or mat is None:
        raise ValueError("индекс не загружен")

    pos_ids, neg_ids = [], []
    for pair in labels or []:
        try:
            pid = int(pair[0])
            lab = int(pair[1])
        except (TypeError, ValueError, IndexError):
            continue
        if lab == 1:
            pos_ids.append(pid)
        elif lab == 0:
            neg_ids.append(pid)

    index_of = {int(p): i for i, p in enumerate(ids)}
    pos = [index_of[p] for p in pos_ids if p in index_of]
    neg = [index_of[p] for p in neg_ids if p in index_of]
    if len(pos) < 3:
        raise ValueError("нужно минимум 3 метки «мусор» (сейчас %d)" % len(pos))

    mean = mat.mean(axis=0)
    xc = mat - mean
    cpos = xc[pos].mean(axis=0)
    if neg:
        cneg = xc[neg].mean(axis=0)
    else:
        # Отрицательных нет — сравниваем со всем архивом минус мусор.
        keep = np.ones(len(ids), dtype=bool)
        keep[pos] = False
        cneg = xc[keep].mean(axis=0)
    d = cpos - cneg
    norm = float(np.linalg.norm(d))
    if norm < 1e-9:
        raise ValueError("метки не разделяются: направление вырождено")
    d = d / norm
    raw = xc @ d

    # Нормировка в понятную шкалу. Сырой косинус лежит в узком диапазоне
    # (−0.4..0.5), и порог по нему ничего не говорит человеку. Сжимаем так:
    #   0 — типичное обычное фото (медиана «не мусор»)
    #   1 — типичный мусор (медиана «мусор»)
    # Тогда порог 0.75 читается как «три четверти пути к мусору».
    raw_pos = raw[pos]
    raw_neg = raw[neg] if neg else raw[~np.isin(np.arange(len(ids)), pos)]
    med_pos = float(np.median(raw_pos))
    med_neg = float(np.median(raw_neg))
    span = med_pos - med_neg
    if abs(span) < 1e-6:
        span = 1.0
    scores = (raw - med_neg) / span

    out = [[int(ids[i]), round(float(scores[i]), 6)] for i in range(len(ids))]
    stats = {
        "pos": len(pos),
        "neg": len(neg),
        "missing": len(pos_ids) - len(pos),
        "min": round(float(scores.min()), 4),
        "max": round(float(scores.max()), 4),
        "median": round(float(np.median(scores)), 4),
        "pos_median": round(float(np.median(scores[pos])), 4),
    }
    if threshold is not None:
        above = scores >= float(threshold)
        tp = int(above[pos].sum())
        stats["threshold"] = float(threshold)
        stats["would_hide"] = int(above.sum())
        stats["would_hit"] = tp
        stats["precision"] = round(tp / max(1, int(above.sum())), 3)
        stats["recall"] = round(tp / max(1, len(pos)), 3)
    # Подсказка для выбора порога: сколько спрячется на каждом шаге.
    stats["preview"] = [
        {"t": t, "hide": int((scores >= t).sum())}
        for t in (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9)
    ]
    return {"ok": True, "scores": out, "stats": stats}


class Handler(BaseHTTPRequestHandler):
    # Секрет сервиса. Пусто -> проверка выключена (локальный запуск для отладки).
    # Задаётся SEARCH_TOKEN и в юните systemd, и в контейнере галереи: без него
    # на 8092 мог постучать любой в сети и, например, переобучить мусорный фильтр.
    TOKEN = (os.environ.get("SEARCH_TOKEN") or "").strip()

    def _allowed(self) -> bool:
        if not self.TOKEN:
            return True
        got = (self.headers.get("X-Search-Token") or "").strip()
        return secrets.compare_digest(got, self.TOKEN)

    server_version = "gallery-search/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        LOG.debug("%s %s", self.address_string(), fmt % args)

    def _send(self, code: int, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0:
            return {}
        if n > 1_000_000:
            raise ValueError("слишком большое тело")
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def do_GET(self):
        if not self._allowed():
            self._send(401, {"error": "нужен X-Search-Token"})
            return
        path = urlparse(self.path).path
        nvec = 0 if STATE["ids"] is None else int(len(STATE["ids"]))
        if path in ("/health", "/healthz"):
            self._send(200, {"ok": True,
                             "vectors": nvec,
                             "video_frames": video_frame_count(),
                             "model": MODEL_ID,
                             "uptime_s": round(time.time() - STATE["started"], 1),
                             "queries": STATE["queries"],
                             "cache": len(CACHE)})
        elif path == "/stats":
            self._send(200, {"queries": STATE["queries"],
                             "cache_keys": sorted(CACHE)[:20],
                             "vectors": nvec})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._allowed():
            self._send(401, {"error": "нужен X-Search-Token"})
            return
        path = urlparse(self.path).path
        if path == "/train_trash":
            try:
                body = self._read_json()
                t0 = time.time()
                out = train_trash(body.get("labels") or [],
                                  body.get("threshold"))
                out["ms"] = round((time.time() - t0) * 1000, 1)
                self._send(200, out)
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                LOG.exception("ошибка обучения мусора")
                self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})
            return
        if path == "/reload":
            # перечитать semantic.db без простоя: индексатор дописал вектора —
            # сервис подхватывает их, не теряя модель и не рвя соединения
            try:
                t0 = time.time()
                with STATE["lock"]:
                    load_index(STATE["db"])
                    CACHE.clear()
                self._send(200, {"ok": True,
                                 "vectors": int(len(STATE["ids"])),
            "video_frames": video_frame_count(),
                                 "ms": round((time.time() - t0) * 1000, 1)})
            except Exception as e:  # noqa: BLE001
                LOG.exception("ошибка перезагрузки индекса")
                self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})
            return
        if path == "/dups":
            try:
                body = self._read_json()
                t0 = time.time()
                out = duplicates(float(body.get("threshold") or 0.995),
                                 int(body.get("min_group") or 2),
                                 body.get("limit", 200),
                                 body.get("offset", 0))
                out["ms"] = round((time.time() - t0) * 1000, 1)
                self._send(200, out)
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                LOG.exception("ошибка поиска дубликатов")
                self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})
            return
        if path == "/similar":
            try:
                body = self._read_json()
                t0 = time.time()
                out = similar(int(body.get("id") or 0),
                              body.get("k", 60), body.get("offset", 0))
                out["ms"] = round((time.time() - t0) * 1000, 1)
                self._send(200, out)
            except LookupError as e:
                self._send(404, {"error": str(e)})
            except ValueError as e:
                self._send(400, {"error": str(e)})
            except Exception as e:  # noqa: BLE001
                LOG.exception("ошибка поиска похожих")
                self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})
            return
        if path != "/search":
            self._send(404, {"error": "not found"})
            return
        try:
            body = self._read_json()
            t0 = time.time()
            out = search(body.get("q", ""), body.get("k", 60), body.get("offset", 0))
            out["ms"] = round((time.time() - t0) * 1000, 1)
            self._send(200, out)
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            LOG.exception("ошибка поиска")
            self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})


def main() -> None:
    ap = argparse.ArgumentParser(description="поиск по смыслу в фототеке")
    ap.add_argument("--port", type=int, default=8092)
    # 0.0.0.0 значит "пусти всех в сети". По умолчанию слушаем только себя:
    # наружу сервис выставляется явным адресом (юнит systemd) и с секретом.
    ap.add_argument("--host", default=os.environ.get("SEARCH_HOST", "127.0.0.1"))
    ap.add_argument("--db", default=os.environ.get(
        "SEMANTIC_DB", "/home/vovten/data/semantic/semantic.db"))
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if a.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S")

    if not os.path.isfile(a.db):
        raise SystemExit("не найден %s" % a.db)

    load_index(a.db)
    load_model()

    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    if a.host not in ("127.0.0.1", "localhost", "::1") and not Handler.TOKEN:
        LOG.warning("SEARCH_TOKEN не задан, а сервис слушает %s — "
                    "доступен всем в сети", a.host)
    LOG.info("слушаю %s:%d", a.host, a.port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        LOG.info("остановлен")
    finally:
        srv.server_close()


if __name__ == "__main__":
    sys.exit(main())
