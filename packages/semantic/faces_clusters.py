import os, time, glob
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
os.environ.setdefault("INSIGHTFACE_HOME", os.path.join(DATA, "models/insightface"))

import numpy as np
from insightface.app import FaceAnalysis
from PIL import Image, ImageOps
import pillow_heif


pillow_heif.register_heif_opener()

app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"],
                   providers=["CPUExecutionProvider"])
app.prepare(ctx_id=-1, det_size=(640, 640))

paths = sorted(glob.glob("/tmp/photos/*"))


def run(maxside=None):
    embs, meta = [], []
    t0 = time.time()
    for p in paths:
        try:
            im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
        except Exception:
            continue
        if maxside:
            im.thumbnail((maxside, maxside), Image.LANCZOS)
        bgr = np.array(im)[:, :, ::-1].copy()
        for f in app.get(bgr):
            if f.det_score < 0.5:
                continue
            e = f.embedding
            embs.append(e / np.linalg.norm(e))
            meta.append((p, f.bbox.astype(int), float(f.det_score), im.size))
    return np.stack(embs) if embs else np.zeros((0, 512)), meta, time.time() - t0


for tag, ms in (("original", None), ("preview1600", 1600), ("thumb400", 400)):
    E, meta, dt = run(ms)
    print(f"{tag}: {len(E)} faces in {dt:.1f}s ({len(paths)/dt:.2f} img/s)")
    if len(E) < 2:
        continue
    S = E @ E.T
    np.fill_diagonal(S, -1)
    v = S[S > -1].ravel()
    print(f"   p50={np.percentile(v,50):.3f} p95={np.percentile(v,95):.3f} max={v.max():.3f}")

    # жадная кластеризация
    for th in (0.45, 0.5, 0.55):
        n = len(E)
        label = [-1] * n
        cur = 0
        for i in range(n):
            if label[i] >= 0:
                continue
            label[i] = cur
            for j in range(i + 1, n):
                if label[j] < 0 and S[i][j] >= th:
                    label[j] = cur
            cur += 1
        sizes = np.bincount([l for l in label])
        big = sorted([s for s in sizes if s >= 3], reverse=True)
        print(f"   th={th}: {cur} clusters, >=3 лиц: {len(big)}, sizes {big[:8]}")
