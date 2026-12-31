import os, time, resource, torch, glob
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))

from transformers import SiglipModel, AutoProcessor
from PIL import Image, ImageOps
import torch.nn.functional as F

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

mid = "google/siglip2-base-patch16-224"
paths = sorted(glob.glob("/tmp/photos/*"))[:24]


def peak():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def load(p):
    return ImageOps.exif_transpose(Image.open(p)).convert("RGB")


for dtype, name in ((torch.float32, "fp32"), (torch.bfloat16, "bf16")):
    torch.set_num_threads(6)
    t0 = time.time()
    m = SiglipModel.from_pretrained(mid, dtype=dtype).eval()
    proc = AutoProcessor.from_pretrained(mid)
    # прогрев
    inp = proc(images=[load(p) for p in paths[:2]], return_tensors="pt")
    inp = {k: (v.to(dtype) if v.is_floating_point() else v) for k, v in inp.items()}
    with torch.no_grad():
        m.get_image_features(**inp)
    rss_after_load = peak()
    bs, t1, n = 8, time.time(), 0
    for i in range(0, len(paths), bs):
        imgs = [load(p) for p in paths[i:i + bs]]
        inp = proc(images=imgs, return_tensors="pt")
        inp = {k: (v.to(dtype) if v.is_floating_point() else v) for k, v in inp.items()}
        with torch.no_grad():
            o = m.get_image_features(**inp)
        n += len(imgs)
    dt = time.time() - t1
    print(f"{name}: load {time.time()-t0:.1f}s  {n/dt:.2f} img/s  peakRSS {peak():.0f} MB (после загрузки {rss_after_load:.0f})")
    del m
    import gc; gc.collect()
