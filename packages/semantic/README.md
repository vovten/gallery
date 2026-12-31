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

## Where the data lives

Code stays in this directory, data does not: 42 GB of scratch and models used to sit
next to the sources and made the repository impossible to clone. The scripts resolve
data paths through `DATA = $SEMANTIC_DATA` (default `/home/vovten/data/semantic`):

| Path | What | Size |
|---|---|---|
| `$SEMANTIC_DATA/semantic.db` | `photo_vec`, `video_vec` (vec0), `video_done`, `face_*`, `doc_flags`, `trash_flags`, `doc_label` — shared with `gallery-search` | 270 MB |
| `$SEMANTIC_DATA/models/` | SigLIP 2 weights (`HF_HOME`) | 1.5 GB |
| `$SEMANTIC_DATA/renders/` | 400 px and 1600 px stills used by the face pipeline | 6.7 GB |
| `$SEMANTIC_DATA/tmp/` | scratch; safe to delete, it grows again | 33 GB |

insightface keeps its own buffalo_l under `~/.insightface` (600 MB), unchanged.

Scripts are located through `CODE = dirname(__file__)`, so `cwd` for subprocesses is the
repository directory while all reads and writes go to `$SEMANTIC_DATA`.
`~/projects/gallery-semantic` is a symlink into this directory, which is why the systemd
units did not need a single edit.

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
