#!/bin/bash
# После основного прогона: пересчитать «битые» с поднятым MAX_IMAGE_PIXELS.
cd /home/vovten/projects/gallery-semantic || exit 1
while pgrep -f "chain.sh" > /dev/null; do sleep 60; done
.venv/bin/python - <<'PY'
import os
import sqlite3
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
c = sqlite3.connect(os.path.join(DATA, "semantic.db"))
n = c.execute("select count(*) from face_done where n_faces=0").fetchone()[0]
c.execute("delete from face_done where n_faces=0")
c.commit()
print("сброшено битых:", n, flush=True)
PY
.venv/bin/python backfill.py fetch --batch 60 --workers 2 >> logs_refetch.log 2>&1
.venv/bin/python backfill.py faces >> logs_refetch.log 2>&1
.venv/bin/python backfill.py vec >> logs_refetch.log 2>&1
echo "=== $(date +%H:%M:%S) refetch done" >> logs_refetch.log
