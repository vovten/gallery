import os, time, resource, glob
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
os.environ.setdefault("INSIGHTFACE_HOME", os.path.join(DATA, "models/insightface"))

import numpy as np
from insightface.app import FaceAnalysis
from PIL import Image, ImageOps
import pillow_heif


pillow_heif.register_heif_opener()


def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


for det in (640, 320):
    app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"],
                       providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(det, det))
    paths = sorted(glob.glob("/tmp/photos/*"))
    embs, meta = [], []
    t0 = time.time()
    for p in paths:
        try:
            im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
        except Exception:
            continue
        bgr = np.array(im)[:, :, ::-1].copy()
        for f in app.get(bgr):
            if f.det_score < 0.5:
                continue
            e = f.embedding
            embs.append(e / np.linalg.norm(e))
            meta.append((os.path.basename(p), float(f.det_score)))
    dt = time.time() - t0
    E = np.stack(embs)
    print(f"det={det}: {len(paths)} imgs -> {len(embs)} faces in {dt:.1f}s ({len(paths)/dt:.2f} img/s), peakRSS {peak():.0f} MB")

    S = E @ E.T
    np.fill_diagonal(S, -1)
    # распределение похожестей: если есть «свои», будет бимодальность
    vals = S[S > -1].ravel()
    print(f"   sim: mean={vals.mean():.3f} p50={np.percentile(vals,50):.3f} "
          f"p95={np.percentile(vals,95):.3f} p99={np.percentile(vals,99):.3f} max={vals.max():.3f}")
    # сколько пар выше порогов
    for th in (0.4, 0.5, 0.6):
        n = int((vals > th).sum() // 2)
        print(f"   pairs > {th}: {n}")
    del app
    import gc; gc.collect()
