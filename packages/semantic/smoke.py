import os, time, torch
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))
torch.set_num_threads(6)

t0 = time.time()
from transformers import AutoModel, AutoProcessor
mid = "google/siglip2-base-patch16-224"
model = AutoModel.from_pretrained(mid, dtype=torch.float32)
model.eval()
proc = AutoProcessor.from_pretrained(mid)
print(f"load: {time.time()-t0:.1f}s")

print("model class:", model.__class__.__name__)
print("params:", sum(p.numel() for p in model.parameters()) / 1e6, "M")

from PIL import Image

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
img = Image.new("RGB", (640, 480), (120, 160, 200))

for texts in (["собака на пляже"], ["a dog on the beach"], ["собака на пляже", "красная машина", "закат над морем"]):
    inp = proc(text=texts, padding="max_length", truncation=True, return_tensors="pt")
    with torch.no_grad():
        out = model.get_text_features(**inp)
    print(f"text {len(texts)} -> {tuple(out.shape)}  t={time.time()-t0:.1f}s")

inp = proc(images=img, return_tensors="pt")
with torch.no_grad():
    out = model.get_image_features(**inp)
print("image ->", tuple(out.shape))
print("dtype:", out.dtype, "norm:", float(out.norm(dim=-1)[0]))
