"""Экспорт кластеров лиц — ИСПРАВЛЕННАЯ нормировка, С СОХРАНЕНИЕМ исходных id.

Ключевая правка: bbox посчитаны InsightFace на превью 1600px, а прежний экспорт
делил их на размеры ОРИГИНАЛА. Доли выходили в 1.5–2.9 раза меньше нужных —
кроп уезжал в левый верхний угол и показывал не лицо (проверено: детектор
находил лицо в 50% таких кропов против 98% с правильными долями).

id кластеров НЕ перенумеровываются: к ним привязаны имена в face_cluster.name
и псевдонимы в face_alias. Кластер без единого годного лица просто не попадает
в выгрузку, и импорт его удалит.
"""
import os, pickle, sqlite3
import numpy as np
from PIL import Image

import pillow_heif

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
pillow_heif.register_heif_opener()

SEM = os.path.join(DATA, "semantic.db")
OUT = "/home/vovten/.openclaw/workspace/out"
R1600 = os.path.join(DATA, "renders/1600")

MIN_DET = 0.55
MIN_AREA = 0.0015
ASPECT_MIN, ASPECT_MAX = 0.5, 2.0

gs = sorted(pickle.load(open("/tmp/face_greedy_055.pkl", "rb")), key=len, reverse=True)
ids = np.load("/tmp/face_ids.npy")

c = sqlite3.connect(SEM); c.row_factory = sqlite3.Row
meta = {r["id"]: (r["photo_id"], r["x1"], r["y1"], r["x2"], r["y2"], r["score"])
        for r in c.execute("SELECT id, photo_id, x1,y1,x2,y2, score FROM faces")}

g = sqlite3.connect("/tmp/live_gallery.db"); g.row_factory = sqlite3.Row
dims = {r["id"]: (r["w"] or 0, r["h"] or 0) for r in g.execute("SELECT id,w,h FROM photos")}
named_old = {r["id"]: r["name"] for r in g.execute("SELECT id, name FROM face_cluster")}


def preview_size(w, h):
    s = min(1600.0 / w, 1600.0 / h, 1.0)
    return (max(1, int(round(w * s))), max(1, int(round(h * s))))


_DIM_CACHE = {}


def real_preview_size(pid, w, h):
    """Фактический размер файла превью.

    photos.w/h — размеры ДО EXIF-поворота, а превью рендерится уже повёрнутым.
    У 123 кластеров из 4462 это давало перепутанные стороны и кроп мимо лица.
    Читаем реальный файл; если его нет — откатываемся на расчёт.
    """
    if pid in _DIM_CACHE:
        return _DIM_CACHE[pid]
    path = os.path.join(R1600, "%d.jpg" % pid)
    if os.path.isfile(path):
        try:
            with Image.open(path) as im:
                size = im.size
        except Exception:
            size = preview_size(w, h)
    else:
        size = preview_size(w, h)
    _DIM_CACHE[pid] = size
    return size


cl_rows, mem_rows = [], []
skipped = {"nodim": 0, "det": 0, "area": 0, "aspect": 0, "empty": 0}

for cid, grp in enumerate(gs, start=1):   # cid = исходная нумерация
    best = None
    kept = 0
    for i in grp:
        fid = int(ids[i])
        pid, x1, y1, x2, y2, sc = meta[fid]
        w, h = dims.get(pid, (0, 0))
        if not (w and h):
            skipped["nodim"] += 1
            continue
        pw, ph = real_preview_size(pid, w, h)
        bw, bh = x2 - x1, y2 - y1
        if sc < MIN_DET:
            skipped["det"] += 1
            continue
        area = (bw * bh) / float(pw * ph)
        if area < MIN_AREA:
            skipped["area"] += 1
            continue
        if bh <= 0 or not (ASPECT_MIN <= (bw / bh) <= ASPECT_MAX):
            skipped["aspect"] += 1
            continue
        kept += 1
        quality = sc * 0.6 + min(1.0, area * 40) * 0.4
        if best is None or quality > best[0]:
            best = (quality, fid, pid, x1, y1, x2, y2, pw, ph)
        mem_rows.append((fid, cid, pid))
    if best is None:
        skipped["empty"] += 1
        continue
    _q, fid, pid, x1, y1, x2, y2, pw, ph = best
    cl_rows.append((cid, kept, fid, pid, x1 / pw, y1 / ph, x2 / pw, y2 / ph))

with open(OUT + "/face_clusters_fix.csv", "w") as f:
    for r in cl_rows:
        f.write("%d,%d,%d,%d,%.6f,%.6f,%.6f,%.6f\n" % r)
with open(OUT + "/face_members_fix.csv", "w") as f:
    for r in mem_rows:
        f.write("%d,%d,%d\n" % r)

sizes = np.array([r[1] for r in cl_rows])
kept_ids = {r[0] for r in cl_rows}
lost_named = [(cid, nm) for cid, nm in named_old.items() if nm and cid not in kept_ids]

print("кластеров:", len(cl_rows), " лиц:", len(mem_rows))
print(">=3:", int((sizes >= 3).sum()), " >=20:", int((sizes >= 20).sum()),
      " >=100:", int((sizes >= 100).sum()))
print("отброшено:", skipped)
print("именованных было:", sum(1 for v in named_old.values() if v))
print("именованных потеряно бы:", len(lost_named), lost_named[:12])
