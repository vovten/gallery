#!/usr/bin/env python3
"""Обновляет локальный список фото из живого каталога галереи на NAS.

Забирает по SFTP gallery.db вместе с -wal и -shm: база в WAL-режиме, и без
хвостовых файлов последние добавленные фото в копии не видны. Пересобирает
photos_index.json в формате, который ждёт backfill.py: [{"id","path","size"}].
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile

import paramiko

CODE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"
PHOTOS_JSON = os.path.join(BASE, "photos_index.json")
VIDEOS_JSON = os.path.join(BASE, "videos_index.json")
NAS = ("192.168.1.51", 9222, "ananas", "MolotAn23")
REMOTE_DIR = "/Volume1/gallery/data"
FILES = ("gallery.db", "gallery.db-wal", "gallery.db-shm")


def fetch_db(tmpdir):
    """Читаем через exec-cat, а не SFTP: sftp-сервер на 9333 не показывает
    /Volume1/User, а через 9222 виден весь том (так же качает и backfill.py)."""
    t = paramiko.Transport(NAS[:2])
    t.connect(username=NAS[2], password=NAS[3])
    t.set_keepalive(15)
    try:
        for name in FILES:
            ch = t.open_session()
            ch.settimeout(120)
            ch.exec_command("cat '%s/%s'" % (REMOTE_DIR, name))
            f = ch.makefile("rb")
            got = 0
            with open(os.path.join(tmpdir, name), "wb") as out:
                while True:
                    b = f.read(1 << 20)
                    if not b:
                        break
                    out.write(b)
                    got += len(b)
            ch.close()
            if name == "gallery.db" and got == 0:
                raise SystemExit("refresh: не удалось прочитать gallery.db с NAS")
            if got == 0:
                os.unlink(os.path.join(tmpdir, name))
    finally:
        t.close()


def main():
    tmpdir = tempfile.mkdtemp(prefix="galdb-")
    try:
        fetch_db(tmpdir)
        conn = sqlite3.connect(os.path.join(tmpdir, "gallery.db"))
        rows = conn.execute(
            "select id, path, size, kind, dur from photos where err is null order by id"
        ).fetchall()
        conn.close()
        photos, videos = [], []
        for i, p, sz, kind, dur in rows:
            if (kind or "photo") == "video":
                # кадры для смыслового поиска лежат в кэше галереи по photo_id
                videos.append({"id": int(i), "path": p, "size": int(sz or 0),
                               "dur": float(dur or 0)})
            else:
                photos.append({"id": int(i), "path": p, "size": int(sz or 0)})
        try:
            old_n = len(json.load(open(PHOTOS_JSON)))
        except Exception:  # noqa: BLE001
            old_n = -1
        tmp = PHOTOS_JSON + ".tmp"
        with open(tmp, "w") as f:
            json.dump(photos, f)
        os.replace(tmp, PHOTOS_JSON)
        tmp = VIDEOS_JSON + ".tmp"
        with open(tmp, "w") as f:
            json.dump(videos, f)
        os.replace(tmp, VIDEOS_JSON)
        if len(photos) != old_n:
            print("refresh: в каталоге %d фото (было %d)" % (len(photos), old_n))
        print("refresh: видео %d" % len(videos))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
