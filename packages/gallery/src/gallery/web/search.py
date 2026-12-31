"""Поиск: разбор запроса, смысловые попадания, фильтры."""

from datetime import timedelta

from .. import runtime as rt
from ..names import BIRTH_WORDS
from ..names import KIN_INDEX
from ..names import QUERY_NOISE
from ..rights import access_sql
from ..rights import allowed_path
from ..rights import can_hide
from datetime import datetime
from ..db import db
from ..textutil import fold
from ..textutil import fold2
from ..settings_store import funnel_kinds
from ..settings_store import hide_cond
from ..names import is_birthday_query
import json
from ..textutil import like_prefix
from ..names import name_forms
from ..textutil import notes_match_sql
import re
from ..textutil import safe_path
import time
import urllib
from ..rights import valbum_can_view
from ..rights import visible_sql


class SearchMixin:
    def _search_alive(self):
        """Быстрая проверка сервиса с кэшем на 30 с: не дёргаем его на каждый запрос."""
        if not rt.SEARCH_URL:
            return False
        now = time.time()
        if rt.SEARCH_HEALTH["ok"] is not None and now - rt.SEARCH_HEALTH["ts"] < rt.SEARCH_HEALTH_TTL:
            return rt.SEARCH_HEALTH["ok"]
        ok = False
        try:
            with urllib.request.urlopen(rt.SEARCH_URL + "/health", timeout=6) as r:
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

    def _classify(self, conn, text):
        """Имя человека из настроек или описание кадра — различаем сами.

        Пользователь не должен выбирать режим вручную. Если строка совпала с
        именем, которое он сам присвоил лицу, — это человек; всё остальное
        считаем описанием и отдаём смысловому поиску.

        Три ступени, от надёжной к рискованной:
          1. Вся строка = имя («Вова», «Полина»).
          2. Начало имени от трёх букв («Влад» → «Владимир»). С двух букв
             нельзя: «в», «на», «по» стали бы людьми.
          3. Имя стоит отдельным словом внутри фразы («Вова на море»).
             Тогда ищем именно этого человека.
        """
        needle = fold(text)
        if not needle:
            return {"kind": "text"}
        row = conn.execute("SELECT alias_fold FROM face_alias"
                           " WHERE alias_fold = ? LIMIT 1", (needle,)).fetchone()
        if row is not None:
            return {"kind": "person", "alias": row[0]}
        if len(needle) >= 3:
            row = conn.execute(
                "SELECT alias_fold FROM face_alias"
                " WHERE alias_fold LIKE ? ESCAPE '\\' LIMIT 1",
                (like_prefix(needle) + "%",)).fetchone()
            if row is not None:
                return {"kind": "person", "alias": row[0]}
        # имя внутри фразы: проверяем каждое слово отдельно
        for word in text.replace(",", " ").split():
            part = fold(word)
            if len(part) < 3:
                continue
            row = conn.execute("SELECT alias_fold FROM face_alias"
                               " WHERE alias_fold = ? LIMIT 1", (part,)).fetchone()
            if row is not None:
                return {"kind": "person", "alias": row[0]}
        return {"kind": "text"}

    def _ask_places(self, conn):
        """Названия мест из архива — по ним узнаём город в свободной фразе."""
        now = time.time()
        if rt.ASK_PLACES["list"] and now - rt.ASK_PLACES["ts"] < rt.ASK_PLACES_TTL:
            return rt.ASK_PLACES["list"]
        rows = conn.execute(
            "SELECT DISTINCT place FROM photos"
            " WHERE place IS NOT NULL AND place <> '' LIMIT 4000").fetchall()
        out = []
        for r in rows:
            name = (r["place"] or "").strip()
            key = fold(name)
            if len(key) >= 4:
                out.append((key, name))
        # длинные раньше: «Нижний Новгород» должен победить «Новгород»
        out.sort(key=lambda x: -len(x[0]))
        rt.ASK_PLACES["list"] = out
        rt.ASK_PLACES["ts"] = now
        return out

    def _ask_extract(self, conn, text):
        """Год, месяцы, сезон и город из фразы. Возвращает остаток текста.

        Ничего не гадаем: год — только четыре цифры, город — только из тех,
        что реально есть в архиве. Всё найденное вырезаем из строки описания,
        иначе смысловой поиск начнёт искать «2019» по картинкам.
        """
        words = text.replace(",", " ").split()
        drop = [False] * len(words)
        years = []
        months = []
        place = ""

        # 1) год
        for i, w in enumerate(words):
            m = rt.ASK_YEAR_RE.search(w)
            if m:
                years.append(int(m.group(1)))
                drop[i] = True
        years = sorted(set(years))
        year = years[0] if len(years) == 1 else None

        # 2) «в этом году», «в прошлом году», «позапрошлом»
        lowered = [fold(w) for w in words]
        for i, w in enumerate(lowered):
            if w in ("этом", "этот") and i + 1 < len(lowered) \
                    and lowered[i + 1] in ("году", "год"):
                years = [int(time.strftime("%Y", time.gmtime()))]
                year = years[0]
                drop[i] = drop[i + 1] = True
            elif w in ("прошлом", "прошлый") and i + 1 < len(lowered) \
                    and lowered[i + 1] in ("году", "год"):
                year = int(time.strftime("%Y", time.gmtime())) - 1
                years = [year]
                drop[i] = drop[i + 1] = True
            elif w in ("позапрошлом", "позапрошлый") and i + 1 < len(lowered) \
                    and lowered[i + 1] in ("году", "год"):
                year = int(time.strftime("%Y", time.gmtime())) - 2
                years = [year]
                drop[i] = drop[i + 1] = True

        # 2б) «прошлым летом», «этим летом», «прошлой зимой»
        for i, w in enumerate(lowered):
            if i + 1 >= len(lowered):
                continue
            nxt = lowered[i + 1]
            if nxt not in rt.ASK_SEASONS:
                continue
            if w in ("прошлым", "прошлой", "прошлую", "прошлого"):
                # сезон тянется через Новый год: «прошлой зимой» в январе —
                # это зима начавшегося года, а не прошлого. Поэтому просто
                # берём предыдущий год от текущего сезона.
                year = int(time.strftime("%Y", time.gmtime()))
                if nxt in ("зима", "зиму", "зимой", "зимы", "зимние"):
                    if int(time.strftime("%m", time.gmtime())) >= 12:
                        year = year - 1
                else:
                    year = year - 1 if nxt not in ("весна", "весной",
                                                   "весну", "весны") \
                        and int(time.strftime("%m", time.gmtime())) < 6 \
                        else year - 1
                years = [year]
                drop[i] = True
            elif w in ("этим", "этой", "эту", "этого"):
                year = int(time.strftime("%Y", time.gmtime()))
                years = [year]
                drop[i] = True

        # 3) сезон и месяцы
        for i, w in enumerate(lowered):
            if w in rt.ASK_SEASONS:
                months.extend(rt.ASK_SEASONS[w])
                drop[i] = True
            elif w in rt.ASK_MONTHS:
                months.append(rt.ASK_MONTHS[w])
                drop[i] = True
        months = sorted(set(months))

        # 4) город: ищем самую длинную фразу из подряд идущих слов
        keys = [fold(w) for w in words]
        best = None
        for key, name in self._ask_places(conn):
            parts = key.split()
            n = len(parts)
            for i in range(len(keys) - n + 1):
                if keys[i:i + n] == parts and not any(drop[i:i + n]):
                    if best is None or n > best[0]:
                        best = (n, i, name)
                    break
        if best:
            n, i, name = best
            place = name
            for j in range(i, i + n):
                drop[j] = True

        rest = " ".join(w for k, w in enumerate(words)
                        if not drop[k] and fold(w) not in rt.ASK_NOISE)
        return {"years": years, "year": year, "months": months,
                "place": place, "rest": rest}

    def _parse_query(self, conn, text, user):
        """Разбирает строку на человека и описание.

        «День рождения Вовы» → человек Вова, описание «день рождения».
        «Мама на море» → человек по личной родне того, кто смотрит.

        Порядок предпочтений: длинное совпадение важнее короткого
        («баба ната» целиком, а не «ната»), личный термин важнее
        общего псевдонима. Кластеров может быть несколько: одинаковое имя
        у двух людей — не повод выбирать за человека, вернём обоих.
        """
        words = [w for w in text.replace(",", " ").split() if w]
        if not words:
            return {"clusters": [], "rest": text}
        # формы личных терминов: мама → мамы, маме, мамин…
        kin = {}
        kin_term = {}
        for row in conn.execute(
                "SELECT term, cluster_id FROM user_kin WHERE user_id = ?",
                (user["id"],)):
            for form in name_forms(row["term"]):
                # список, а не одно значение: «брат» может быть закреплён
                # за двумя людьми, и в поиске нужны оба
                ids = kin.setdefault(form, [])
                if row["cluster_id"] not in ids:
                    ids.append(row["cluster_id"])
                # канонический термин для ответа («фото брата», а не «братом»)
                kin_term.setdefault(form, row["term"])
        best = None
        total = len(words)
        for size in (3, 2, 1):
            for i in range(total - size + 1):
                span = " ".join(words[i:i + size])
                key = fold2(span)
                if len(key) < 3:
                    continue
                hit = kin.get(key)
                if hit:
                    cand = (size, 1, -i, hit, kin_term.get(key, span), "kin")
                else:
                    rows = conn.execute(
                        "SELECT DISTINCT cluster_id FROM name_form"
                        " WHERE form_fold = ?", (key,)).fetchall()
                    if not rows and size >= 2:
                        # Порядок слов человек не помнит: «Юра Селюнин» — тот же
                        # человек, что «Селюнин Юра». Точное совпадение всё равно
                        # важнее (ранг 0 против -1), но набор слов — тоже имя.
                        hits = self._name_set_clusters(
                            conn, [fold2(w) for w in words[i:i + size]])
                        if hits:
                            cand = (size, -1, -i, hits, span, "name")
                            if best is None or cand[:3] > best[:3]:
                                best = cand
                        continue
                    if not rows:
                        continue
                    cand = (size, 0, -i, [r["cluster_id"] for r in rows],
                            span, "name")
                if best is None or cand[:3] > best[:3]:
                    best = cand
        if best is None:
            # Родственный термин, который ни за кем не закреплён: «папа» в
            # запросе есть, а в user_kin его нет. Без этого смысловой поиск
            # выдавал за день рождения чужие праздники за все годы (27.12).
            unbound = ""
            for w in words:
                k = fold2(w)
                if k in KIN_INDEX:
                    unbound = w
                    break
            # остаток без служебных слов и без слов повода: по нему клиент
            # поймёт, какое имя не нашлось
            rest_words = [w for w in words if fold(w) not in QUERY_NOISE]
            rest_wo_birth = [w for w in rest_words
                             if fold2(w) not in BIRTH_WORDS]
            return {"clusters": [], "rest": " ".join(rest_wo_birth),
                    "rest_full": " ".join(rest_words),
                    "birthday": is_birthday_query(words),
                    "kin_unbound": unbound}
        size, _, neg_i, clusters, label, kind = best
        i = -neg_i
        key_words = [fold2(w) for w in words[i:i + size]]
        if kind == "name":
            clusters = self._rank_clusters(conn, clusters, key, key_words)
            # показываем каноническое имя кластера, а не падеж из запроса
            names = []
            for cid in clusters[:4]:
                row = conn.execute("SELECT name FROM face_cluster WHERE id = ?",
                                   (cid,)).fetchone()
                if row and row["name"] and row["name"] not in names:
                    names.append(row["name"])
            if names:
                label = " / ".join(names)
        rest_words = [w for j, w in enumerate(words)
                      if not (i <= j < i + size)]
        rest_words = [w for w in rest_words if fold(w) not in QUERY_NOISE]
        rest_full = " ".join(rest_words)
        birthday = is_birthday_query(words)
        rest_wo_birth = [w for w in rest_words if fold2(w) not in BIRTH_WORDS]
        return {"clusters": clusters, "person": label, "kind": kind,
                "rest": " ".join(rest_wo_birth), "rest_full": rest_full,
                "birthday": bool(birthday)}

    def _name_set_clusters(self, conn, keys):
        """Кластеры, в псевдониме которых есть все эти слова (в любом порядке).

        Нужно для «Юра Селюнин»: в базе человек записан как «Селюнин Юра», а
        целиком такая строка после fold2 — «селюнинюра», и точного совпадения
        с записью в другом порядке не будет.
        """
        keys = {k for k in keys if len(k) >= 3}
        if len(keys) < 2:
            return []
        out = []
        for r in conn.execute("SELECT cluster_id, alias FROM face_alias"):
            have = {fold2(w) for w in re.split(r"[\s\-—]+", (r["alias"] or "").strip()) if w}
            if keys <= have and r["cluster_id"] not in out:
                out.append(r["cluster_id"])
        return out

    def _rank_clusters(self, conn, clusters, key, key_words=None):
        """Порядок людей в выдаче: первым — тот, у кого записано только имя.

        «Юра» — это папа, «Селюнин Юра» — друг. Оба должны найтись (одно имя
        у двух людей — не повод выбирать за человека), но первым идёт человек
        без фамилии: раз фамилию не пишут, это кто-то свой (30.12).

        Дальше по убыванию точности:
          0 — псевдоним из одного слова, ровно как в запросе («Юра»);
          1 — полное имя совпало целиком («Селюнин Юра»);
          2 — совпало имя внутри полного («Юра» в «Селюнин Юра»);
          3 — совпала фамилия («Селюнин» в «Селюнин Юра»).
        """
        wanted = {k for k in (key_words or [key]) if k}

        def rank(cid):
            best = 9
            rows = conn.execute(
                "SELECT alias FROM face_alias WHERE cluster_id = ?", (cid,)).fetchall()
            for r in rows:
                alias = r["alias"] or ""
                words = [w for w in re.split(r"[\s\-—]+", alias.strip()) if w]
                folded = [fold2(w) for w in words]
                if len(words) == 1 and folded[0] == key:
                    best = min(best, 0)
                elif len(words) > 1 and set(folded) == wanted:
                    # все слова запроса — это и есть имя этого человека
                    best = min(best, 1)
                elif len(words) > 1 and key in folded:
                    # имя стоит последним словом («Селюнин Юра») — оно важнее
                    # фамилии: по имени ищут чаще
                    best = min(best, 2 if folded[-1] == key else 3)
            return best

        return sorted(clusters, key=lambda cid: (rank(cid), cid))

    @staticmethod
    @staticmethod
    def _birth_sem(parsed):
        """Чем искать сами праздники, если точной даты нет.

        «день рождения мамы» → «день рождения» (слова даты в rest уже вырезаны).
        Если человек добавил описание («день рождения мамы на даче») — берём его
        целиком: тогда ищем дачу среди её праздников.
        """
        rest_words = [w for w in (parsed.get("rest") or "").split() if w]
        if rest_words:
            return " ".join(rest_words)
        return "день рождения"

    def _sem_hits(self, text, k):
        """Запрос к сервису смыслового поиска. (order, scores, meta) или ошибка."""
        body = {"q": text, "k": k, "offset": 0}
        try:
            req = urllib.request.Request(
                rt.SEARCH_URL + "/search",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=rt.SEARCH_TIMEOUT) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            rt.SEARCH_HEALTH["ok"] = False
            rt.SEARCH_HEALTH["ts"] = time.time()
            return None, None, {"error": "сервис поиска недоступен: %s" % type(e).__name__}
        hits = payload.get("results") or []
        scores = {int(h["photo_id"]): h.get("score", 0.0) for h in hits}
        # Сырая близость нужна клиенту, чтобы отсечь «нет похожего»:
        # нормализованный score всегда даёт кому-то 100 %.
        cos = {int(h["photo_id"]): h.get("cos") for h in hits}
        meta = {"top1": payload.get("top1"), "ms": payload.get("ms"),
                "cos": cos}
        return [int(h["photo_id"]) for h in hits], scores, meta

    def _similar_hits(self, photo_id, k):
        """Похожие на фото: запрос к сервису с вектором этого кадра."""
        body = {"id": int(photo_id), "k": k, "offset": 0}
        try:
            req = urllib.request.Request(
                rt.SEARCH_URL + "/similar",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=rt.SEARCH_TIMEOUT) as r:
                payload = json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            return None, None, {"error": "сервис поиска недоступен: %s" % type(e).__name__}
        hits = payload.get("results") or []
        scores = {int(h["photo_id"]): h.get("score", 0.0) for h in hits}
        cos = {int(h["photo_id"]): h.get("cos") for h in hits}
        meta = {"top1": payload.get("top1"), "ms": payload.get("ms"), "cos": cos}
        return [int(h["photo_id"]) for h in hits], scores, meta

    def _similar(self, query, user):
        """Похожие на это фото: близость к его собственному вектору.

        Права те же, что у ленты: соседи берутся только из видимого человеку.
        Скрытое исключаем — «похожие» не должны вытаскивать спрятанное.
        """
        try:
            pid = int(query.get("id", ["0"])[0] or 0)
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            pid, limit, offset = 0, 120, 0
        out = {"total": 0, "limit": limit, "offset": offset,
               "items": [], "photos": [], "mode": "similar", "semantic": False}
        if pid <= 0:
            return out
        vis, vparams = access_sql(user)
        if vis is None:
            return out
        with db() as conn:
            src = conn.execute(
                "SELECT id, name FROM photos WHERE id = ? AND " + vis,
                [pid] + vparams).fetchone()
        if src is None:
            return out
        out["source"] = {"id": src["id"], "name": src["name"]}
        if not rt.SEARCH_URL or not self._search_alive():
            return out
        order, scores, meta = self._similar_hits(pid, rt.SEARCH_MAX_K)
        if order is None:
            out["error"] = (meta or {}).get("error") or "сервис поиска недоступен"
            return out
        out["semantic"] = True
        if not order:
            return out
        marks = ",".join("?" * len(order))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE hidden = 0 AND " + vis +
                " AND id IN (" + marks + ")", vparams + order).fetchall()
        by_id = {r["id"]: r for r in rows}
        ranked = [by_id[i] for i in order if i in by_id]
        total = len(ranked)
        page = ranked[offset:offset + limit]
        # лица одним запросом на страницу, как в ленте
        fc = self._face_counts([r["id"] for r in page])
        ns = self._note_snippets([r["id"] for r in page])
        items = []
        for r in page:
            it = self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
            # похожесть и сырая близость: по cos клиент понимает, есть ли вообще соседи
            it["score"] = scores.get(r["id"], 0.0)
            it["cos"] = (meta.get("cos") or {}).get(r["id"])
            items.append(it)
        out["total"] = total
        out["items"] = items
        out["photos"] = items
        out["truncated"] = len(order) >= rt.SEARCH_MAX_K
        return out

    def _note_hit_rows(self, query, user, text, skip, limit=200):
        """Снимки, в заметке которых есть слова запроса.

        Заметка — это то, что человек написал сам. Имя в запросе не значит,
        что человек отмечен на самих снимках: «Юра + Ира» может жить только
        в заметке, а лица на фото так и остались неназванными. Поэтому поиск
        по человеку не должен терять совпадения по заметкам.
        """
        nsql, nparams = notes_match_sql(text)
        if not nsql:
            return []
        q = {k: list(v) for k, v in query.items()}
        q["q"] = [""]
        # фильтр по человеку снимаем: заметка принадлежит снимку, а не лицу
        q.pop("cluster", None)
        where, params = self._filters(q, user)
        if where is None:
            return []
        where, params = self._year_month_filters(where, params, query)
        sql = ("SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
               " place, COALESCE(taken, mtime) AS ts FROM photos WHERE "
               + " AND ".join(where) + " AND " + nsql +
               " ORDER BY COALESCE(taken, mtime) DESC LIMIT ?")
        with db() as conn:
            rows = conn.execute(sql, params + nparams + [limit]).fetchall()
        return [r for r in rows if r["id"] not in skip]

    def _with_note_hits(self, query, user, out, text):
        """Дописать к выдаче по человеку фото, чьи заметки содержат слова."""
        if out.get("mode") not in ("person", "person_semantic", "birthday_person"):
            return out
        items = out.get("items") or []
        have = {d.get("id") for d in items}
        rows = self._note_hit_rows(query, user, text, have)
        if not rows:
            return out
        # заметки идут после фото человека: он всё-таки главное в запросе
        fc = self._face_counts([r["id"] for r in rows])
        ns = self._note_snippets([r["id"] for r in rows], text)
        added = [self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
                 for r in rows]
        out["items"] = items + added
        out["photos"] = out["items"]
        out["total"] = (out.get("total") or 0) + len(added)
        out["notes_added"] = len(added)
        out["truncated"] = True
        return out

    def _adaptive_search(self, query, user):
        """«Спроси у архива»: разбираем фразу на фильтры и ищем.

        Год и город из текста подставляем в обычные параметры (year, mmonly,
        place), остаток фразы отдаём тому же адаптивному поиску, что и раньше.
        Ответ получает поле ask — по нему клиент рисует «Понял так: …».
        """
        ask = None
        q = {k: list(v) for k, v in query.items()}
        text = (query.get("q", [""])[0] or "").strip()
        if fold(text):
            with db() as conn:
                ask = self._ask_extract(conn, text)
            if ask["years"]:
                q["year"] = [str(ask["years"][0])]
            if ask["months"]:
                q["mmonly"] = [",".join("%d" % m for m in ask["months"])]
            if ask["place"]:
                q["place"] = [ask["place"]]
            if ask["rest"] != text:
                q["q"] = [ask["rest"]]
        out = self._adaptive_search_inner(q, user)
        if ask and isinstance(out, dict):
            rest = out.get("rest")
            if rest is None:
                rest = ask["rest"]
            out["ask"] = {
                "years": ask["years"], "months": ask["months"],
                "place": ask["place"], "rest": rest,
                "person": out.get("person") or "",
            }
        return out

    def _adaptive_search_inner(self, query, user):
        """Одно поле поиска: сам решает, человек это или описание кадра.

        Клиент не выбирает режим — только шлёт текст. Порядок такой:
          1. В строке есть имя (в любом падеже) или личный термин родни
             («мама») → берём фото этого человека.
          2. Если остались слова описания — сужаем по смыслу внутри его фото
             («день рождения Вовы»). Не нашлось ничего — показываем все
             фото человека и говорим, что описание не совпало.
          3. Иначе — обычный смысловой поиск плюс файловые совпадения.
        """
        text = (query.get("q", [""])[0] or "").strip()
        if not fold(text):
            return self._photos(query, user)
        with db() as conn:
            parsed = self._parse_query(conn, text, user)
        clusters = parsed.get("clusters") or []
        if not clusters and parsed.get("birthday") and parsed.get("rest") \
                and any(w[:1].isupper() for w in parsed["rest"].split()):
            # «день рождения Пети», а Пети в «Людях» нет: не выдаём чужие
            # праздники, а прямо говорим, что человека не нашлось (27.12).
            # Человеком считаем только слово с большой буквы: «день рождения
            # друзей» или «… на даче» — это описание, и оно идёт в смысл.
            return {
                "enabled": True, "semantic": self._search_alive(),
                "mode": "birthday_noface",
                "total": 0, "items": [], "photos": [],
                "not_found": parsed["rest"],
                "birthday": True, "person": "", "person_kind": "",
                "clusters": [], "rest": parsed["rest"],
                "limit": 120, "offset": 0,
            }
        if not clusters:
            if parsed.get("kin_unbound"):
                # Термин родни ни за кем не закреплён — говорим прямо, а не
                # показываем чужие праздники со всей базы.
                return {
                    "enabled": True, "semantic": self._search_alive(),
                    "mode": ("birthday_unbound" if parsed.get("birthday")
                             else "kin_unbound"),
                    "total": 0, "items": [], "photos": [],
                    "kin_term": parsed["kin_unbound"],
                    "birthday": bool(parsed.get("birthday")),
                    "person": "", "person_kind": "kin", "clusters": [],
                    "rest": text, "limit": 120, "offset": 0,
                }
            return self._merged_search(query, user, fold(text))
        q2 = {k: list(v) for k, v in query.items()}
        q2["q"] = [""]
        q2["cluster"] = [",".join(str(c) for c in clusters)]
        rest = (parsed.get("rest") or "").strip()
        # «День рождения мамы»: если у человека записана дата рождения,
        # ищем снимки этого календарного дня. Год не важен — 14 мая любого года.
        days = []
        if parsed.get("birthday"):
            with db() as conn:
                for cid in clusters:
                    r = conn.execute("SELECT birth FROM face_cluster WHERE id = ?",
                                     (cid,)).fetchone()
                    if r and r["birth"]:
                        days.append(r["birth"][-5:])
            days = sorted(set(days))
        # Смысл, которым ищем сами праздники: «день рождения» (или слова
        # описания, если человек их добавил). Нужен, когда точной даты нет
        # или в этот день человека не нашли.
        sem_birth = self._birth_sem(parsed)
        if parsed.get("birthday") and clusters:
            # «День рождения мамы» — сразу оба направления, не цепочка попыток.
            out = self._birthday_search(query, user, parsed, clusters, days,
                                        rest, sem_birth)
        elif not fold(rest):
            out = self._photos(q2, user)
            out["mode"] = "person"
        else:
            out = self._merged_search(q2, user, fold(rest), sem_text=rest)
            out["mode"] = "person_semantic"
            if not out.get("total"):
                # описание не нашлось — не оставляем человека с пустым экраном
                out = self._photos(q2, user)
                out["mode"] = "person"
                out["narrow_missed"] = rest
        out["birthday"] = bool(parsed.get("birthday"))
        out["person"] = parsed.get("person") or ""
        out["person_kind"] = parsed.get("kind") or ""
        out["clusters"] = clusters
        out["rest"] = rest
        # «Юра + Ира» может быть не только человеком, но и заметкой на снимке
        return self._with_note_hits(query, user, out, text)

    @staticmethod
    def _birth_window(days, span=7):
        """Дни рождения плюс неделя после: «23 января» → 23.01 … 30.01.

        Год не важен (ищем во всех годах), поэтому считаем от високосного
        2000-го: так 29 февраля не выпадает. Переход через конец месяца и
        через новый год получается сам собой.
        """
        out = set()
        for d in days:
            try:
                base = datetime(2000, int(d[:2]), int(d[3:5]))
            except ValueError:
                continue
            for i in range(span + 1):
                out.add((base + timedelta(days=i)).strftime("%m-%d"))
        return sorted(out)

    def _birthday_search(self, query, user, parsed, clusters, days, rest, sem_birth):
        """«День рождения мамы»: сначала рамка по дате, потом «похоже на праздник».

        Так попросил Вова 27.12: ограничить поиск окном «дата … +неделя» у
        человека, а уже среди найденного поднимать наверх то, что похоже на
        праздник. Смысл здесь НЕ расширяет выдачу — он только сортирует, что
        показать первым. Рамку задаёт дата.

        Ступени (берётся первая непустая):
          1) window — фото человека в окне «день рождения … +7 дней», все годы;
          2) day    — если его лица в окне нет: снимки окна вообще (лицо могло
                      не распознаться, а вечеринка на них есть);
          3) month  — если окно пустое: его фото за весь месяц рождения;
          4) нет ничего — все фото человека, mode=person, birth_missed.
        """
        base = {k: list(v) for k, v in query.items()}
        base["q"] = [""]
        base["cluster"] = [",".join(str(c) for c in clusters)]
        base["limit"] = [str(rt.SEARCH_MAX_K)]
        base["offset"] = ["0"]

        win = self._birth_window(days)
        months = sorted({d[:2] for d in win if len(d) == 5})

        def with_extra(extra, drop_cluster=False):
            q = {k: list(v) for k, v in base.items()}
            if drop_cluster:
                q.pop("cluster", None)
            for k, v in extra.items():
                q[k] = v
            return self._photos(q, user)

        # Смысловая близость к «дню рождения» нужна всем ступеням: где точная
        # дата — она только сортирует, где рамка широкая — ещё и фильтрует.
        sem_text = rest or sem_birth
        alive = self._search_alive()
        cos = {}
        if alive and fold(sem_text):
            _ids, _scores, meta = self._sem_hits(sem_text, rt.SEARCH_MAX_K)
            cos = (meta or {}).get("cos") or {}

        def ranked(part):
            """Список фото с cos; похожее на праздник идёт первым."""
            arr = []
            for it in part.get("items") or []:
                it["cos"] = cos.get(it.get("id"))
                arr.append(it)
            arr.sort(key=lambda d: (0, -(d.get("cos") or 0))
                     if d.get("cos") is not None else (1, 0))
            return arr

        # 1) человек в окне «дата … +неделя»: дата точная, ничего не режем
        exact_total = 0
        scope, filtered = "wide", False
        items = []
        if win:
            part = with_extra({"mmdd": [",".join(win)]})
            exact_total = part.get("total") or 0
            if exact_total:
                scope, items = "window", ranked(part)
        # 2) окно пустое — его фото за весь месяц рождения. Здесь смысл уже
        # фильтрует: если есть похожие на праздник, показываем только их.
        if not items and months:
            part = with_extra({"mmonly": [",".join(months)]})
            arr = ranked(part)
            likes = [d for d in arr if d.get("cos") is not None]
            if likes:
                scope, items, filtered = "month", likes, True
            elif arr:
                scope, items = "month", arr
        # 3) и в месяце пусто — снимки самих этих дней без лица: только те,
        # что похожи на праздник (иначе это чужие случайные кадры).
        if not items and win:
            part = with_extra({"mmdd": [",".join(win)]}, drop_cluster=True)
            likes = [d for d in ranked(part) if d.get("cos") is not None]
            if likes:
                scope, items, filtered = "day", likes, True
        # 4) даты в карточке нет — его фото, похожие на праздник
        if not items and not win:
            part = with_extra({})
            arr = ranked(part)
            likes = [d for d in arr if d.get("cos") is not None]
            if likes:
                scope, items, filtered = "wide", likes, True
            elif arr:
                scope, items = "wide", arr

        # Смысловая близость к «дню рождения» — для порядка, не для фильтра.
        similar = sum(1 for d in items if d.get("cos") is not None)

        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0

        page = items[offset:offset + limit]
        out = {
            "enabled": True, "semantic": alive, "truncated": False,
            "mode": "birthday_person",
            "total": len(items), "items": page, "photos": page,
            "limit": limit, "offset": offset,
            "birthdays": days,
            "birth_days": win,
            "birth_window": max(len(win) - len(days), 0),
            "birth_exact": exact_total,
            "birth_similar": similar,
            "birth_scope": scope,
            "birth_filtered": 1 if filtered else 0,
            "birth_sem": sem_text,
            "birth_months": months,
        }
        if not items:
            fb = {k: list(v) for k, v in query.items()}
            fb["q"] = [""]
            fb["cluster"] = base["cluster"]
            out = self._photos(fb, user)
            out["mode"] = "person"
            out["birth_missed"] = True
            out["birthdays"] = days
            out["birth_sem"] = sem_text
        return out

    def _merged_search(self, query, user, needle, sem_text=None):
        """Описание кадра: смысл + совпадения по названию файла в одном списке.

        Важно: фильтр по тексту сюда НЕ передаём. Иначе база оставит только
        файлы с этим словом в названии, а смысловые находки, у которых в имени
        ничего похожего нет, вылетят из выдачи. Поэтому берём только права,
        папку и дату, а текст обрабатываем отдельно.

        Порядок: сначала файлы, где слово в начале названия, потом прочие
        файловые совпадения, потом смысловые по убыванию близости.
        """
        try:
            limit = min(int(query.get("limit", ["120"])[0] or 120), 500)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
        except ValueError:
            limit, offset = 120, 0

        # копия без q — _filters не должен добавлять условие по названию
        base_q = dict(query)
        base_q["q"] = [""]
        where, params = self._filters(base_q, user)
        if where is None:
            return {"total": 0, "photos": [], "mode": "semantic"}
        where, params = self._year_month_filters(where, params, query)
        base_where = " AND ".join(where)

        # 1) совпадения по имени файла, сильные — вперёд
        pat = "%" + like_prefix(needle) + "%"
        head = like_prefix(needle) + "%"
        # Место съёмки ищем наравне с именем файла: «Адлер» — это и папка
        # «Адлер 2017», и город в EXIF. Порядок: имя файла с начала, имя файла,
        # место съёмки — так точное совпадение названия остаётся выше.
        sql = ("SELECT id FROM photos WHERE " + base_where +
               " AND (name_fold LIKE ? ESCAPE '\\' OR place_fold LIKE ? ESCAPE '\\')"
               " ORDER BY CASE WHEN name_fold LIKE ? ESCAPE '\\' THEN 0"
               " WHEN name_fold LIKE ? ESCAPE '\\' THEN 1 ELSE 2 END,"
               " COALESCE(taken, mtime) DESC LIMIT ?")
        with db() as conn:
            file_ids = [r[0] for r in conn.execute(
                sql, params + [pat, pat, head, pat, rt.SEARCH_MAX_K])]

        # 1б) заметки: свой текст, свои слова. Стоят после имён файлов (точное
        # совпадение названия всё-таки сильнее) и перед смысловыми: человек,
        # который сам написал «вкусняшки», ждёт эту фотографию выше соседей
        # по вектору.
        nsql, nparams = notes_match_sql(needle)
        note_ids = []
        if nsql:
            with db() as conn:
                note_ids = [r[0] for r in conn.execute(
                    "SELECT id FROM photos WHERE " + base_where + " AND " + nsql +
                    " ORDER BY COALESCE(taken, mtime) DESC LIMIT ?",
                    params + nparams + [rt.SEARCH_MAX_K])]

        # 2) смысловые
        # 2) смысловые. В составном запросе текст описания приходит отдельно:
        # в query["q"] лежит пустая строка, а в name_fold ищется по rest.
        if sem_text is None:
            sem_text = (query.get("q", [""])[0] or "").strip()
        alive = self._search_alive()
        sem_ids, scores, meta = [], {}, {}
        if alive and fold(sem_text):
            sem_ids, scores, meta = self._sem_hits(sem_text, rt.SEARCH_MAX_K)

        seen, pool = set(), []
        for pid in file_ids + note_ids + (sem_ids or []):
            if pid not in seen:
                seen.add(pid)
                pool.append(pid)

        if not pool:
            meta.pop("cos", None)
            return {"enabled": True, "semantic": alive, "mode": "semantic",
                    "total": 0, "items": [], "photos": [], **meta}

        # 3) одним запросом достаём только видимые фото из пула
        marks = ",".join("?" * len(pool))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, path, name, size, w, h, kind, dur, hidden, lat, lon,"
                " place, COALESCE(taken, mtime) AS ts"
                " FROM photos WHERE " + base_where +
                " AND id IN (" + marks + ")", params + pool).fetchall()
        by_id = {r["id"]: r for r in rows}
        ranked = [by_id[i] for i in pool if i in by_id]

        # Порядок. По умолчанию в поиске главное — релевантность (порядок
        # пула выше). Но если человек явно выбрал сортировку, уважаем её:
        # иначе иконка порядка в поиске меняет настройку и ничего не делает.
        # taken_desc не сортируем — это и есть «по релевантности» по умолчанию.
        sort = (query.get("sort", [""])[0] or "").strip()
        if sort == "taken_asc":
            ranked.sort(key=lambda r: r["ts"] or 0)
        elif sort == "name_asc":
            ranked.sort(key=lambda r: (r["name"] or "").lower())
        elif sort == "size_desc":
            ranked.sort(key=lambda r: r["size"] or 0, reverse=True)
        total = len(ranked)

        # у смысловой части нет честного «всего» — отдаём флаг усечения
        truncated = (len(file_ids) >= rt.SEARCH_MAX_K or
                     (alive and len(sem_ids) >= rt.SEARCH_MAX_K))
        page = ranked[offset:offset + limit]
        fc = self._face_counts([r["id"] for r in page])
        cos = meta.pop("cos", {}) or {}
        ns = self._note_snippets([r["id"] for r in page], needle)
        items = []
        for r in page:
            d = self._photo_out(r, fc.get(r["id"], 0), user, ns.get(r["id"]))
            d["score"] = scores.get(r["id"], 0.0)
            d["cos"] = cos.get(r["id"])
            items.append(d)
        return {
            "enabled": True, "semantic": alive, "mode": "semantic",
            "truncated": truncated, "ranked": total, "total": total,
            "files": len(file_ids), "notes": len(note_ids),
            "limit": limit, "offset": offset,
            "items": items, "photos": items, **meta,
        }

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
