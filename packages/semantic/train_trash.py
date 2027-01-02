"""Обучение классификатора «мусор» на ручных отметках админа.

Пайплайн (база галереи живёт на NAS, эмбеддинги — здесь):

  1. выгрузить с NAS: doc_label(photo_id, label)         -> labels.csv
  2. ./venv/bin/python train_trash.py --labels labels.csv --out scores.csv
  3. залить scores.csv на NAS и влить в doc_flags        -> import_flags.py

Холостой прогон без --out только печатает статистику.
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
import sys

import numpy as np

# Data lives outside the repository: see README.
DATA = os.environ.get("SEMANTIC_DATA") or "/home/vovten/data/semantic"

SEM_DB = os.path.join(DATA, "semantic.db")
MIN_LABELS = 3


def load_vectors(path: str):
    conn = sqlite3.connect(path)
    try:
        import sqlite_vec
        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
    except ImportError:
        sys.exit("нужен sqlite_vec: запускайте из venv gallery-search")
    ids, vecs = [], []
    for pid, emb in conn.execute("SELECT photo_id, embedding FROM photo_vec"):
        if emb is None:
            continue
        ids.append(int(pid))
        vecs.append(np.frombuffer(emb, dtype=np.float32))
    conn.close()
    return np.array(ids, dtype=np.int64), np.vstack(vecs)


def read_labels(path: str):
    pos, neg = set(), set()
    with open(path, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            try:
                pid = int(row["photo_id"])
                label = int(row["label"])
            except (KeyError, TypeError, ValueError):
                continue
            if label == 1:
                pos.add(pid)
            elif label == 0:
                neg.add(pid)
    return pos, neg


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem", default=SEM_DB)
    ap.add_argument("--labels", required=True)
    ap.add_argument("--out", help="куда писать scores.csv")
    ap.add_argument("--threshold", type=float, default=0.55)
    args = ap.parse_args()

    ids, X = load_vectors(args.sem)
    print("векторов: %d, размерность %d" % X.shape)

    pos, neg = read_labels(args.labels)
    print("отметок: мусор %d, не мусор %d" % (len(pos), len(neg)))
    if len(pos) < MIN_LABELS:
        sys.exit("мало отметок «мусор»: нужно минимум %d" % MIN_LABELS)

    idx = {int(p): i for i, p in enumerate(ids)}
    have_pos = [idx[p] for p in pos if p in idx]
    have_neg = [idx[p] for p in neg if p in idx]
    if len(have_pos) < MIN_LABELS:
        sys.exit("у отметок «мусор» нет векторов: нужно минимум %d с эмбеддингами"
                 % MIN_LABELS)
    missing = len(pos) - len(have_pos)
    if missing:
        print("ВНИМАНИЕ: %d отмеченных фото без векторов — пропущены" % missing)

    Xc = X - X.mean(axis=0)
    cpos = Xc[have_pos].mean(axis=0)
    if have_neg:
        cneg = Xc[have_neg].mean(axis=0)
    else:
        # Явных «не мусор» нет — берём весь архив минус мусор.
        mask = np.ones(len(ids), dtype=bool)
        mask[have_pos] = False
        cneg = Xc[mask].mean(axis=0)
        print("отрицательных отметок нет — сравниваю со всем архивом")
    d = cpos - cneg
    norm = np.linalg.norm(d)
    if norm < 1e-9:
        sys.exit("направление вырождено: метки не разделяются")
    d /= norm
    scores = Xc @ d

    print("score: min %.3f  median %.3f  max %.3f"
          % (scores.min(), np.median(scores), scores.max()))
    above = scores >= args.threshold
    tp = sum(1 for i in have_pos if above[i])
    print("порог %.2f: попадёт %d фото, из них отмеченных «мусор» %d"
          % (args.threshold, int(above.sum()), tp))

    if args.out:
        with open(args.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["photo_id", "score"])
            for i in range(len(ids)):
                w.writerow([int(ids[i]), "%.6f" % float(scores[i])])
        print("записано: %s (%d строк)" % (args.out, len(ids)))


if __name__ == "__main__":
    main()
