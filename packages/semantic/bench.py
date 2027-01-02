import os, time, resource, torch
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))

from transformers import SiglipModel, AutoProcessor
from PIL import Image
import torch.nn.functional as F

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

mid = "google/siglip2-base-patch16-224"
model = SiglipModel.from_pretrained(mid, dtype=torch.float32).eval()
proc = AutoProcessor.from_pretrained(mid)


def peak_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


print(f"after load: peak RSS {peak_mb():.0f} MB")

# синтетические картинки разного размера — как реальные фото
imgs = [Image.new("RGB", (1600, 1200), (i * 7 % 255, i * 13 % 255, i * 29 % 255)) for i in range(64)]

for threads in (4, 6, 8, 12):
    torch.set_num_threads(threads)
    for bs in (8, 16, 32):
        batch = imgs[:bs]
        # прогрев
        ifeat = lambda b: model.get_image_features(**proc(images=b, return_tensors="pt"))
        with torch.no_grad():
            ifeat(batch[:2])
        t0 = time.time()
        n = 0
        for _ in range(3):
            with torch.no_grad():
                ifeat(batch)
            n += bs
        dt = time.time() - t0
        print(f"threads={threads:2} bs={bs:2}  {n/dt:5.2f} img/s  peak RSS {peak_mb():.0f} MB")
