import os, glob, torch, re
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))
torch.set_num_threads(6)

from transformers import SiglipModel, AutoProcessor
from PIL import Image, ImageOps
import torch.nn.functional as F
import pillow_heif

pillow_heif.register_heif_opener()
mid = "google/siglip2-base-patch16-224"
model = SiglipModel.from_pretrained(mid, dtype=torch.float32).eval()
proc = AutoProcessor.from_pretrained(mid)
paths = sorted(glob.glob("/tmp/photos/*"))


def load(p):
    return ImageOps.exif_transpose(Image.open(p)).convert("RGB")


def emb_images(ps, bs=8):
    out = []
    for i in range(0, len(ps), bs):
        imgs = []
        for p in ps[i:i + bs]:
            try:
                imgs.append(load(p))
            except Exception:
                imgs.append(Image.new("RGB", (224, 224)))
        inp = proc(images=imgs, return_tensors="pt")
        with torch.no_grad():
            o = model.get_image_features(**inp)
        v = o if torch.is_tensor(o) else o.pooler_output
        out.append(F.normalize(v, dim=-1))
    return torch.cat(out)


def date_of(p):
    m = re.search(r"(20\d{6})", os.path.basename(p))
    return m.group(1) if m else None


V = emb_images(paths)
S = V @ V.T
S.fill_diagonal_(-1)

# для каждого фото: 5 ближайших, сколько из них с той же датой съёмки?
hits = tot = 0
for i, n in enumerate(paths):
    d = date_of(n)
    if not d:
        continue
    top = torch.topk(S[i], 5).indices.tolist()
    same = sum(1 for j in top if date_of(paths[j]) == d)
    hits += same
    tot += 5
print(f"image->image: {hits}/{tot} top-5 соседей с той же датой = {100*hits/tot:.0f}%")

# baseline: случайные пары с той же датой
import random

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
random.seed(0)
dates = [date_of(p) for p in paths]
rand_same = sum(1 for _ in range(2000) if random.choice(dates) == random.choice(dates) and random.choice(dates))
print(f"baseline случайного совпадения даты: ~{100*sum(1 for d in dates if d)/len(dates)/3:.1f}%")

print("\n=== примеры ближайших соседей ===")
for i in range(0, len(paths), 17):
    top = torch.topk(S[i], 4).indices.tolist()
    print(f"\n{os.path.basename(paths[i])}")
    for j in top:
        print(f"   {S[i][j]:.3f}  {os.path.basename(paths[j])}")
