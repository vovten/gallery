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


t0 = time.time()
app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"],
                   providers=["CPUExecutionProvider"])
app.prepare(ctx_id=-1, det_size=(640, 640))
print(f"load: {time.time()-t0:.1f}s  peakRSS {peak():.0f} MB")

paths = sorted(glob.glob("/tmp/photos/*"))
print("photos:", len(paths))

t1 = time.time()
n_img = 0
n_faces = 0
for p in paths:
    try:
        im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
    except Exception:
        continue
    bgr = np.array(im)[:, :, ::-1].copy()
    faces = app.get(bgr)
    n_img += 1
    n_faces += len(faces)
dt = time.time() - t1
print(f"processed {n_img} imgs, {n_faces} faces in {dt:.2f}s -> {n_img/dt:.2f} img/s, peakRSS {peak():.0f} MB")
if n_faces:
    f = faces[0]
    print("emb shape:", f.embedding.shape if hasattr(f, "embedding") else "none", "norm:", np.linalg.norm(f.embedding))
    print("bbox:", f.bbox.astype(int).tolist(), "det_score:", round(float(f.det_score), 3))
