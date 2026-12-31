"""Мусор, скрытые фото и правка дат: всё, что админ делает руками."""

from datetime import timedelta
from datetime import timezone

from .. import runtime as rt
from ..settings_store import DOCS_FLAG
import calendar
from datetime import datetime
from ..db import db
from ..rights import delete_one
from ..settings_store import doc_threshold
from ..settings_store import docs_hidden
from ..settings_store import docs_threshold
from ..textutil import fold
from ..rights import hide_one
import json
from ..settings_store import junk_hidden
from ..textutil import like_prefix
from ..rights import media_allowed
from ..rights import parse_ids
import re
from ..scanner import read_meta
import sqlite3
import time
import urllib


class TrashMixin:
    @staticmethod
    def _docs_flagged(conn):
        """Сколько фото скрывается каждой из двух моделей.

        doc_flags — офлайн-модель документов (порог DOC_THRESHOLD),
        trash_flags — обученный на метках админа фильтр (порог из настроек).
        """
        thr = doc_threshold()
        try:
            docs = conn.execute(
                "SELECT COUNT(*) FROM doc_flags WHERE score >= ?",
                (docs_threshold(),)).fetchone()[0]
            trash = conn.execute(
                "SELECT COUNT(*) FROM trash_flags WHERE score >= ?",
                (thr,)).fetchone()[0]
        except sqlite3.Error:
            return {"hidden": 0, "threshold": thr, "docs": 0, "trash": 0,
                    "docs_threshold": docs_threshold()}
        return {"hidden": max(docs, trash), "threshold": thr, "docs": docs,
                "trash": trash, "docs_threshold": docs_threshold()}

    def _admin_trash_train(self, user):
        """Обучить фильтр мусора на ручных метках и обновить doc_flags.

        Векторы живут в сервисе gallery-search (в контейнере нет numpy),
        поэтому считает он, а мы только передаём метки и принимаем score.
        """
        if not rt.SEARCH_URL:
            self._json(503, {"error": "сервис поиска не настроен (SEARCH_URL)"})
            return
        with db() as conn:
            rows = conn.execute(
                "SELECT photo_id, label FROM doc_label").fetchall()
            labels = [[int(r[0]), int(r[1])] for r in rows]
        pos = sum(1 for _, lab in labels if lab == 1)
        if pos < 3:
            self._json(400, {"error": "мало меток «мусор»: нужно минимум 3, есть %d" % pos})
            return
        thr = doc_threshold()
        try:
            req = urllib.request.Request(
                rt.SEARCH_URL + "/train_trash",
                data=json.dumps({"labels": labels, "threshold": thr}).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=120) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            self._json(502, {"error": "сервис обучения отказал: %s" % detail})
            return
        except Exception as e:  # noqa: BLE001
            self._json(503, {"error": "сервис обучения недоступен: %s" % type(e).__name__})
            return
        scores = payload.get("scores") or []
        if not scores:
            self._json(502, {"error": "сервис вернул пустой список оценок"})
            return
        with db() as conn:
            conn.execute("DELETE FROM trash_flags")
            conn.executemany(
                "INSERT INTO trash_flags (photo_id, score) VALUES (?, ?)",
                [(int(pid), float(sc)) for pid, sc in scores])
            conn.commit()
            hidden = conn.execute(
                "SELECT COUNT(*) FROM trash_flags WHERE score >= ?", (thr,)).fetchone()[0]
        DOCS_FLAG["on"] = None
        DOCS_FLAG["ts"] = 0.0
        rt.drop_caches()
        stats = payload.get("stats") or {}
        stats["hidden_now"] = int(hidden)
        stats["total"] = len(scores)
        stats["threshold"] = thr
        stats["ms"] = payload.get("ms")
        self._json(200, {"ok": True, "stats": stats})

    def _admin_trash(self, query, user):
        """Сетка для разметки мусора: последние фото + текущее состояние меток.

        Фильтры:
          view = all | marked | unmarked | hidden | visible
          q    — подстрока имени файла
        Возвращает для каждого фото: id, name, path, w, h, ts,
        label (0/1/null), score (автооценка или null), hidden (bool).
        """
        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0
        view = (query.get("view", ["all"])[0] or "all").strip()
        needle = (query.get("q", [""])[0] or "").strip()
        thr = doc_threshold()

        where, params = [], []
        if needle:
            where.append("p.name_fold LIKE ? ESCAPE '\\'")
            params.append("%" + like_prefix(fold(needle)) + "%")
        if view == "marked":
            where.append("l.photo_id IS NOT NULL")
        elif view == "unmarked":
            where.append("l.photo_id IS NULL")
        elif view == "hidden":
            where.append("(" + self._hidden_cond() + ")")
        elif view == "visible":
            where.append("NOT (" + self._hidden_cond() + ")")
        clause = (" WHERE " + " AND ".join(where)) if where else ""

        base = ("FROM photos p"
                " LEFT JOIN doc_label l ON l.photo_id = p.id"
                " LEFT JOIN doc_flags f ON f.photo_id = p.id"
                " LEFT JOIN trash_flags t ON t.photo_id = p.id")
        with db() as conn:
            total = conn.execute("SELECT COUNT(*) " + base + clause, params).fetchone()[0]
            rows = conn.execute(
                "SELECT p.id, p.path, p.name, p.w, p.h, p.size,"
                " COALESCE(p.taken, p.mtime) AS ts, l.label, f.score, t.score AS tscore "
                + base + clause +
                " ORDER BY COALESCE(p.taken, p.mtime) DESC LIMIT ? OFFSET ?",
                params + [limit, offset]).fetchall()
            labeled = conn.execute(
                "SELECT COUNT(*) FROM doc_label WHERE label = 1").fetchone()[0]
            labeled_ok = conn.execute(
                "SELECT COUNT(*) FROM doc_label WHERE label = 0").fetchone()[0]
            auto = conn.execute(
                "SELECT COUNT(*) FROM trash_flags WHERE score >= ?",
                (thr,)).fetchone()[0]
        # Две галочки — два дела: документы и похожий мусор.
        hide_on = junk_hidden()
        docs_on = docs_hidden()
        photos = []
        for r in rows:
            # score в ответе — самая сильная из двух моделей, по ней и решается.
            sc = r["score"]
            ts = r["tscore"]
            if ts is not None and (sc is None or ts >= thr):
                sc = ts
            hidden = (r["label"] == 1) or (r["label"] != 0 and (
                (hide_on and r["tscore"] is not None and r["tscore"] >= thr)
                or (docs_on and r["score"] is not None
                    and r["score"] >= docs_threshold())))
            # Кто именно спрятал: вручную, документы или мусор. Без этого
            # в админке не понять, чья галочка отвечает за пропажу файла.
            doc_hit = (docs_on and r["score"] is not None
                       and r["score"] >= docs_threshold())
            junk_hit = (hide_on and r["tscore"] is not None and r["tscore"] >= thr)
            by = "manual" if r["label"] == 1 else (
                "doc" if doc_hit else ("junk" if junk_hit else ""))
            photos.append({
                "id": r["id"], "name": r["name"], "path": r["path"],
                "w": r["w"], "h": r["h"], "size": r["size"], "ts": r["ts"],
                "label": r["label"], "score": sc, "hidden": bool(hidden),
                "dscore": r["score"], "jscore": r["tscore"], "by": by,
            })
        return {
            "total": total, "limit": limit, "offset": offset, "view": view,
            "hide_on": hide_on, "docs_on": docs_on, "threshold": thr,
            "counts": {"trash": labeled, "keep": labeled_ok, "auto": auto},
            "photos": photos,
        }

    @staticmethod
    def _hidden_cond():
        """SQL-условие «фото сейчас не видно» — для фильтров в админке.

        Порог подставляется литералом: это число из настроек, а `?` здесь
        нельзя — условие вклеивается в строку, куда params не прокидываются.
        """
        parts = ["p.id IN (SELECT photo_id FROM doc_label WHERE label = 1)"]
        no_keep = "p.id NOT IN (SELECT photo_id FROM doc_label WHERE label = 0)"
        if docs_hidden():
            parts.append(
                "(p.id IN (SELECT photo_id FROM doc_flags WHERE score >= %s) AND %s)"
                % (float(docs_threshold()), no_keep))
        if junk_hidden():
            parts.append(
                "(p.id IN (SELECT photo_id FROM trash_flags WHERE score >= %s) AND %s)"
                % (float(doc_threshold()), no_keep))
        return "(" + " OR ".join(parts) + ")"

    def _admin_trash_label(self, user):
        """Поставить или снять ручную метку мусора.

        Тело: {"id": 123, "label": 1|0|null}. null — снять метку совсем.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "id: нужно число"})
            return
        raw = data.get("label", None)
        if raw is None or raw == "":
            label = None
        else:
            try:
                label = int(raw)
            except (TypeError, ValueError):
                self._json(400, {"error": "label: 0, 1 или null"})
                return
            if label not in (0, 1):
                self._json(400, {"error": "label: допустимо 0, 1 или null"})
                return
        with db() as conn:
            exists = conn.execute("SELECT 1 FROM photos WHERE id = ?", (pid,)).fetchone()
            if exists is None:
                self._json(404, {"error": "фото не найдено"})
                return
            if label is None:
                conn.execute("DELETE FROM doc_label WHERE photo_id = ?", (pid,))
            else:
                conn.execute(
                    "INSERT INTO doc_label (photo_id, label, created) VALUES (?, ?, ?)"
                    " ON CONFLICT(photo_id) DO UPDATE SET label = excluded.label,"
                    " created = excluded.created",
                    (pid, label, time.time()))
            conn.commit()
            counts = {
                "trash": conn.execute(
                    "SELECT COUNT(*) FROM doc_label WHERE label = 1").fetchone()[0],
                "keep": conn.execute(
                    "SELECT COUNT(*) FROM doc_label WHERE label = 0").fetchone()[0],
            }
            score = conn.execute(
                "SELECT score FROM trash_flags WHERE photo_id = ?",
                (pid,)).fetchone()
            rt.drop_caches()
        self._json(200, {"ok": True, "id": pid, "label": label,
                         "score": score[0] if score else None,
                         "counts": counts})

    def _admin_photo_hide(self, user):
        """Скрыть файл от всех или вернуть обратно.

        Тело: {"id": N, "on": true|false}. Скрытое не отдаётся ни в ленте, ни в
        поиске, ни в таймлайне, ни по прямой ссылке /img/, ни в шаринге — только
        админу. Файл при этом не трогаем: это не корзина, всё обратимо.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        if not media_allowed(user, pid, "hide"):
            self._json(403, {"error": "нет прав на этот файл"})
            return
        code, payload = hide_one(pid, data.get("on"))
        self._json(code, payload)

    def _admin_photo_date(self, user):
        """Правка даты съёмки вручную.

        Тело: {"id": N, "date": "ГГГГ-ММ-ДДTЧЧ:ММ", "tz": минуты, "reset": bool}.

        Зачем: у пересланных/пересохранённых файлов EXIF теряется, и сканер берёт
        `DateTime` (время записи файла) — снимок уезжает в чужой месяц. Дату можно
        поправить руками; файл при этом не трогаем — правим только строку в базе,
        поэтому `taken_fixed = 1` защищает значение от следующего скана.

        `tz` — смещение часового пояса клиента в минутах (как в /api/photos).
        Дату человек вводит в своих часах, поэтому храним так, чтобы при том же
        смещении `strftime(...)` вернул ровно введённое число.
        """
        data = self._read_json() or {}
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id"})
            return
        # смещение клиента нужно и при сбросе: дату отдаём в его часах
        try:
            tz = int(data.get("tz") or 0)
        except (TypeError, ValueError):
            tz = 0
        if abs(tz) > 18 * 60:
            tz = 0

        def iso_client(value):
            """ISO-время в часах клиента — клиенты рисуют дату из этой строки."""
            if value is None:
                return None
            try:
                return datetime.fromtimestamp(
                    float(value), timezone(timedelta(minutes=tz))).isoformat()
            except (TypeError, ValueError, OSError, OverflowError):
                return None

        with db() as conn:
            row = conn.execute("SELECT id, path FROM photos WHERE id = ?",
                               (pid,)).fetchone()
            if not row:
                self._json(404, {"error": "фото не найдено"})
                return
            if data.get("reset"):
                # вернуть как в файле: перечитываем EXIF и снимаем защиту
                meta = read_meta(row["path"])
                conn.execute(
                    "UPDATE photos SET taken = ?, taken_fixed = 0 WHERE id = ?",
                    (meta.get("taken"), pid))
                conn.commit()
                self._json(200, {"ok": True, "id": pid, "ts": meta.get("taken"),
                                 "date": iso_client(meta.get("taken")),
                                 "fixed": False})
                return
            raw = str(data.get("date") or "").strip()
            try:
                naive = datetime.strptime(raw[:16], "%Y-%m-%dT%H:%M")
            except ValueError:
                self._json(400, {"error": "date: нужен формат ГГГГ-ММ-ДДTЧЧ:ММ"})
                return
            # EXIF-время у нас лежит как «наивное в UTC», а показ сдвигается
            # на смещение клиента — значит из введённого вычитаем то же смещение.
            ts = calendar.timegm(naive.timetuple()) - tz * 60
            conn.execute("UPDATE photos SET taken = ?, taken_fixed = 1 WHERE id = ?",
                         (float(ts), pid))
            conn.commit()
        rt.drop_caches()
        self._json(200, {"ok": True, "id": pid, "ts": ts,
                         "date": iso_client(ts), "fixed": True})

    @staticmethod
    def _date_from_name(rel):
        """Дата из имени папки: «19.09.2007», «2010-08-02», «15-16.07.06».

        Возвращает (iso_дата | None, сколько_дней). Диапазон «15-16» читаем как
        два дня: в старой папке так и написано — «ДР Важовой 15-16.07.06».
        """
        name = rel or ""
        m = re.search(r"(20\d{2})-(\d{1,2})-(\d{1,2})", name)
        if m:
            yy, mm, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return ("%04d-%02d-%02d" % (yy, mm, dd), 1)
        rng = re.search(r"(\d{1,2})\s*[-–—]\s*(\d{1,2})[.\-](\d{1,2})[.\-](\d{2,4})", name)
        if rng:
            d1, d2, mm, yy = (int(rng.group(1)), int(rng.group(2)),
                              int(rng.group(3)), int(rng.group(4)))
            if yy < 100:
                yy += 2000 if yy < 70 else 1900
            if 1 <= d1 <= 31 and 1 <= d2 <= 31 and 1 <= mm <= 12:
                days = d2 - d1 + 1
                if 1 <= days <= 14:
                    return ("%04d-%02d-%02d" % (yy, mm, d1), days)
        m2 = re.search(r"(\d{1,2})[.\-](\d{1,2})[.\-](\d{2,4})", name)
        if m2:
            dd, mm, yy = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
            if yy < 100:
                yy += 2000 if yy < 70 else 1900
            if 1 <= dd <= 31 and 1 <= mm <= 12:
                return ("%04d-%02d-%02d" % (yy, mm, dd), 1)
        return (None, 1)

    def _admin_dates_suspect(self, user):
        """Папки, где дата фото похожа на ошибку.

        Два случая: в имени папки написана дата и она расходится с тем, что
        в базе; и «заглушка» — вся папка стоит на 1 января. Оба чинятся одной
        кнопкой, поэтому и отдаём их одним списком.
        """
        try:
            tz = int((self.query.get("tz", ["0"])[0] or 0))
        except ValueError:
            tz = 0
        if abs(tz) > 18 * 60:
            tz = 0
        with db() as conn:
            rows = conn.execute(
                "SELECT root, rel, taken FROM photos"
                " WHERE taken_fixed = 0 AND taken IS NOT NULL AND rel IS NOT NULL"
                " AND rel != ''").fetchall()
        groups = {}
        for r in rows:
            key = (r["root"], r["rel"])
            g = groups.setdefault(key, {"n": 0, "days": {}})
            g["n"] += 1
            t = datetime.fromtimestamp(float(r["taken"]),
                                       timezone(timedelta(minutes=tz)))
            d = "%04d-%02d-%02d" % (t.year, t.month, t.day)
            g["days"][d] = g["days"].get(d, 0) + 1
        out = []
        for (root, rel), g in groups.items():
            if g["n"] < 2:
                continue
            have, hn = max(g["days"].items(), key=lambda kv: kv[1])
            iso, days = self._date_from_name(rel)
            kind = ""
            if iso and iso != have:
                kind = "name"          # дата написана в имени папки
            elif len(g["days"]) == 1 and have[5:] == "01-01":
                kind = "stub"          # вся папка на 1 января — так выглядит пустой EXIF
            if not kind:
                continue
            if kind == "name" and hn > g["n"] * 0.9 and iso == have:
                continue
            out.append({
                "key": root + "|" + rel,
                "root": root, "rel": rel,
                "title": rel.split("/")[-1] or rel,
                "count": g["n"],
                "kind": kind,
                "have": have,
                "suggest": iso or "",
                "days": days if kind == "name" else 1,
                "mismatch": g["n"] - hn,
            })
        out.sort(key=lambda x: (-x["mismatch"], -x["count"]))
        self._json(200, {"groups": out[:200], "total": len(out)})

    def _admin_dates_apply(self, user):
        """Поставить дату всей папке.

        Тело: {"root", "rel", "date": "ГГГГ-ММ-ДД", "days": N, "tz": минуты}.

        Время суток у каждого снимка сохраняем: меняем только календарь.
        Если в имени папки был диапазон («15-16.07.06»), `days` > 1 и фото
        раскладываются по дням в том порядке, в каком были сняты.
        """
        data = self._read_json() or {}
        root = str(data.get("root") or "").strip()
        rel = str(data.get("rel") or "").strip()
        raw = str(data.get("date") or "").strip()
        if not root or not rel:
            self._json(400, {"error": "нужны root и rel"})
            return
        try:
            start = datetime.strptime(raw[:10], "%Y-%m-%d").date()
        except ValueError:
            self._json(400, {"error": "date: нужен формат ГГГГ-ММ-ДД"})
            return
        try:
            days = int(data.get("days") or 1)
        except (TypeError, ValueError):
            days = 1
        days = max(1, min(days, 31))
        try:
            tz = int(data.get("tz") or 0)
        except (TypeError, ValueError):
            tz = 0
        if abs(tz) > 18 * 60:
            tz = 0
        with db() as conn:
            rows = conn.execute(
                "SELECT id, taken FROM photos WHERE root = ? AND rel = ?"
                " ORDER BY taken, id", (root, rel)).fetchall()
            if not rows:
                self._json(404, {"error": "в этой папке нет фотографий"})
                return
            n = len(rows)
            for i, r in enumerate(rows):
                old = float(r["taken"] or 0)
                if old <= 0:
                    # у файла нет даты вовсе: полдень лучше, чем полночь —
                    # иначе снимок уезжает в предыдущий день у соседа слева
                    t = datetime(2000, 1, 1, 12, 0, 0)
                else:
                    t = datetime.fromtimestamp(old, timezone(timedelta(minutes=tz)))
                bucket = min(days - 1, int(i * days / n))
                day = start + timedelta(days=bucket)
                naive = datetime(day.year, day.month, day.day,
                                 t.hour, t.minute, t.second)
                ts = float(calendar.timegm(naive.timetuple()) - tz * 60)
                conn.execute(
                    "UPDATE photos SET taken = ?, taken_fixed = 1 WHERE id = ?",
                    (ts, r["id"]))
            conn.commit()
        rt.drop_caches()
        self._json(200, {"ok": True, "count": n, "date": start.isoformat(),
                         "days": days})

    def _admin_photos_hide(self, user):
        """Пакетно: {"ids": [..], "on": true|false}. Ответ — что реально изменилось."""
        data = self._read_json()
        ids, err = parse_ids(data)
        if err:
            self._json(400, {"error": err})
            return
        if not ids:
            self._json(400, {"error": "пустой список ids"})
            return
        on = data.get("on")
        want = None if on is None else bool(on)
        done, errors = [], []
        for pid in ids:
            if not media_allowed(user, pid, "hide"):
                errors.append({"id": pid, "error": "нет прав на этот файл"})
                continue
            code, payload = hide_one(pid, want)
            if code == 200:
                done.append(pid)
                if want is None:
                    want = bool(payload.get("hidden"))
            else:
                errors.append({"id": pid, "error": payload.get("error")})
        self._json(200, {"ids": done, "count": len(done), "errors": errors,
                         "hidden": bool(want)})
        if done:
            # в кэше дублей лежит снимок колонки hidden: после скрытия/возврата
            # его надо пересчитать, иначе экран покажет старые метки
            rt.DUP_CACHE["stale"] = True

    def _admin_photo_delete(self, user):
        """Удалить фотографию с сервера.

        Файл не стирается безвозвратно: он уезжает в PHOTO_TRASH/<дата>/, а из
        базы запись убирается. Так ошибку админа всегда можно откатить — файл
        на месте, достаточно вернуть его в корень и пересканировать.
        """
        data = self._read_json()
        if not isinstance(data, dict):
            self._json(400, {"error": "нужен JSON с полем id"})
            return
        try:
            pid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "нужен id фотографии"})
            return
        if not media_allowed(user, pid, "delete"):
            self._json(403, {"error": "нет прав на этот файл"})
            return
        code, payload = delete_one(pid)
        if code == 200:
            rt.DUP_CACHE["stale"] = True
        self._json(code, payload)

    def _admin_photos_delete(self, user):
        """Пакетное удаление: {"ids": [..]}. Возвращает список удалённых и ошибки."""
        data = self._read_json()
        ids, err = parse_ids(data)
        if err:
            self._json(400, {"error": err})
            return
        if not ids:
            self._json(400, {"error": "пустой список ids"})
            return
        done, errors = [], []
        for pid in ids:
            if not media_allowed(user, pid, "delete"):
                errors.append({"id": pid, "error": "нет прав на этот файл"})
                continue
            code, payload = delete_one(pid)
            if code == 200:
                done.append(pid)
            else:
                errors.append({"id": pid, "error": payload.get("error")})
        if done:
            # группы дубликатов пересчитаются при следующем открытии экрана
            rt.DUP_CACHE["stale"] = True
        self._json(200, {"ok": True, "ids": done, "deleted": len(done),
                         "errors": errors})
