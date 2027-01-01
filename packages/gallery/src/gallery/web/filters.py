"""Фильтры выдачи: даты, папки, люди, скрытое и подсчёт id.

Здесь нет ни одного слова о смысле запроса: только SQL, который сужает
выборку. Разбор запроса и смысловые попадания живут в `search.py`, и это
разделение не косметическое — фильтрами пользуется и лента, и таймлайн,
а смыслом только сам поиск.
"""

from .. import runtime as rt
from ..rights import access_sql
from ..rights import allowed_path
from ..rights import can_hide
from ..db import db
from ..textutil import fold
from ..settings_store import funnel_kinds
from ..settings_store import hide_cond
from ..textutil import like_prefix
from ..textutil import notes_match_sql
from ..textutil import safe_path
import time
import urllib
from ..rights import valbum_can_view
from ..rights import visible_sql

class FiltersMixin:
    def _search_alive(self):
        """Быстрая проверка сервиса с кэшем на 30 с: не дёргаем его на каждый запрос."""
        if not rt.SEARCH_URL:
            return False
        now = time.time()
        if rt.SEARCH_HEALTH["ok"] is not None and now - rt.SEARCH_HEALTH["ts"] < rt.SEARCH_HEALTH_TTL:
            return rt.SEARCH_HEALTH["ok"]
        ok = False
        try:
            req = urllib.request.Request(rt.SEARCH_URL + "/health",
                                        headers=rt.SEARCH_HEADERS)
            with urllib.request.urlopen(req, timeout=6) as r:
                ok = r.status == 200
        except Exception:
            ok = False
        rt.SEARCH_HEALTH["ok"] = ok
        rt.SEARCH_HEALTH["ts"] = now
        return ok

    def _filters(self, query, user):
        """Общие фильтры: права + документы + папка + поиск. (where, params) или (None, None)."""
        # «Скрытые» — отдельная галочка воронки: там нужны ВСЕ скрытые файлы,
        # включая спрятанные автоматикой. Обычная лента наоборот вычитает их,
        # поэтому права считаем по-разному: с исключением документов и без.
        want_hidden = (query.get("hidden", [""])[0] or "").strip().lower() \
            in ("1", "true", "yes")
        # ?scope=all — пункт «Всё»: вообще всё, включая спрятанное руками
        # и моделями. Нужен рядом с «Фото и видео» (оно намеренно без скрытого).
        # Обычному пользователю такой режим не выдаём: scope игнорируется.
        scope_all = (query.get("scope", [""])[0] or "").strip().lower() == "all" \
            and (user["is_admin"] or can_hide(user))
        allowed_hidden = False
        if want_hidden:
            if user["is_admin"] or can_hide(user):
                allowed_hidden = True
            else:
                with db() as conn:
                    allowed_hidden = "hidden" in funnel_kinds(conn)
        if allowed_hidden or scope_all:
            vis, vparams = visible_sql(user)
        else:
            vis, vparams = access_sql(user)
        if vis is None:
            return None, None
        where, params = [vis], list(vparams)
        dir_filter = query.get("dir", [""])[0]
        if dir_filter:
            real = safe_path(dir_filter)
            if not real or not allowed_path(real, user):
                return None, None
            where.append("path LIKE ? ESCAPE '\\'")
            params.append(like_prefix(real) + "/%")
        # ?kind=video — только видео, ?kind=photo — только снимки, пусто — всё
        kind = (query.get("kind", [""])[0] or "").strip()
        if kind in ("photo", "video"):
            where.append("kind = ?")
            params.append(kind)
        # ?valbum=N — содержимое виртуального альбома
        valbum = (query.get("valbum", [""])[0] or "").strip()
        if valbum:
            try:
                vid = int(valbum)
            except ValueError:
                return None, None
            with db() as conn:
                if not valbum_can_view(user, vid, conn):
                    return None, None
            where.append("id IN (SELECT photo_id FROM album_photos WHERE album_id = ?)")
            params.append(vid)
        # ?cluster=1,2 — только фото этих людей. Служебный параметр: его
        # ставит разбор запроса («день рождения Вовы» → cluster=3).
        cluster = (query.get("cluster", [""])[0] or "").strip()
        if cluster:
            cids = [int(c) for c in cluster.split(",") if c.strip().isdigit()]
            if cids:
                where.append("id IN (SELECT photo_id FROM face_member"
                             " WHERE cluster_id IN (" + ",".join("?" * len(cids)) + "))")
                params.extend(cids)
        # ?mmdd=05-14 — только снимки этого календарного дня (месяц-день).
        # Так работает «день рождения мамы»: дата берётся из карточки человека.
        # ?day=MM-DD — «в этот день»: одно и то же число в прошлые годы.
        # Тот же SQL, что у mmdd (его ставит разбор «дня рождения»), но это
        # отдельный параметр: клиенты присылают его из полки воспоминаний.
        day_only = (query.get("day", [""])[0] or "").strip()
        mmdd = day_only or (query.get("mmdd", [""])[0] or "").strip()
        if mmdd:
            days = [d for d in mmdd.split(",") if len(d) == 5]
            if days:
                where.append(
                    "strftime('%m-%d', COALESCE(taken, mtime), 'unixepoch', "
                    + self._tz_mod(query) + ") IN (" + ",".join("?" * len(days)) + ")")
                params.extend(days)
        # ?mmonly=01 — весь этот месяц во всех годах. Нужен «дню рождения
        # мамы»: смысл праздника ищем только в её месяце, а не по всей библиотеке.
        mmonly = (query.get("mmonly", [""])[0] or "").strip()
        if mmonly:
            mons = [int(m) for m in mmonly.split(",")
                    if m.strip().isdigit() and 1 <= int(m) <= 12]
            if mons:
                where.append(
                    "CAST(strftime('%m', COALESCE(taken, mtime), 'unixepoch', "
                    + self._tz_mod(query) + ") AS INTEGER) IN ("
                    + ",".join("?" * len(mons)) + ")")
                params.extend(mons)
        # ?fav=1 — только личное избранное (и фото, и видео)
        if (query.get("fav", [""])[0] or "").strip().lower() in ("1", "true", "yes"):
            where.append("id IN (SELECT photo_id FROM favorites WHERE user_id = ?)")
            params.append(user["id"])
        # ?place= — всё из этого места. Тап по городу в подписи раньше
        # превращался в текстовый поиск и подмешивал смысловые совпадения
        # из других городов; тут фильтр точный, по названию места.
        plc = (query.get("place", [""])[0] or "").strip()
        if plc:
            where.append("place_fold = ?")
            params.append(fold(plc))
        # ?notes=1 — только файлы с заметками (пункт воронки «С заметками»).
        if (query.get("notes", [""])[0] or "").strip().lower() in ("1", "true", "yes"):
            where.append("id IN (SELECT photo_id FROM photo_notes)")
        # ?hidden=1 — только скрытые. Пункт «Скрытые» в воронке — отдельная
        # галочка, а не «показывать всё». Раньше у админа без этой галочки
        # фильтра не было вовсе, и скрытые лезли в обычную ленту (дефект 27.12).
        if allowed_hidden:
            # и спрятанное вручную, и спрятанное моделями документов/мусора:
            # иначе админ видел счётчик «скрыто 1700», а в воронке — единицы
            auto, aparams = hide_cond()
            where.append("(hidden = 1 OR " + auto + ")")
            params.extend(aparams)
        elif scope_all:
            # «Всё» — не вычитаем ни ручное скрытие, ни автоскрытие моделей
            pass
        else:
            # скрытые файлы не видит никто, кроме админа: он же должен их вернуть
            where.append("hidden = 0")
        text = (query.get("q", [""])[0] or "").strip()
        if text and not query.get("sem"):
            # Ищем одновременно по имени файла и по имени человека на фото.
            # «Вова» найдёт и «Вова.jpg», и все снимки, где отмечен человек Вова.
            needle = fold(text)
            if needle:
                pat = "%" + like_prefix(needle) + "%"
                # Третье условие — место съёмки: «Омск», «Адлер» находят
                # снимки оттуда, даже если в имени файла города нет вовсе.
                nsql, nparams = notes_match_sql(text)
                where.append(
                    "(name_fold LIKE ? ESCAPE '\\' OR place_fold LIKE ? ESCAPE '\\'"
                    " OR id IN ("
                    "SELECT fm.photo_id FROM face_member fm"
                    " JOIN face_alias fa ON fa.cluster_id = fm.cluster_id"
                    " WHERE fa.alias_fold LIKE ? ESCAPE '\\')"
                    + (" OR " + nsql if nsql else "") + ")")
                params.append(pat)
                params.append(pat)
                params.append(pat)
                params.extend(nparams)
        return where, params

    def _tz_mod(self, query):
        """Часовой пояс браузера как модификатор SQLite.

        Контейнер живёт в UTC, а фото человек смотрит в своём поясе. Без этого
        снимок от 31.12.2019 22:16 UTC показывается как 01.01.2020, но попадает
        в фильтр «2019» — дата в подписи и дата в фильтре расходятся.
        Клиент присылает смещение в минутах от UTC (getTimezoneOffset с обратным
        знаком). Если не прислал — ведём себя как раньше, по локальному времени.
        """
        raw = (query.get("tz", [""])[0] or "").strip().lstrip("+")
        try:
            minutes = int(raw)
        except (TypeError, ValueError):
            return "'localtime'"
        if abs(minutes) > 18 * 60:
            return "'localtime'"
        return "'%+d minutes'" % minutes

    def _year_month_filters(self, where, params, query, with_month=True):
        """Добавляет фильтр по году (и опционально месяцу) из EXIF/mtime."""
        ts = "COALESCE(taken, mtime)"
        tz = self._tz_mod(query)
        year = (query.get("year", [""])[0] or "").strip()
        month = (query.get("month", [""])[0] or "").strip()
        if year.isdigit():
            where.append("CAST(strftime('%Y', " + ts +
                         ", 'unixepoch', " + tz + ") AS INTEGER) = ?")
            params.append(int(year))
            if with_month and month.isdigit() and 1 <= int(month) <= 12:
                where.append("CAST(strftime('%m', " + ts +
                             ", 'unixepoch', " + tz + ") AS INTEGER) = ?")
                params.append(int(month))
        return where, params

    def _view_ids(self, query, user):
        """id всей текущей выборки, в том же порядке, что и лента.

        Нужно кнопке «Собрать альбом»: человек уже отобрал место или запрос,
        и хочет альбом ровно из этих снимков, а не выделять 300 плиток руками.
        """
        text = (query.get("q", [""])[0] or "").strip()
        if not text:
            return self._ids_sql(query, user)[:rt.ID_MAX]
        base_q = dict(query)
        base_q["q"] = [""]
        where, params = self._filters(base_q, user)
        if where is None:
            return []
        where, params = self._year_month_filters(where, params, query)
        needle = fold(text)
        pat = "%" + like_prefix(needle) + "%"
        head = like_prefix(needle) + "%"
        sql = ("SELECT id FROM photos WHERE " + " AND ".join(where) +
               " AND (name_fold LIKE ? ESCAPE '\\' OR place_fold LIKE ? ESCAPE '\\')"
               " ORDER BY CASE WHEN name_fold LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END,"
               " COALESCE(taken, mtime) DESC LIMIT ?")
        with db() as conn:
            pool = [r[0] for r in conn.execute(sql, params + [pat, pat, head, rt.ID_MAX])]
        seen = set(pool)
        # заметки идут сразу за именами файлов, как и в выдаче поиска
        nsql, nparams = notes_match_sql(text)
        if nsql:
            with db() as conn:
                for (pid,) in conn.execute(
                        "SELECT id FROM photos WHERE " + " AND ".join(where) +
                        " AND " + nsql + " ORDER BY COALESCE(taken, mtime) DESC"
                        " LIMIT ?", params + nparams + [rt.ID_MAX]):
                    if pid not in seen:
                        seen.add(pid)
                        pool.append(pid)
        if self._search_alive():
            for pid in self._sem_hits(text, rt.ID_MAX)[0] or []:
                if pid not in seen:
                    seen.add(pid)
                    pool.append(pid)
        return pool[:rt.ID_MAX]

    def _ids(self, query, user):
        """GET /api/ids: что именно уйдёт в альбом, если нажать «Собрать»."""
        ids = self._view_ids(query, user)
        return {"ids": ids, "total": len(ids),
                "truncated": len(ids) >= rt.ID_MAX}

    def _ids_sql(self, query, user):
        """Все id под фильтры, без лимита страницы. Для дерева годов."""
        q = dict(query)
        q["q"] = [""]
        where, params = self._filters(q, user)
        if where is None:
            return []
        where, params = self._year_month_filters(where, params, query)
        sql = ("SELECT id FROM photos WHERE " + " AND ".join(where) +
               " ORDER BY COALESCE(taken, mtime) DESC")
        with db() as conn:
            return [r[0] for r in conn.execute(sql, params)]

    def _birth_ids(self, query, user, clusters, days, sem_text):
        """Те же снимки, что отдаёт _birthday_search, но только id.

        Ступени обязаны совпадать с поиском, иначе «найдено 18», а в годах 0.
        """
        win = self._birth_window(days)
        months = sorted({d[:2] for d in win if len(d) == 5})
        cos = {}
        if fold(sem_text) and self._search_alive():
            meta = self._sem_hits(sem_text, rt.SEARCH_MAX_K)[2] or {}
            cos = meta.get("cos") or {}

        def sql_ids(extra, drop_cluster=False):
            q = {k: list(v) for k, v in query.items()}
            q["q"] = [""]
            if drop_cluster:
                q.pop("cluster", None)
            else:
                q["cluster"] = [",".join(str(c) for c in clusters)]
            q.update(extra)
            return self._ids_sql(q, user)

        def likes(ids):
            return [i for i in ids if i in cos]

        if win:
            ids = sql_ids({"mmdd": [",".join(win)]})
            if ids:
                return ids
        if months:
            ids = sql_ids({"mmonly": [",".join(months)]})
            if likes(ids):
                return likes(ids)
            if ids:
                return ids
        if win:
            kept = likes(sql_ids({"mmdd": [",".join(win)]}, drop_cluster=True))
            if kept:
                return kept
        ids = sql_ids({})
        return likes(ids) or ids

    def _search_pool_ids(self, query, user, text):
        """Те же id, что вернёт /api/search по этому тексту: имя файла + смысл.

        Нужно дереву годов: текстовый фильтр `_filters` оставляет только
        совпадения по имени файла, поэтому «найдено 1021», а в годах 87 —
        расхождение, которое Вова заметил 27.12.
        """
        base_q = dict(query)
        base_q["q"] = [""]
        where, params = self._filters(base_q, user)
        if where is None:
            return None
        where, params = self._year_month_filters(where, params, query)
        needle = fold(text)
        file_ids = []
        if needle:
            pat = "%" + like_prefix(needle) + "%"
            head = like_prefix(needle) + "%"
            sql = ("SELECT id FROM photos WHERE " + " AND ".join(where) +
                   " AND name_fold LIKE ? ESCAPE '\\' ORDER BY CASE WHEN"
                   " name_fold LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END,"
                   " COALESCE(taken, mtime) DESC LIMIT ?")
            with db() as conn:
                file_ids = [r[0] for r in conn.execute(
                    sql, params + [pat, head, rt.SEARCH_MAX_K])]
        sem_ids = []
        if needle and self._search_alive():
            sem_ids = self._sem_hits(text, rt.SEARCH_MAX_K)[0] or []
        seen, pool = set(), []
        for pid in file_ids + list(sem_ids):
            if pid not in seen:
                seen.add(pid)
                pool.append(pid)
        return pool
