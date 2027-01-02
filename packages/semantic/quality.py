import os, sys, time, torch, glob
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))
torch.set_num_threads(6)

from transformers import SiglipModel, AutoProcessor
from PIL import Image, ImageOps
import torch.nn.functional as F
import pillow_heif

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

pillow_heif.register_heif_opener()

mid = "google/siglip2-base-patch16-224"
model = SiglipModel.from_pretrained(mid, dtype=torch.float32).eval()
proc = AutoProcessor.from_pretrained(mid)

paths = sorted(glob.glob("/tmp/photos/*"))
print("photos:", len(paths))


def load(p):
    im = Image.open(p)
    im = ImageOps.exif_transpose(im)
    return im.convert("RGB")


def embed_images(paths, bs=8):
    vecs = []
    for i in range(0, len(paths), bs):
        batch = paths[i:i + bs]
        imgs = []
        for p in batch:
            try:
                imgs.append(load(p))
            except Exception as e:
                print("bad", os.path.basename(p), type(e).__name__)
                imgs.append(Image.new("RGB", (224, 224), (0, 0, 0)))
        inp = proc(images=imgs, return_tensors="pt")
        with torch.no_grad():
            o = model.get_image_features(**inp)
        v = o if torch.is_tensor(o) else o.pooler_output
        vecs.append(F.normalize(v, dim=-1))
    return torch.cat(vecs)


def embed_text(q):
    inp = proc(text=[q], padding="max_length", truncation=True, return_tensors="pt")
    with torch.no_grad():
        o = model.get_text_features(**inp)
    v = o if torch.is_tensor(o) else o.pooler_output
    return F.normalize(v, dim=-1)


t0 = time.time()
V = embed_images(paths)
print(f"embedded {len(paths)} in {time.time()-t0:.1f}s -> {len(paths)/(time.time()-t0):.1f} img/s")

QUERIES = [
    "собака", "кошка", "человек", "ребёнок", "машина", "дом", "еда", "море",
    "цветы", "снег", "закат", "здание",
]
for q in QUERIES:
    tv = embed_text(q)
    sims = (V @ tv.T).squeeze(-1)
    top = torch.topk(sims, 5)
    names = [os.path.basename(paths[i]) for i in top.indices.tolist()]
    print(f"\n[{q}]")
    for s, n in zip(top.values.tolist(), names):
        print(f"   {s:.3f}  {n[:60]}")
