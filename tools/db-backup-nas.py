#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ежедневный бэкап gallery.db на самом NAS (запускается кроном).

Почему скрипт на хосте, а копия — в контейнере:
  * у хостового python3 нет модуля sqlite3 (в TOS он собран без него);
  * в контейнере `gallery` python3 3.46 с sqlite3;
  * база в режиме WAL, поэтому копируем через Connection.backup(), а не `cp`:
    копия файла на живой базе получается битой.

Что делает:
  1. снимок /data/backups/gallery-ГГГГ-ММ-ДД.db внутри контейнера + integrity_check;
  2. держит 14 ежедневных;
  3. копирует снимок на шару /Volume1/public/Бэкапы-галереи/ (переживёт порчу data/);
  4. по понедельникам кладёт недельный в .../weekly/ и держит 8 штук.

Запуск: /usr/bin/python3 /Volume1/gallery/db-backup-nas.py [--keep N] [--dry-run]
Крон: 30 4 * * * (см. `crontab -l` пользователя ananas).
"""
import argparse
import base64
import datetime
import json
import os
import shutil
import subprocess
import sys

DOCKER = "/Volume1/@apps/DockerEngine/dockerd/bin/docker"
PUBLIC = "/Volume1/public/Бэкапы-галереи"
CONTAINER_BACKUPS = "/Volume1/gallery/data/backups"

INNER = r'''
import datetime, json, os, sqlite3, sys, glob

keep = int(sys.argv[1])
srcp = "/data/gallery.db"
dstdir = "/data/backups"
os.makedirs(dstdir, exist_ok=True)
name = "gallery-%s.db" % datetime.date.today().isoformat()
dstp = os.path.join(dstdir, name)
if os.path.exists(dstp):
    os.unlink(dstp)

src = sqlite3.connect("file:%s?mode=ro" % srcp, uri=True)
dst = sqlite3.connect(dstp)
src.backup(dst)
dst.close()
src.close()

chk = sqlite3.connect(dstp)
integrity = chk.execute("PRAGMA integrity_check").fetchone()[0]
photos = chk.execute("SELECT count(*) FROM photos").fetchone()[0]
tables = chk.execute(
    "SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
chk.close()
if integrity != "ok":
    print(json.dumps({"error": "integrity: %s" % integrity}))
    sys.exit(2)

files = sorted(os.path.basename(p) for p in glob.glob(dstdir + "/gallery-*.db"))
for old in files[:-keep]:
    os.unlink(os.path.join(dstdir, old))
print(json.dumps({"name": name, "size": os.path.getsize(dstp),
                  "photos": photos, "tables": tables, "integrity": integrity}))
'''


def run(cmd, timeout=300):
    r = subprocess.run(cmd, shell=True, capture_output=True, timeout=timeout)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def prune(dirpath, keep, pattern="gallery-*.db"):
    import glob
    files = sorted(glob.glob(os.path.join(dirpath, pattern)))
    for old in files[:-keep]:
        os.unlink(old)
    return len(files[-keep:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=14)
    ap.add_argument("--weekly-keep", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    b64 = base64.b64encode(INNER.encode("utf-8")).decode("ascii")
    cmd = ("%s exec gallery python3 -c \"import base64;"
           "exec(base64.b64decode('%s'))\" %d" % (DOCKER, b64, args.keep))
    code, out = run(cmd)
    if code != 0:
        sys.exit("бэкап не сделан: %s" % out[-400:])
    info = json.loads(out.splitlines()[-1])
    name = info["name"]
    print("%s сделан: %.1f МБ, фото %d, целостность %s" % (
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        info["size"] / 1048576.0, info["photos"], info["integrity"]))
    if args.dry_run:
        return

    os.makedirs(PUBLIC, exist_ok=True)
    shutil.copy2(os.path.join(CONTAINER_BACKUPS, name),
                 os.path.join(PUBLIC, name))

    if datetime.date.today().weekday() == 0:
        wkdir = os.path.join(PUBLIC, "weekly")
        os.makedirs(wkdir, exist_ok=True)
        shutil.copy2(os.path.join(PUBLIC, name), os.path.join(wkdir, name))
        kept = prune(wkdir, args.weekly_keep)
        print("недельный снимок: %s (хранится %d)" % (name, kept))

    kept = prune(PUBLIC, args.keep)
    print("на шаре %d ежедневных" % kept)


if __name__ == "__main__":
    main()
