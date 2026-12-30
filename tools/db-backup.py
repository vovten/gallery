#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Бэкап базы галереи: gallery.db с NAS на PC.

Почему так, а не `cp gallery.db`:
  * база живёт в режиме WAL, и копирование файла на ходу даёт битый снимок;
  * `sqlite3.Connection.backup()` делает согласованную копию на живой базе —
    галерею останавливать не нужно (18 МБ копируются мгновенно);
  * на хосте NAS нет модуля sqlite3 для python3, зато он есть в контейнере,
    поэтому копию делает python внутри `gallery`.

Что получается:
  /Volume1/gallery/data/backups/          — 14 ежедневных (внутри контейнера /data)
  /Volume1/public/Бэкапы-галереи/         — те же 14, но на шаре (видно с PC)
  /Volume1/public/Бэкапы-галереи/weekly/  — 8 недельных, по понедельникам
  ~/Бэкапы-галереи/                       — последний снимок на PC

Запуск: python3 tools/db-backup.py [--dry-run] [--keep N]
Пароль SSH к NAS: ~/.config/gallery/nas.pass (chmod 600) или $NAS_PASS.
"""
import argparse
import base64
import datetime
import json
import os
import subprocess
import sys

import paramiko

HOST = "192.168.1.51"
PORT = 9222
USER = "ananas"
DOCKER = "/Volume1/@apps/DockerEngine/dockerd/bin/docker"
PUBLIC = "/Volume1/public/Бэкапы-галереи"
LOCAL = os.path.expanduser("~/Бэкапы-галереи")
PASS_FILE = os.path.expanduser("~/.config/gallery/nas.pass")

# Что выполняется внутри контейнера: копия + проверка целостности + чистка.
INNER = r'''
import datetime, json, os, sqlite3, sys

keep_days = int(sys.argv[1])
src_path = "/data/gallery.db"
dst_dir = "/data/backups"
os.makedirs(dst_dir, exist_ok=True)
day = datetime.date.today().isoformat()
name = "gallery-%s.db" % day
dst_path = os.path.join(dst_dir, name)

if os.path.exists(dst_path):
    os.unlink(dst_path)

src = sqlite3.connect("file:%s?mode=ro" % src_path, uri=True)
dst = sqlite3.connect(dst_path)
src.backup(dst)
dst.close()
src.close()

# Проверка: битый бэкап хуже отсутствия бэкапа — о нём узнают в час беды.
chk = sqlite3.connect(dst_path)
integrity = chk.execute("PRAGMA integrity_check").fetchone()[0]
tables = chk.execute(
    "SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
photos = chk.execute("SELECT count(*) FROM photos").fetchone()[0]
chk.close()
size = os.path.getsize(dst_path)
if integrity != "ok":
    print(json.dumps({"error": "integrity: %s" % integrity}))
    sys.exit(2)

# Чистка: оставляем keep_days самых свежих ежедневных.
files = sorted(f for f in os.listdir(dst_dir) if f.startswith("gallery-")
               and f.endswith(".db"))
for old in files[:-keep_days]:
    os.unlink(os.path.join(dst_dir, old))

print(json.dumps({"name": name, "size": size, "photos": photos,
                  "tables": tables, "kept": len(files[-keep_days:]),
                  "integrity": integrity}))
'''


def nas_password():
    pw = os.environ.get("NAS_PASS", "").strip()
    if pw:
        return pw
    try:
        with open(PASS_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        sys.exit("нет пароля: положите его в %s или задайте $NAS_PASS" % PASS_FILE)


class Nas(object):
    def __init__(self):
        self.t = paramiko.Transport((HOST, PORT))
        self.t.connect(username=USER, password=nas_password())

    def sh(self, cmd, timeout=180):
        ch = self.t.open_session()
        ch.settimeout(timeout)
        ch.exec_command(cmd + " 2>&1")
        out = ch.makefile("rb").read().decode("utf-8", "replace")
        code = ch.recv_exit_status()
        ch.close()
        return code, out.strip()

    def close(self):
        self.t.close()


def container_python(script, args=()):
    """Передаём скрипт base64 — кавычки и юникод в путях не мешают."""
    b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
    tail = " ".join(str(a) for a in args)
    return '%s exec gallery python3 -c "import base64;exec(base64.b64decode(\'%s\'))" %s' % (
        DOCKER, b64, tail)


def pull_latest(keep):
    """Забрать самый свежий готовый снимок с шары — без работы на NAS.

    Нужно, когда расписание живёт на самом NAS: PC только держит копию,
    чтобы база пережила потерю самого сервера.
    """
    share = "//%s/public" % HOST
    r = subprocess.run(
        ["smbclient", "-N", share, "-c", 'cd "Бэкапы-галереи"; ls gallery-*.db'],
        capture_output=True)
    if r.returncode != 0:
        sys.exit("не прочитал шару: %s" % r.stderr.decode("utf-8", "replace")[-300:])
    names = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        for part in line.split():
            if part.startswith("gallery-") and part.endswith(".db"):
                names.append(part)
    if not names:
        sys.exit("на шаре нет ни одного снимка")
    name = sorted(set(names))[-1]

    os.makedirs(LOCAL, exist_ok=True)
    dst = os.path.join(LOCAL, name)
    r = subprocess.run(
        ["smbclient", "-N", share, "-c",
         'cd "Бэкапы-галереи"; lcd "%s"; get "%s"' % (LOCAL, name)],
        capture_output=True)
    if r.returncode != 0:
        sys.exit("не скачал: %s" % r.stderr.decode("utf-8", "replace")[-300:])
    print("на PC: %s (%.1f МБ)" % (dst, os.path.getsize(dst) / 1048576.0))

    files = sorted(f for f in os.listdir(LOCAL)
                   if f.startswith("gallery-") and f.endswith(".db"))
    for old in files[:-keep]:
        os.unlink(os.path.join(LOCAL, old))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=14, help="сколько ежедневных хранить")
    ap.add_argument("--weekly-keep", type=int, default=8)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--pull-only", action="store_true",
                    help="не делать снимок на NAS, только забрать последний готовый")
    args = ap.parse_args()

    if args.pull_only:
        pull_latest(args.keep)
        return

    today = datetime.date.today()
    nas = Nas()
    try:
        code, out = nas.sh(container_python(INNER, (args.keep,)))
        if code != 0:
            sys.exit("бэкап не сделан: %s" % out[-400:])
        info = json.loads(out.splitlines()[-1])
        name = info["name"]
        print("сделан %s, %.1f МБ, фото %d, таблиц %d, целостность %s" % (
            name, info["size"] / 1048576.0, info["photos"], info["tables"],
            info["integrity"]))
        if args.dry_run:
            print("dry-run: дальше не копирую")
            return

        # 1) на шару public — переживёт порчу файла в data/
        nas.sh("mkdir -p '%s'" % PUBLIC)
        code, out = nas.sh("%s cp gallery:/data/backups/%s '%s/%s'" % (
            DOCKER, name, PUBLIC, name))
        if code != 0:
            sys.exit("не скопировал на шару: %s" % out[-300:])

        # 2) недельный снимок по понедельникам
        weekly = ""
        if today.weekday() == 0:
            nas.sh("mkdir -p '%s/weekly'" % PUBLIC)
            wk = "gallery-%s.db" % today.isoformat()
            nas.sh("cp '%s/%s' '%s/weekly/%s'" % (PUBLIC, name, PUBLIC, wk))
            nas.sh("ls -1t '%s/weekly'/*.db | tail -n +%d | xargs -r rm -f" % (
                PUBLIC, args.weekly_keep + 1))
            weekly = wk
            print("недельный снимок: %s" % wk)

        # 3) чистка на шаре — те же 14
        nas.sh("ls -1t '%s'/*.db | tail -n +%d | xargs -r rm -f" % (
            PUBLIC, args.keep + 1))
    finally:
        nas.close()

    # 4) копия на PC: через SMB (SFTP на NAS выключен)
    os.makedirs(LOCAL, exist_ok=True)
    dst = os.path.join(LOCAL, name)
    r = subprocess.run(
        ["smbclient", "-N", "//%s/public" % HOST, "-c",
         'cd "Бэкапы-галереи"; lcd "%s"; get "%s"' % (LOCAL, name)],
        capture_output=True)
    if r.returncode != 0:
        print("PC-копия не удалась: %s" % r.stderr.decode("utf-8", "replace")[-300:])
    else:
        got = os.path.getsize(dst) if os.path.exists(dst) else 0
        print("на PC: %s (%.1f МБ)" % (dst, got / 1048576.0))
        # старые локальные снимки тоже режем
        files = sorted(f for f in os.listdir(LOCAL)
                       if f.startswith("gallery-") and f.endswith(".db"))
        for old in files[:-args.keep]:
            os.unlink(os.path.join(LOCAL, old))


if __name__ == "__main__":
    main()
