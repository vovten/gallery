import os, glob, torch, textwrap
os.environ.setdefault("HF_HOME", os.path.join(DATA, "models"))
torch.set_num_threads(6)

from transformers import SiglipModel, AutoProcessor
from PIL import Image, ImageOps, ImageDraw, ImageFont
import torch.nn.functional as F
import pillow_heif

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

pillow_heif.register_heif_opener()

mid = "google/siglip2-base-patch16-224"
model = SiglipModel.from_pretrained(mid, dtype=torch.float32).eval()
proc = AutoProcessor.from_pretrained(mid)
paths = sorted(glob.glob("/tmp/photos/*"))


def load(p):
    im = Image.open(p)
    im = ImageOps.exif_transpose(im)
    return im.convert("RGB")


def embed_images(ps, bs=8):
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


def embed_text(q):
    inp = proc(text=[q], padding="max_length", truncation=True, return_tensors="pt")
    with torch.no_grad():
        o = model.get_text_features(**inp)
    v = o if torch.is_tensor(o) else o.pooler_output
    return F.normalize(v, dim=-1)


V = embed_images(paths)
QUERIES = ["собака", "кошка", "машина", "еда", "море", "снег", "цветы", "ребёнок"]

TH, TW = 200, 200
COLS = 5
sheet = Image.new("RGB", (COLS * TW, len(QUERIES) * (TH + 24)), (255, 255, 255))
dr = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 18)
except Exception:
    font = ImageFont.load_default()

for r, q in enumerate(QUERIES):
    tv = embed_text(q)
    sims = (V @ tv.T).squeeze(-1)
    top = torch.topk(sims, COLS)
    y = r * (TH + 24)
    dr.text((6, y + 2), f"{q}   top cos={top.values[0]:.3f}", fill=(180, 0, 0), font=font)
    for c, idx in enumerate(top.indices.tolist()):
        im = load(paths[idx]).resize((TW, TH))
        sheet.paste(im, (c * TW, y + 24))

sheet.save("/tmp/quality_grid.jpg", quality=88)
print("saved /tmp/quality_grid.jpg", sheet.size)
