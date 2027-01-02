#!/usr/bin/env python3
"""Автодогон семантического индекса: новые фото -> вектора -> /reload.

Запускается таймером каждые 10 минут. Если новых фото нет — тихо выходит,
ничего не грузя (модель SigLIP и InsightFace поднимаются только когда есть
работа). Этапы backfill.py идемпотентны, прерывание не ломает прогресс.

Переменные окружения:
  AUTO_LIMIT   сколько фото обрабатывать за прогон (по умолчанию 200)
  AUTO_SEARCH  адрес сервиса поиска (по умолчанию http://127.0.0.1:8092)
"""
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.request

CODE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
PY = os.path.join(CODE, ".venv/bin/python")
DB = os.path.join(BASE, "semantic.db")
PHOTOS_JSON = os.path.join(BASE, "photos_index.json")
LOG = os.path.join(BASE, "logs_auto.log")

LIMIT = int(os.environ.get("AUTO_LIMIT", "200"))
SEARCH = os.environ.get("AUTO_SEARCH", "http://127.0.0.1:8092").rstrip("/")
LOCK = "/tmp/gallery-autoindex.lock"


def log(*a):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(str(x) for x in a))
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def pending():
    """Что именно осталось сделать по каждому этапу.

    Считать по vec_done одного мало: часть фото уже отрендерена и обработана
    лицами, но без вектора — тогда fetch/fаces прогонять бессмысленно (и
    старое stage_fetch падало на пустом списке с range() arg 3).
    """
    conn = sqlite3.connect(DB, timeout=60)
    face = {r[0] for r in conn.execute("select photo_id from face_done")}
    pend_faces = {r[0] for r in conn.execute(
        "select photo_id from face_done where n_faces = -1")}
    vec = {r[0] for r in conn.execute("select photo_id from vec_done")}
    conn.close()
    with open(PHOTOS_JSON) as f:
        photos = [p["id"] for p in json.load(f)]
    r400 = os.path.join(BASE, "renders/400")
    return {
        "fetch": [p for p in photos if p not in face],
        "faces": [p for p in pend_faces],
        # vec без 400px-рендера всё равно ничего не сделает (так висят ~25
        # битых/огромных файлов) — не будим модель каждый прогон зря
        "vec": [p for p in photos if p not in vec
                and os.path.isfile(os.path.join(r400, "%d.jpg" % p))],
    }


def run(stage):
    r = subprocess.run([PY, "backfill.py", stage, "--limit", str(LIMIT)],
                       cwd=CODE, capture_output=True, text=True)
    tail = [ln for ln in (r.stdout or "").splitlines() if ln.strip()][-1:]
    log("%s: rc=%d %s" % (stage, r.returncode, tail[0] if tail else ""))
    if r.returncode != 0 and r.stderr:
        log("%s stderr: %s" % (stage, r.stderr.strip()[-500:]))
    return r.returncode


def reload_index():
    req = urllib.request.Request(SEARCH + "/reload", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            log("reload: %s" % r.read().decode("utf-8", "replace"))
    except Exception as e:  # noqa: BLE001
        log("reload FAIL: %s: %s" % (type(e).__name__, e))


def main():
    fd = open(LOCK, "w")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0

    rc = subprocess.run(["/usr/bin/python3", "refresh_index.py"], cwd=CODE,
                        capture_output=True, text=True)
    for ln in (rc.stdout or "").splitlines():
        log(ln)
    if rc.returncode != 0:
        log("refresh FAIL: %s" % (rc.stderr or "").strip()[-500:])
        return 1

    todo = pending()
    if not any(todo.values()):
        return 0
    log("к обработке: fetch=%d faces=%d vec=%d (лимит %d)" % (
        len(todo["fetch"]), len(todo["faces"]), len(todo["vec"]), LIMIT))

    before = time.time()
    for stage in ("fetch", "faces", "vec"):
        if not todo[stage]:
            continue
        if run(stage) != 0:
            log("остановился на этапе %s" % stage)
            return 1
    log("готово за %.0f с" % (time.time() - before))
    reload_index()
    return 0


if __name__ == "__main__":
    sys.exit(main())
