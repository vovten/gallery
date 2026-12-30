#!/usr/bin/env python3
"""Замер: сколько NAS тратит на SigLIP 2 (картинки + текстовая строка).

Ничего не пишет и не меняет — только меряет. Запуск:
  docker run --rm -v /Volume1/User:/photos/user:ro -v <hf>:/models:ro \
      -e HF_HOME=/models gallery-index:nas
"""
import glob
import os
import time

import torch
from PIL import Image, ImageOps
from transformers import SiglipModel, AutoProcessor

MID = os.environ.get("MODEL_ID", "google/siglip2-base-patch16-224")
N = int(os.environ.get("BENCH_N", "12"))
SIZE = 400

torch.set_num_threads(int(os.environ.get("T", "2")))
print("torch %s, потоков %d" % (torch.__version__, torch.get_num_threads()), flush=True)

t0 = time.time()
model = SiglipModel.from_pretrained(MID, dtype=torch.float32).eval()
proc = AutoProcessor.from_pretrained(MID)
print("модель загружена за %.1f с" % (time.time() - t0), flush=True)

paths = []
for pat in ("/photos/user/*/*.jpg", "/photos/user/*/*/*.jpg", "/photos/user/*.jpg"):
    paths.extend(glob.glob(pat))
paths = paths[:N]
print("файлов для замера: %d" % len(paths), flush=True)


def load(p):
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode != "RGB":
            im = im.convert("RGB")
        im.thumbnail((SIZE, SIZE), Image.LANCZOS)
        return im.copy()


t1 = time.time()
imgs = [load(p) for p in paths]
t_render = (time.time() - t1) / max(1, len(imgs))
print("рендер 400px: %.2f с/фото" % t_render, flush=True)

t2 = time.time()
bs = 4
enc = 0
with torch.no_grad():
    for i in range(0, len(imgs), bs):
        chunk = imgs[i:i + bs]
        inp = proc(images=chunk, return_tensors="pt")
        model.get_image_features(**inp)
        enc += len(chunk)
dt = time.time() - t2
print("кодирование: %d фото за %.1f с = %.2f с/фото (%.2f фото/с)"
      % (enc, dt, dt / max(1, enc), enc / max(1e-9, dt)), flush=True)

t3 = time.time()
q = "рыжий кот лежит на диване"
with torch.no_grad():
    tinp = proc(text=[q], return_tensors="pt", padding="max_length", truncation=True)
    model.get_text_features(**tinp)
print("текстовый запрос: %.0f мс" % ((time.time() - t3) * 1000), flush=True)

rss = 0
with open("/proc/self/status") as f:
    for ln in f:
        if ln.startswith("VmRSS"):
            rss = int(ln.split()[1]) / 1024
print("RSS процесса: %.0f МБ" % rss, flush=True)
print("ОЦЕНКА: 24k фото = %.1f ч" % (24300 * (dt / max(1, enc) + t_render) / 3600), flush=True)
