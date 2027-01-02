import csv, sqlite3, sys
import numpy as np

sys.path.insert(0, "/home/vovten/projects/gallery-search")
from train_trash import load_vectors, read_labels

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

ids, X = load_vectors(os.path.join(DATA, "semantic.db"))
pos, neg = read_labels("/tmp/labels_test.csv")
idx = {int(p): i for i, p in enumerate(ids)}
hp = [idx[p] for p in pos if p in idx]
hn = [idx[p] for p in neg if p in idx]
print("векторов с метками: мусор %d, не мусор %d" % (len(hp), len(hn)))

Xc = X - X.mean(axis=0)
d = Xc[hp].mean(axis=0) - Xc[hn].mean(axis=0)
d /= np.linalg.norm(d)
s = Xc @ d

sp, sn = s[hp], s[hn]
# AUC через ранги
allv = np.concatenate([sp, sn])
ranks = allv.argsort().argsort() + 1
auc = (ranks[:len(sp)].sum() - len(sp) * (len(sp) + 1) / 2) / (len(sp) * len(sn))
print("AUC: %.3f" % auc)
print("мусор:    медиана %.3f  p10 %.3f  p90 %.3f" % (np.median(sp), np.percentile(sp, 10), np.percentile(sp, 90)))
print("не мусор: медиана %.3f  p10 %.3f  p90 %.3f" % (np.median(sn), np.percentile(sn, 10), np.percentile(sn, 90)))

print("\nпорог  сколько_скроем  precision  recall")
for t in [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65]:
    above = s >= t
    tp = int(above[hp].sum())
    total = int(above.sum())
    prec = tp / total if total else 0.0
    rec = tp / len(hp)
    print("  %.2f      %6d          %.2f       %.2f" % (t, total, prec, rec))
