"""Импорт исправленных кластеров лиц в живой gallery.db на NAS (v2).

Исправлено: в face_cluster НЕТ колонки с id обложки — обложка определяется
косвенно (photo_id + bbox). Прежняя попытка падала на лишнем биндинге.

Порядок:
  1. Бэкап face_cluster / face_member / face_alias в /data/face_backup_<ts>.json
  2. Замена кластеров; удаление кластеров без годных лиц
  3. Чистка осиротевших псевдонимов
  4. Контрольные числа + проверка сирот
"""
import base64
import paramiko

D = "/Volume1/@apps/docker/dockerd/bin/docker"
CL = "/home/vovten/.openclaw/workspace/out/face_clusters_fix.csv"
MEM = "/home/vovten/.openclaw/workspace/out/face_members_fix.csv"

prog = r'''
import json, sqlite3, time

CL = "/data/face_clusters_fix.csv"
MEM = "/data/face_members_fix.csv"
DB = "/data/gallery.db"

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row

ts = time.strftime("%Y%m%d_%H%M%S")
bak = "/data/face_backup_%s.json" % ts
data = {
    "face_cluster": [dict(r) for r in conn.execute("SELECT * FROM face_cluster")],
    "face_member": [dict(r) for r in conn.execute("SELECT * FROM face_member")],
    "face_alias": [dict(r) for r in conn.execute("SELECT * FROM face_alias")],
}
with open(bak, "w") as f:
    json.dump(data, f)
print("backup:", bak, "clusters", len(data["face_cluster"]),
      "members", len(data["face_member"]), "aliases", len(data["face_alias"]))

clusters = []
for line in open(CL):
    line = line.strip()
    if not line:
        continue
    cid, size, fid, pid, x1, y1, x2, y2 = line.split(",")
    clusters.append((int(cid), int(size), int(pid),
                     float(x1), float(y1), float(x2), float(y2)))

members = []
for line in open(MEM):
    line = line.strip()
    if not line:
        continue
    fid, cid, pid = line.split(",")
    members.append((int(fid), int(cid), int(pid)))

keep_ids = {c[0] for c in clusters}
print("csv clusters", len(clusters), "csv members", len(members), "keep ids", len(keep_ids))

conn.execute("CREATE TEMP TABLE keep(id INTEGER PRIMARY KEY)")
conn.executemany("INSERT INTO keep(id) VALUES(?)", [(i,) for i in keep_ids])

conn.execute("DELETE FROM face_member")
conn.executemany(
    "INSERT OR REPLACE INTO face_member(face_id, cluster_id, photo_id) VALUES(?,?,?)",
    members)

conn.execute("DELETE FROM face_cluster WHERE id NOT IN (SELECT id FROM keep)")
conn.executemany(
    "INSERT INTO face_cluster(id, size, photo_id, x1, y1, x2, y2) VALUES(?,?,?,?,?,?,?)"
    " ON CONFLICT(id) DO UPDATE SET size=excluded.size, photo_id=excluded.photo_id,"
    " x1=excluded.x1, y1=excluded.y1, x2=excluded.x2, y2=excluded.y2",
    clusters)

conn.execute("DELETE FROM face_alias WHERE cluster_id NOT IN (SELECT id FROM face_cluster)")
conn.commit()

q = lambda s: conn.execute(s).fetchone()[0]
print("clusters now:", q("SELECT COUNT(*) FROM face_cluster"))
print("members now:", q("SELECT COUNT(*) FROM face_member"))
print("named now:", q("SELECT COUNT(*) FROM face_cluster WHERE name IS NOT NULL AND name<>''"))
print(">=3:", q("SELECT COUNT(*) FROM face_cluster WHERE size>=3"))
print("aliases:", q("SELECT COUNT(*) FROM face_alias"))
print("orphan members:", q(
    "SELECT COUNT(*) FROM face_member WHERE cluster_id NOT IN (SELECT id FROM face_cluster)"))
print("members w/o cluster row:", q(
    "SELECT COUNT(*) FROM face_member m LEFT JOIN face_cluster c ON c.id=m.cluster_id"
    " WHERE c.id IS NULL"))
'''

cl_txt = open(CL).read()
mem_txt = open(MEM).read()

t = paramiko.SSHClient(); t.set_missing_host_key_policy(paramiko.AutoAddPolicy())
t.connect("192.168.1.51", 9222, "ananas", "MolotAn23", timeout=20, banner_timeout=30)
tr = t.get_transport(); tr.set_keepalive(15)

def run(c, timeout=600):
    ch = tr.open_session(); ch.settimeout(timeout)
    ch.exec_command(c)
    o = b""
    while True:
        d = ch.recv(65536)
        if not d: break
        o += d
    ch.close()
    return o.decode(errors="replace")

def upload_b64(text, remote):
    b = base64.b64encode(text.encode()).decode()
    run("rm -f %s.b64" % remote)
    for i in range(0, len(b), 60000):
        run("printf '%%s' '%s' >> %s.b64" % (b[i:i+60000], remote))
    run("base64 -d %s.b64 > %s && rm -f %s.b64" % (remote, remote, remote))

upload_b64(prog, "/Volume1/gallery/data/face_import_v2.py")
# КРИТИЧНО: сами CSV тоже надо залить. Без этого импорт читает старые
# /data/face_clusters_fix.csv и «успешно» импортирует дореформенные доли.
with open(CL) as fh:
    upload_b64(fh.read(), "/Volume1/gallery/data/face_clusters_fix.csv")
with open(MEM) as fh:
    upload_b64(fh.read(), "/Volume1/gallery/data/face_members_fix.csv")
print(run("%s exec gallery python3 /data/face_import_v2.py 2>&1" % D))
t.close()
