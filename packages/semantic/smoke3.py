import os, time, torch
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))
torch.set_num_threads(6)

from transformers import SiglipModel, AutoProcessor
from PIL import Image
import torch.nn.functional as F

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

mid = "google/siglip2-base-patch16-224"
t0 = time.time()
model = SiglipModel.from_pretrained(mid, dtype=torch.float32).eval()
proc = AutoProcessor.from_pretrained(mid)
print(f"load: {time.time()-t0:.1f}s  class={model.__class__.__name__}")
print("params:", round(sum(p.numel() for p in model.parameters()) / 1e6, 1), "M")


def tfeat(texts):
    inp = proc(text=texts, padding="max_length", truncation=True, return_tensors="pt")
    with torch.no_grad():
        o = model.get_text_features(**inp)
    v = o if torch.is_tensor(o) else o.pooler_output
    return F.normalize(v, dim=-1)


def ifeat(imgs):
    inp = proc(images=imgs, return_tensors="pt")
    with torch.no_grad():
        o = model.get_image_features(**inp)
    v = o if torch.is_tensor(o) else o.pooler_output
    return F.normalize(v, dim=-1)


img = Image.new("RGB", (640, 480), (120, 160, 200))
tv = tfeat(["собака на пляже", "a dog on the beach", "красный автомобиль"])
print("text:", tuple(tv.shape), "dtype", tv.dtype, "norm", float(tv.norm(dim=-1)[0]))
iv = ifeat(img)
print("image:", tuple(iv.shape), "norm", float(iv.norm(dim=-1)[0]))

print("cos(ru,en) same meaning:", round(float(F.cosine_similarity(tv[0], tv[1], dim=0)), 4))
print("cos(собака,машина):    ", round(float(F.cosine_similarity(tv[0], tv[2], dim=0)), 4))
