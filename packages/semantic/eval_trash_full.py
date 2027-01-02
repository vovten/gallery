import sqlite3, sys
import numpy as np

sys.path.insert(0, "/home/vovten/projects/gallery-search")
from train_trash import load_vectors, read_labels

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

# полный список скриншотов — с NAS выгружен в /tmp/screens.txt
truth = set(int(x.strip()) for x in open("/tmp/screens.txt") if x.strip())
print("истинных скриншотов:", len(truth))

ids, X = load_vectors(os.path.join(DATA, "semantic.db"))
pos, neg = read_labels("/tmp/labels_test.csv")
idx = {int(p): i for i, p in enumerate(ids)}
hp = [idx[p] for p in pos if p in idx]
hn = [idx[p] for p in neg if p in idx]

Xc = X - X.mean(axis=0)
d = Xc[hp].mean(axis=0) - Xc[hn].mean(axis=0)
d /= np.linalg.norm(d)
s = Xc @ d

truth_idx = {idx[p] for p in truth if p in idx}
print("с векторами:", len(truth_idx))

print("\nпорог  скроем  верно  precision  recall")
for t in [0.30, 0.35, 0.40, 0.45, 0.50, 0.55]:
    above = {i for i in range(len(ids)) if s[i] >= t}
    tp = len(above & truth_idx)
    prec = tp / len(above) if above else 0
    rec = tp / len(truth_idx)
    print("  %.2f   %6d  %5d      %.2f     %.2f" % (t, len(above), tp, prec, rec))
