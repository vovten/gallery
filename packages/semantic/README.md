# gallery-semantic

Indexers that run on the PC, not on the NAS: the container has neither the RAM for
torch nor the CPU to keep up.

| Script | Unit | What it does |
|---|---|---|
| `auto_index.py` | `gallery-index.timer`, every 10 min | embeds new photos (SigLIP 2 image tower) into `semantic.db` |
| `video_index.py` | `gallery-video-index.timer`, every 15 min | cuts 3 frames per clip (15/50/85 %) and embeds them |
| `faces_regular.py` | `faces-regular.timer`, every 2 h | detects faces, clusters them, renames clusters from `name_form` |
| `refresh_index.py` | manual | rebuilds the whole photo index |
| `backfill.py` | manual | one-off backfill of missing embeddings |

Frames are cut on the NAS (`gallery` container, ffmpeg) because pulling 258 GB of video
over the network for three stills per clip makes no sense.

## State

- `semantic.db` — `photo_vec`, `video_vec` (vec0 virtual tables), `video_done`,
  `face_*`, `doc_flags`, `trash_flags`, `doc_label`. Shared with `gallery-search`.
- `models/` — ~1.5 GB of weights (SigLIP 2, insightface buffalo_l).
- `tmp/`, `renders/` — scratch space; safe to delete, they grow again.

Paths are resolved through `~/projects/gallery-semantic`, a symlink into this directory,
so the systemd units and the scripts keep working after the move to `packages/`.

## Install

Not a workspace member: `torch==2.16.0+cpu` plus `transformers`, `insightface`,
`onnxruntime` and `opencv-python` would make the shared lock unusable. The environment
lives in `.venv` inside this directory:

```bash
python3 -m venv .venv
.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install transformers insightface onnxruntime opencv-python \
    numpy pillow pillow-heif paramiko
```

## Dependencies

`numpy`, `torch`, `transformers`, `insightface`, `onnxruntime`, `opencv-python`,
`pillow`, `pillow-heif`, `paramiko` (moves finished backups to the NAS).
