"""Лента, папки, статистика, таймлайн и повторы."""

from urllib.parse import quote as urlquote

from .. import runtime as rt
from ..rights import access_sql
from ..rights import allowed_path
from ..rights import can_hide
from ..db import db
from ..rights import denied_path
from ..textutil import dir_size
from ..settings_store import doc_sql
from ..textutil import fold
from ..textutil import fold2
from ..rights import folder_roots
from ..settings_store import funnel_kinds
from ..textutil import human_size
import json
from ..textutil import like_prefix
import os
from ..textutil import safe_path
import time
import urllib


class FeedMixin:
    def _total(self, user=None):
        clause, params = access_sql(user)
        if clause is None:
            return 0
        with db() as conn:
            return conn.execute("SELECT COUNT(*) FROM photos WHERE " + clause,
                                params).fetchone()[0]

    def _stats(self, user):
        clause, params = access_sql(user)
        if clause is None:
            return {"photos": 0, "bytes": 0, "human_bytes": human_size(0),
                    "roots": [], "cache_bytes": dir_size(rt.CACHE_DIR),
                    "scan": dict(rt.SCAN)}
        with db() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(size),0) AS bytes FROM photos"
                " WHERE " + clause, params
            ).fetchone()
            roots = conn.execute(
                "SELECT root, COUNT(*) AS n FROM photos WHERE " + clause +
                " GROUP BY root ORDER BY n DESC", params
            ).fetchall()
        return {
            "photos": row["n"],
            "bytes": row["bytes"],
            "human_bytes": human_size(row["bytes"]),
            "roots": [{"root": r["root"], "count": r["n"]} for r in roots],
            "cache_bytes": dir_size(rt.CACHE_DIR),
            "scan": dict(rt.SCAN),
        }

    def _folders(self, parent, user):
        parent = parent or ""
        roots = folder_roots(user)
        if not roots:
            return {"parent": parent, "folders": []}
        if parent:
            real = safe_path(parent)
            if not real or not os.path.isdir(real) or not allowed_path(real, user):
                return {"parent": parent, "folders": []}
        else:
            real = ""
        now = time.time()
        cache_key = (user["id"], parent)
        cached = rt.FOLDER_CACHE["data"].get(cache_key)
        if cached is not None and now - rt.FOLDER_CACHE["ts"] < 60:
            return cached
        bases = [real] if real else roots
        entries = []
        for base in bases:
            try:
                subs = sorted(d for d in os.listdir(base)
                              if os.path.isdir(os.path.join(base, d))
                              and d not in rt.SKIP_DIRS and not d.startswith("."))
            except OSError:
                subs = []
            with db() as conn:
                for name in subs:
                    full = os.path.join(base, name)
                    if denied_path(os.path.realpath(full), user):
                        continue
                    pattern = like_prefix(full) + "/%"
                    sql = "SELECT COUNT(*) FROM photos WHERE path LIKE ? ESCAPE '\\'"
                    cnt_params = [pattern]
                    doc, docparams = doc_sql()
                    if doc:
                        sql += " AND " + doc
                        cnt_params += docparams
                    cnt = conn.execute(sql, cnt_params).fetchone()[0]
                    if cnt:
                        entries.append({"name": name, "path": full, "count": cnt})
        result = {"parent": parent, "folders": entries}
        rt.FOLDER_CACHE["data"][cache_key] = result
        rt.FOLDER_CACHE["ts"] = now
        return result

    def _folders_find(self, q, user):
        """Папки по имени, на любой глубине под корнями пользователя.

        Возвращаем только непустые (в них есть фото) и только те, куда
        человеку действительно можно: `denied_path` проверяется как везде.
        """
        roots = folder_roots(user)
        if not roots:
            return {"q": q, "folders": []}
        needle = q.lower()
        now = time.time()
        cache_key = (user["id"], "find:" + needle)
        cached = rt.FOLDER_CACHE["data"].get(cache_key)
        if cached is not None and now - rt.FOLDER_CACHE["ts"] < 60:
            return cached
        found = []
        for root in roots:
            base = os.path.realpath(root)
            if not os.path.isdir(base):
                continue
            for cur, dirs, _files in os.walk(base):
                # мусор и скрытое не обходим вовсе
                dirs[:] = [d for d in dirs
                           if d not in rt.SKIP_DIRS and not d.startswith(".")
                           and not denied_path(os.path.realpath(os.path.join(cur, d)), user)]
                if cur == base:
                    continue
                name = os.path.basename(cur)
                if needle not in name.lower():
                    continue
                found.append((cur, name))
                if len(found) >= 200:
                    break
            if len(found) >= 200:
                break
        out = []
        doc, docparams = doc_sql()
        with db() as conn:
            for full, name in found:
                sql = "SELECT COUNT(*) FROM photos WHERE path LIKE ? ESCAPE '\\'"
                prm = [like_prefix(full) + "/%"]
                if doc:
                    sql += " AND " + doc
                    prm += docparams
                cnt = conn.execute(sql, prm).fetchone()[0]
                if not cnt:
                    continue
                rel = full
                for root in roots:
                    rb = os.path.realpath(root).rstrip("/")
                    if full == rb or full.startswith(rb + "/"):
                        rel = full[len(rb):].lstrip("/") or name
                        break
                out.append({"name": name, "path": full, "count": cnt, "rel": rel})
        out.sort(key=lambda f: (-f["count"], f["rel"].lower()))
        result = {"q": q, "folders": out}
        rt.FOLDER_CACHE["data"][cache_key] = result
        rt.FOLDER_CACHE["ts"] = now
        return result

    def _photos(self, query, user):
        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0
        where, params = self._filters(query, user)
        if where is None:
            return {"total": 0, "limit": 0, "offset": 0, "items": [], "photos": []}
        where, params = self._year_month_filters(where, params, query)
        order = {
            "taken_desc": "COALESCE(taken, mtime) DESC",
            "date_desc": "COALESCE(taken, mtime) DESC",
            "taken_asc": "COALESCE(taken, mtime) ASC",
            "date_asc": "COALESCE(taken, mtime) ASC",
            "name_asc": "name COLLATE NOCASE ASC",
            "size_desc": "size DESC",
        }.get(query.get("sort", ["taken_desc"])[0], "COALESCE(taken, mtime) DESC")
        # Фото идут человек за человеком, в порядке важности из разбора запроса:
        # «Юра» сначала показывает того, кто записан просто именем, и только
        # потом «Селюнин Юра». Внутри человека — по дате, как обычно (30.12).
        cids = [int(c) for c in (query.get("cluster", [""])[0] or "").split(",")
                if c.strip().isdigit()]
        if len(cids) > 1:
            cases = " ".join(
                "WHEN id IN (SELECT photo_id FROM face_member WHERE cluster_id = %d)"
                " THEN %d" % (cid, i) for i, cid in enumerate(cids))
            order = "CASE " + cases + " ELSE %d END, " % len(cids) + order
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        with db() as conn:
            total = conn.execute("SELECT COUNT(*) FROM photos" + clause, params).fetchone()[0]
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos" + clause + " ORDER BY " + order + " LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
        fc = self._face_counts([r["id"] for r in rows])
        ns = self._note_snippets([r["id"] for r in rows])
        items = [self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
                 for r in rows]
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": items,
            "photos": items,
        }

    def _face_counts(self, ids):
        """Фото -> сколько лиц найдено. Один запрос на страницу, не на фото."""
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT photo_id, COUNT(*) AS n FROM face_member"
                " WHERE photo_id IN (" + marks + ") GROUP BY photo_id",
                list(ids)).fetchall()
        return {r["photo_id"]: r["n"] for r in rows}

    def _note_snippets(self, ids, text=None):
        """Фото -> фрагмент заметки. Один запрос на страницу, как с лицами.

        Если задан текст поиска, предпочитаем ту заметку, где он реально есть:
        иначе в выдаче «поездка» человек видит фрагмент совсем про другое.
        """
        if not ids:
            return {}
        needle = fold2(text) if text else ""
        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT photo_id, text, text_fold FROM photo_notes"
                " WHERE photo_id IN (" + marks + ") ORDER BY created",
                list(ids)).fetchall()
        out = {}
        for r in rows:
            pid = r["photo_id"]
            hit = bool(needle) and needle in (r["text_fold"] or "")
            if pid in out and not hit:
                continue
            out[pid] = self._snippet(r["text"], text)
        return out

    def _snippet(self, text, needle=None):
        """Короткий фрагмент заметки: ~60 символов, по возможности вокруг слова."""
        t = " ".join(str(text or "").split())
        if not t:
            return ""
        pos = -1
        if needle:
            low = t.lower()
            for probe in (str(needle).strip().lower(), fold2(needle)):
                if probe:
                    pos = low.find(probe)
                    if pos >= 0:
                        break
        if pos < 0:
            return t[:60] + ("…" if len(t) > 60 else "")
        start = max(0, pos - 20)
        frag = t[start:start + 60]
        return ("…" if start > 0 else "") + frag + \
            ("…" if start + 60 < len(t) else "")

    def _photo_one(self, pid, user):
        """Одна фотография по id — с учётом прав и скрытого мусора."""
        vis, vparams = access_sql(user)
        if vis is None:
            self._json(404, {"error": "not found"})
            return
        with db() as conn:
            row = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE id = ? AND " + vis, [pid] + list(vparams)
            ).fetchone()
        if row is None:
            self._json(404, {"error": "not found"})
            return
        faces = self._face_counts([row["id"]]).get(row["id"], 0)
        note = self._note_snippets([row["id"]]).get(row["id"])
        self._json(200, self._photo_out(row, faces, user, note))

    def _timeline(self, query, user):
        """Дерево год → 12 месяцев со счётчиками (с учётом прaв/папки/поиска)."""
        text = (query.get("q", [""])[0] or "").strip()
        tq = dict(query)
        if text:
            # Текстовый фильтр оставил бы только имена файлов — вместо него
            # подмешиваем весь пул поиска (файл + смысл), иначе счётчики
            # годов врут относительно «найдено N».
            tq["q"] = [""]
        where, params = self._filters(tq, user)
        if where is None:
            return {"years": [], "total": 0}
        where, params = self._year_month_filters(where, params, query, with_month=False)
        if text and fold(text):
            with db() as conn:
                parsed = self._parse_query(conn, text, user)
                clusters = parsed.get("clusters") or []
                days = []
                if clusters and parsed.get("birthday"):
                    for cid in clusters:
                        r = conn.execute(
                            "SELECT birth FROM face_cluster WHERE id = ?",
                            (cid,)).fetchone()
                        if r and r["birth"]:
                            days.append(r["birth"][-5:])
                    days = sorted(set(days))
            rest = (parsed.get("rest") or "").strip()
            if clusters and parsed.get("birthday"):
                # те же ступени, что в выдаче: окно → месяц → дни без лица
                pool = self._birth_ids(query, user, clusters, days,
                                       self._birth_sem(parsed))
            elif clusters and rest:
                # «Вова на даче»: смысл внутри фото человека
                pool = self._search_pool_ids(query, user, rest)
            elif clusters:
                cq = {k: list(v) for k, v in query.items()}
                cq["cluster"] = [",".join(str(c) for c in clusters)]
                pool = self._ids_sql(cq, user)
            elif (parsed.get("birthday") and rest
                  and any(w[:1].isupper() for w in rest.split())):
                # «день рождения Пети», а Пети нет: поиск отвечает «не нашёл»,
                # значит и в годах ничего быть не должно
                return {"years": [], "total": 0}
            else:
                pool = self._search_pool_ids(query, user, text)
            if clusters and rest:
                # пул смысловых id не знает про лицо — сужаем здесь же
                where.append(
                    "id IN (SELECT photo_id FROM face_member WHERE cluster_id IN ("
                    + ",".join("?" * len(clusters)) + "))")
                params.extend(clusters)
            if not pool:
                return {"years": [], "total": 0}
            chunks = [pool[i:i + 400] for i in range(0, len(pool), 400)]
            where.append("(" + " OR ".join(
                "id IN (" + ",".join("?" * len(c)) + ")" for c in chunks) + ")")
            for c in chunks:
                params.extend(c)
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        ts = "COALESCE(taken, mtime)"
        tz = self._tz_mod(query)
        sql = ("SELECT CAST(strftime('%Y', " + ts + ", 'unixepoch', " + tz + ") AS INTEGER) AS y,"
               " CAST(strftime('%m', " + ts + ", 'unixepoch', " + tz + ") AS INTEGER) AS m,"
               " COUNT(*) AS n FROM photos" + clause +
               " GROUP BY y, m ORDER BY y DESC, m DESC")
        with db() as conn:
            rows = conn.execute(sql, params).fetchall()
        years = {}
        for r in rows:
            y, m, n = r[0], r[1], r[2]
            if y is None or m is None:
                continue
            ent = years.setdefault(y, {"count": 0, "months": {}})
            ent["count"] += n
            ent["months"][m] = ent["months"].get(m, 0) + n
        out = []
        for y in sorted(years, reverse=True):
            ent = years[y]
            out.append({
                "year": y,
                "count": ent["count"],
                "months": [{"month": mm, "count": ent["months"].get(mm, 0)}
                           for mm in range(1, 13)],
            })
        return {"years": out, "total": sum(e["count"] for e in out)}

    def _kind_counts(self, query, user):
        """Сколько файлов в каждом пункте воронки при текущих фильтрах.

        Зачем: человек должен видеть, что «Фото и видео» — это ровно сумма
        «Фото» + «Видео» без скрытых, а «Скрытые» живут отдельно. Без цифр
        приходится верить на слово, и любой пропавший файл выглядит дефектом.
        """
        base = {k: list(v) for k, v in query.items()}
        for k in ("kind", "hidden", "fav", "notes", "limit", "offset", "sem",
                  "sort", "scope"):
            base.pop(k, None)
        out = {}
        for code in ("all", "visible", "photo", "video", "fav", "notes", "hidden"):
            q = {k: list(v) for k, v in base.items()}
            if code == "all":
                # «Всё» — с тем, что спрятано; «visible» («Фото и видео») — без него
                q["scope"] = ["all"]
            elif code in ("photo", "video"):
                q["kind"] = [code]
            elif code == "fav":
                q["fav"] = ["1"]
            elif code == "notes":
                q["notes"] = ["1"]
            elif code == "hidden":
                # кому «Скрытые» недоступны — у того их и нет, а не «столько же,
                # сколько всего» (фильтр просто игнорируется правами)
                if not (user["is_admin"] or can_hide(user)):
                    with db() as conn:
                        if "hidden" not in funnel_kinds(conn):
                            out["hidden"] = 0
                            continue
                q["hidden"] = ["1"]
            where, params = self._filters(q, user)
            if where is None:
                out[code] = 0
                continue
            where, params = self._year_month_filters(where, params, q)
            clause = (" WHERE " + " AND ".join(where)) if where else ""
            with db() as conn:
                out[code] = conn.execute(
                    "SELECT COUNT(*) FROM photos" + clause, params).fetchone()[0]
        return {"counts": out}

    def _duplicates(self, query, user):
        """Группы почти одинаковых фото: копии файлов и кадры одной серии.

        Считает сервис поиска по векторам (косинус выше порога → одна группа).
        Здесь только обогащение: имя, размер, дата, миниатюра и «сколько
        освободится, если оставить по одному». Экран админский: удаление
        необратимо (файл уезжает в корзину), обычному человеку это не показываем.
        """
        try:
            t = float(query.get("t", ["0.999"])[0] or 0.999)
        except ValueError:
            t = 0.999
        t = min(max(t, 0.95), 0.9999)
        try:
            limit = min(int(query.get("limit", ["60"])[0] or 60), 300)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 60, 0

        # auto=1 — «отметить сразу все группы»: экран листает по 40 групп,
        # а лишних фото в библиотеке тысячи, поэтому набор для удаления
        # считает сервер по всему кэшу, а не клиент по загруженной странице.
        want_auto = (query.get("auto", ["0"])[0] or "0") not in ("", "0", "false")
        out = {"ok": True, "threshold": t, "total_groups": 0, "total_photos": 0,
               "extra": 0, "extra_bytes": 0, "groups": [], "limit": limit,
               "offset": offset, "semantic": False}
        now = time.time()
        cached = rt.DUP_CACHE.get("data")
        if (cached and not rt.DUP_CACHE.get("stale")
                and rt.DUP_CACHE.get("key") == round(t, 4)
                and now - rt.DUP_CACHE.get("ts", 0) < rt.DUP_TTL):
            return self._dups_pack(cached, out, limit, offset, want_auto)

        payload, err = self._dups_fetch(t)
        if payload is None:
            out["error"] = err
            return out
        raw = payload.get("groups") or []
        if not raw:
            out["semantic"] = True
            return out

        # все id одним запросом: 7 тысяч строк — это мгновенно
        ids = []
        for g in raw:
            ids.extend(g.get("ids") or [])
        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, hidden,"
                " COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE id IN (" + marks + ")", ids).fetchall()
        by_id = {r["id"]: r for r in rows}

        groups = []
        for g in raw:
            members = [by_id[i] for i in (g.get("ids") or []) if i in by_id]
            if len(members) < 2:
                continue
            sizes = [int(m["size"] or 0) for m in members]
            # лишнее = всё, кроме самого большого файла группы
            extra_bytes = sum(sizes) - max(sizes)
            groups.append({
                "n": len(members),
                "extra_bytes": extra_bytes,
                "items": [{
                    "id": int(m["id"]),
                    "name": m["name"],
                    "path": m["path"],
                    "size": int(m["size"] or 0),
                    "w": m["w"],
                    "h": m["h"],
                    "kind": m["kind"],
                    # скрытые тоже в группе: их нечего удалять повторно,
                    # но админ должен видеть, что эта копия уже спрятана
                    "hidden": bool(m["hidden"]),
                    "ts": m["ts"],
                } for m in members],
            })
        # сначала те группы, где освободится больше всего места
        groups.sort(key=lambda x: (-x["extra_bytes"], -x["n"]))
        data = {
            "threshold": t,
            "groups": groups,
            "total_groups": len(groups),
            "total_photos": sum(g["n"] for g in groups),
            "extra": sum(g["n"] - 1 for g in groups),
            "extra_bytes": sum(g["extra_bytes"] for g in groups),
        }
        rt.DUP_CACHE.update({"key": round(t, 4), "ts": now, "data": data, "stale": False})
        out["semantic"] = True
        return self._dups_pack(data, out, limit, offset, want_auto)

    def _dups_fetch(self, threshold):
        """Сырые группы от сервиса поиска. limit=0 — «все группы одним куском»."""
        if not rt.SEARCH_URL:
            return None, "сервис поиска не настроен (SEARCH_URL)"
        body = {"threshold": threshold, "min_group": 2, "limit": 0}
        try:
            req = urllib.request.Request(
                rt.SEARCH_URL + "/dups",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=rt.SEARCH_TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8")), None
        except Exception as e:  # noqa: BLE001
            return None, "сервис поиска недоступен: %s" % type(e).__name__

    def _dups_pack(self, data, out, limit, offset, auto=False):
        """Отдать страницу групп + общие цифры (одно место для кэша и расчёта)."""
        out["threshold"] = data["threshold"]
        out["total_groups"] = data["total_groups"]
        out["total_photos"] = data["total_photos"]
        out["extra"] = data["extra"]
        out["extra_bytes"] = data["extra_bytes"]
        page = data["groups"][offset:offset + limit]
        items = []
        for g in page:
            row = {"n": g["n"], "extra_bytes": g["extra_bytes"], "items": []}
            for m in g["items"]:
                thumb = "/img/tv/thumb/?p=" + urlquote(m["path"], safe="")
                row["items"].append({
                    "id": m["id"], "name": m["name"], "size": m["size"],
                    "w": m["w"], "h": m["h"], "kind": m["kind"],
                    "hidden": bool(m.get("hidden")),
                    "ts": m["ts"], "thumb": thumb,
                })
            items.append(row)
        out["groups"] = items
        if auto:
            # Параллельные списки вместо словаря: 6 тысяч пар «id — размер»
            # это ~120 КБ, а объект с ключами-строками вдвое дороже.
            ids, sizes, total = [], [], 0
            for g in data["groups"]:
                its = g["items"]
                best = 0
                for i in range(1, len(its)):
                    if its[i]["size"] > its[best]["size"]:
                        best = i
                for i, m in enumerate(its):
                    if i == best:
                        continue
                    ids.append(m["id"])
                    sizes.append(m["size"])
                    total += m["size"]
            out["auto"] = {"ids": ids, "sizes": sizes,
                           "count": len(ids), "bytes": total}
        return out

    def _memories(self, query, user):
        """«В этот день»: что снимали в это же число в прошлые годы.

        День считаем в поясе смотрящего: контейнер живёт в UTC, и снимок
        вечером 29 декабря по Омску лежит в базе как 29 декабря — без пояса
        он бы уехал в чужое число. Текущий год не показываем: «год назад» —
        это воспоминание, а сегодняшние снимки человек и так видел.
        """
        tz = self._tz_mod(query)
        vis, vparams = access_sql(user)
        if vis is None:
            return {"day": "", "years": [], "total": 0}
        with db() as conn:
            day = conn.execute(
                "SELECT strftime('%m-%d', 'now', " + tz + ")").fetchone()[0]
            now_year = int(conn.execute(
                "SELECT strftime('%Y', 'now', " + tz + ")").fetchone()[0])
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts,"
                " CAST(strftime('%Y', COALESCE(taken, mtime), 'unixepoch', "
                + tz + ") AS INTEGER) AS y"
                " FROM photos WHERE " + vis +
                " AND strftime('%m-%d', COALESCE(taken, mtime), 'unixepoch', "
                + tz + ") = ?"
                " AND hidden = 0"
                " ORDER BY COALESCE(taken, mtime) DESC", vparams + [day]).fetchall()
        by_year = {}
        for r in rows:
            y = r["y"]
            if y is None or y >= now_year:
                continue
            by_year.setdefault(y, []).append(r)
        years = []
        # Свежие годы первыми, старые — не больше восьми: полка не должна
        # превращаться во второй архив.
        for y in sorted(by_year, reverse=True)[:8]:
            group = by_year[y]
            years.append({
                "year": y,
                "ago": now_year - y,
                "count": len(group),
                "photos": [self._photo_out(r, 0, user) for r in group[:6]],
            })
        total = sum(e["count"] for e in years)
        return {"day": day, "years": years, "total": total}
