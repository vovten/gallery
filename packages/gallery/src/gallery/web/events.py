"""События: праздники, поездки, дни рождения."""

from .. import runtime as rt
from ..rights import access_sql
from ..geo import city_population
import collections
from datetime import datetime
from ..db import db
from ..settings_store import docs_threshold
import json
import math
import random
import time
import urllib


class EventsMixin:
    def _ev_day(self, ts, off):
        """Дата съёмки в поясе смотрящего: контейнер живёт в UTC."""
        return datetime.utcfromtimestamp(ts + off * 60)

    def _ev_place_title(self, start, end, city, off):
        """«Санкт-Петербург, 10–14 августа 2022» — поездка, а не один день."""
        a, b = self._ev_day(start, off), self._ev_day(end, off)
        if (a.year, a.month, a.day) == (b.year, b.month, b.day):
            day = "%d %s %d" % (a.day, rt.EV_MONTHS[a.month - 1], a.year)
        elif a.year == b.year and a.month == b.month:
            day = "%d–%d %s %d" % (a.day, b.day, rt.EV_MONTHS[a.month - 1], a.year)
        elif a.year == b.year:
            day = "%d %s — %d %s %d" % (
                a.day, rt.EV_MONTHS[a.month - 1],
                b.day, rt.EV_MONTHS[b.month - 1], a.year)
        else:
            day = "%d %s %d — %d %s %d" % (
                a.day, rt.EV_MONTHS[a.month - 1], a.year,
                b.day, rt.EV_MONTHS[b.month - 1], b.year)
        return ("%s, %s" % (city, day)) if city else day

    @staticmethod
    def _ev_holiday(md):
        """Праздник по «ММ-ДД»; None, если день обычный."""
        for code, label, days in rt.EV_HOLIDAYS:
            if md in days:
                return code, label
        return None

    def _ev_date_trusted(self, group, year):
        """Можно ли верить дате этой праздничной пачки.

        Камера без часов ставит всем снимкам одну и ту же дату — по ней
        «Новый год · 2005» набивался летними кадрами. Надёжных признаков
        два: год не доисторический (цифровых камер тогда не было) и папки
        не противоречат дате. Один-два кадра «не туда» — нормально (перенос
        файлов, чужие руки), а когда врёт каждый пятый из трёх разных папок,
        это дефолт камеры, и праздник из такого дня — выдумка.
        """
        if year < rt.EV_HOL_YEAR_MIN:
            return False
        folders = set()
        wrong = 0
        for i in group:
            path = i["path"] or ""
            folders.add(path.rsplit("/", 1)[0])
            years = {int(m) for m in self._EV_PATH_YEAR.findall(path)}
            # Папку «Новый год 2009» заполняют и 31 декабря 2008, и 1 января
            # 2009 — соседний год прощаем только там, где он и правда
            # соседний по празднику. «Баня 2006» с датой 2005-01-01 — уже нет.
            ok = {year}
            if i["md"] == "12-31":
                ok.add(year + 1)
            if i["md"] in ("01-01", "01-02"):
                ok.add(year - 1)
            if years and not (years & ok):
                wrong += 1
        if len(folders) >= 3 and wrong * 5 >= len(group):
            return False
        return True

    def _events_compute(self, user, tz=None):
        """Разложить библиотеку на события. Возвращает список словарей.

        Предлагаем только то, что человек узнаёт по названию:
          • праздники — Новый год, Рождество, 23 февраля, 8 марта, 1 и 9 мая,
            День России, 4 ноября;
          • дни рождения людей, у которых в «Людях» записана дата;
          • поездки — место, где накопилось много снимков (≥ EV_PLACE_MIN).
        Обычный съёмочный день больше не предлагается: «2 сентября 2014»
        ни о чём не говорит, а альбом из случайного вторника — мусор.

        Считается в памяти: 28 тысяч строк, один проход по датам. Кэш на
        EV_TTL секунд на человека и пояс — иначе каждый заход «домой» заново
        перебирал бы весь архив.
        """
        now = time.time()
        cached = rt.EV_CACHE["data"]
        if (cached is not None and not rt.EV_CACHE["stale"]
                and rt.EV_CACHE["user"] == user["id"]
                and rt.EV_CACHE.get("tz") == tz
                and now - rt.EV_CACHE["ts"] < rt.EV_TTL):
            return cached
        vis, vparams = access_sql(user)
        if vis is None:
            return []
        with db() as conn:
            # пояс смотрящего в минутах: праздник и день рождения — это дата
            # на стене, а не UTC
            off = 0
            if tz:
                row = conn.execute(
                    "SELECT CAST((julianday('now', " + tz + ")"
                    " - julianday('now')) * 1440 AS INTEGER)").fetchone()
                off = int(row[0] or 0)
            # Только точная дата: из EXIF или поставленная человеком руками.
            # COALESCE(taken, mtime) тащил в события дату файла, а у сканов и
            # «восстановленных» папок это дата копирования (2005-01-01, день
            # переноса на диск) — праздник получался из ничего. Признак «EXIF
            # есть» — расхождение taken и mtime: скан пишет обоих из файла,
            # и они совпадают с точностью до секунды.
            rows = conn.execute(
                "SELECT id, path, name, kind, w, h, lat, lon, place, taken AS ts"
                " FROM photos WHERE " + vis +
                " AND taken IS NOT NULL AND taken >= 631152000"
                " AND (taken_fixed = 1 OR ABS(taken - mtime) > 1)"
                " ORDER BY ts", vparams).fetchall()
            # «Документы» исключаем тем же порогом, что и лента: иначе событие
            # из бумаг пролезет в чипсы.
            docs = {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_label WHERE label = 1")}
            docs |= {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_flags WHERE score >= ?",
                (docs_threshold(),))}
            in_album = {r[0] for r in conn.execute(
                "SELECT photo_id FROM album_photos")}
            skipped = {r[0] for r in conn.execute("SELECT key FROM event_skip")}
            # дни рождения: только люди с именем и датой — иначе подсказка
            # «день рождения безымянного кластера» бессмысленна
            birthdays = conn.execute(
                "SELECT id, name, birth FROM face_cluster"
                " WHERE birth IS NOT NULL AND birth != ''"
                " AND name IS NOT NULL AND name != ''").fetchall()
            members = {}
            if birthdays:
                marks = ",".join("?" * len(birthdays))
                for cid, pid in conn.execute(
                        "SELECT cluster_id, photo_id FROM face_member"
                        " WHERE cluster_id IN (" + marks + ")",
                        [b["id"] for b in birthdays]):
                    members.setdefault(cid, set()).add(pid)
            # Кадры с лицом самого человека: по ним решаем, какие события ему
            # вообще показывать. Нет размеченного лица (новый человек, детектор
            # ещё не прошёл) — фильтр не применяем, иначе полка опустеет.
            my_photos = set()
            my_cid = self._person_cluster_id(conn, user)
            if my_cid is not None:
                for (pid,) in conn.execute(
                        "SELECT photo_id FROM face_member WHERE cluster_id = ?",
                        (my_cid,)):
                    my_photos.add(pid)

        items = []
        for r in rows:
            pid = r["id"]
            if pid in docs:
                continue
            w, h = r["w"] or 0, r["h"] or 0
            # иконки интерфейса, превью кнопок, «сохранённые картинки» 30x20 px
            if w and h and min(w, h) < rt.EV_TINY_PX:
                continue
            name = r["name"] or ""
            stem = name.rsplit(".", 1)[0] if "." in name else name
            # «1 (2).jpg» — так выглядит повторная закачка из браузера
            if stem.endswith(")") and " (" in stem:
                tail = stem.rsplit(" (", 1)[1].rstrip(")")
                if tail.isdigit():
                    continue
            t = time.gmtime(float(r["ts"]) + off * 60)
            items.append({
                "id": pid, "path": r["path"], "kind": r["kind"],
                "w": w, "h": h,
                "lat": r["lat"], "lon": r["lon"],
                "place": (r["place"] or "").split(",")[0].strip(),
                "ts": float(r["ts"]),
                "y": t.tm_year,
                "md": "%02d-%02d" % (t.tm_mon, t.tm_mday),
            })
        # пачки закачек: серия с шагом меньше секунды такой длины — это не
        # съёмка (камера физически не снимает по 20 кадров в секунду минутами)
        if items:
            keep, run = [], [items[0]]
            for prev, cur in zip(items, items[1:], strict=False):
                if cur["ts"] - prev["ts"] < rt.EV_BATCH_GAP:
                    run.append(cur)
                else:
                    if len(run) < rt.EV_BATCH_RUN:
                        keep.extend(run)
                    run = [cur]
            if len(run) < rt.EV_BATCH_RUN:
                keep.extend(run)
            items = keep
        if not items:
            return []

        def cand_of(group):
            """Что осталось после «уже в альбоме» и «не надо»."""
            return [i for i in group if i["id"] not in in_album]

        def pack(kind, key, title, group, city=""):
            photos = [i for i in group if i["kind"] == "photo"]
            if not photos:
                return None
            cover = max(photos, key=lambda i: (i["w"] or 0) * (i["h"] or 0))
            return {
                "kind": kind, "key": key, "title": title,
                "start": min(i["ts"] for i in group),
                "end": max(i["ts"] for i in group),
                "place": city,
                "photos": len(photos),
                "videos": len(group) - len(photos),
                "count": len(group),
                "cover_id": cover["id"],
                "cover_path": cover["path"],
                "ids": [i["id"] for i in group],
            }

        events = []

        # --- праздники: один альбом на праздник в году ----------------------
        hol = {}
        for i in items:
            h = self._ev_holiday(i["md"])
            if h is None:
                continue
            code, label = h
            # Новогодье переходит через год: 31 декабря + 1–2 января — один
            # праздник, и год в названии — тот, в который он встречали
            if code == "ny":
                y = i["y"] + 1 if i["md"] == "12-31" else i["y"]
            else:
                y = i["y"]
            hol.setdefault((code, label, y), []).append(i)
        for (code, label, y), group in hol.items():
            group = cand_of(group)
            photos = [i for i in group if i["kind"] == "photo"]
            if len(photos) < rt.EV_HOL_MIN:
                continue
            # Дата должна быть однозначной. Камера без часов пишет всем
            # снимкам один и тот же день (1980-01-01, 2005-01-01 и т. п.),
            # и «Новый год · 2005» собирался из летних кадров трёх разных
            # папок. Признак подделки — сам день: он один, а папок много,
            # и год в пути с ним не согласен.
            if not self._ev_date_trusted(group, y):
                continue
            key = "ph:%s:%d" % (code, y)
            if key in skipped:
                continue
            if code == "ny":
                # 31 декабря 2026 — это уже Новый год 2027: человек ищет
                # подборку по году праздника, а не по двум годам сразу.
                # «Новый год · 2007»: Вова попросил вернуть прежнее название
                # с точкой посередине — «Новый 2007 год» читалось как опечатка.
                title = "Новый год · %d" % y
            else:
                # «9 мая 2017», а не «9 мая · 2017»: точка читается как
                # разделитель рубрики, а это название альбома
                title = "%s %d" % (label, y)
            e = pack("holiday", key, title, group)
            if e:
                events.append(e)

        # --- дни рождения ---------------------------------------------------
        for b in birthdays:
            md, bname = (b["birth"] or "")[-5:], b["name"]
            if len(md) != 5:
                continue
            try:
                bm, bd = int(md[:2]), int(md[3:])
            except ValueError:
                continue
            have = members.get(b["id"]) or set()
            per_year = {}
            for i in items:
                # сам день — все кадры: это и есть праздник, и человек на них
                # не обязан быть пойман детектором лиц
                if i["md"] == md:
                    per_year.setdefault(i["y"], []).append(i)
                    continue
                # за два дня до и после — только кадры с этим человеком:
                # гуляли в субботу, а дата выпала на понедельник
                if i["id"] not in have:
                    continue
                dt = self._ev_day(i["ts"], off).date()
                try:
                    bdate = datetime(dt.year, bm, bd).date()
                except ValueError:
                    continue
                if abs((dt - bdate).days) <= 2:
                    per_year.setdefault(dt.year, []).append(i)
            for y, group in per_year.items():
                group = cand_of(group)
                photos = [i for i in group if i["kind"] == "photo"]
                if len(photos) < rt.EV_BD_MIN:
                    continue
                key = "pb:%d:%d" % (b["id"], y)
                if key in skipped:
                    continue
                day = "%d %s" % (int(md[3:]), rt.EV_MONTHS[int(md[:2]) - 1])
                e = pack("birthday", key,
                         "ДР: %s · %s %d" % (bname, day, y), group)
                if e:
                    # Свой день рождения виден всегда: детектор мог не поймать
                    # именинника, а «ДР Владимира» — это подсказка ему самому.
                    e["_own"] = my_cid is not None and b["id"] == my_cid
                    events.append(e)

        # --- поездки: место, где накопилось много снимков --------------------
        slices = []
        cur = [items[0]]
        for prev, i in zip(items, items[1:], strict=False):
            if i["ts"] - prev["ts"] <= rt.EV_STEP_S:
                cur.append(i)
            else:
                slices.append(cur)
                cur = [i]
        slices.append(cur)

        def city_of(ev):
            cc = collections.Counter(i["place"] for i in ev if i["place"])
            return cc.most_common(1)[0][0] if cc else ""

        def centroid(ev):
            """Медиана координат: один кадр с битым GPS не должен утащить
            событие на 500 км и разорвать поездку."""
            pts = [(i["lat"], i["lon"]) for i in ev if i["lat"] is not None]
            if not pts:
                return None
            la = sorted(p[0] for p in pts)
            lo = sorted(p[1] for p in pts)
            return (la[len(la) // 2], lo[len(lo) // 2])

        def km(a, b, c, e):
            p1, p2 = math.radians(a), math.radians(c)
            dp, dl = p2 - p1, math.radians(e - b)
            x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
            return 2 * 6371.0 * math.asin(math.sqrt(x))

        merged = [slices[0]]
        for sl in slices[1:]:
            prev = merged[-1]
            gap = sl[0]["ts"] - prev[-1]["ts"]
            same = False
            a_city, b_city = city_of(prev), city_of(sl)
            if a_city and b_city and a_city == b_city:
                same = True
            else:
                a_c, b_c = centroid(prev), centroid(sl)
                if a_c and b_c:
                    same = km(a_c[0], a_c[1], b_c[0], b_c[1]) <= rt.EV_MERGE_KM
            # Заодно не даём событию разрастись в многодневку: если после
            # склейки выходит больше 18 часов, это уже не «этот день».
            if same and gap <= rt.EV_PAUSE_S and (sl[-1]["ts"] - prev[0]["ts"]) <= 18 * 3600:
                prev.extend(sl)
            else:
                merged.append(sl)

        # Домашний город: больше всего снимков. Там «скопление» бывает и в
        # обычный вторник, поэтому порог втрое выше — событием считаем только
        # большой праздник, а не прогулку по своему району.
        home = ""
        if items:
            pc = collections.Counter(i["place"] for i in items if i["place"])
            if pc:
                home = pc.most_common(1)[0][0]

        # Поездка: дни подряд в соседних городах — один альбом
        # «Санкт-Петербург, 5–9 августа 2022», а не пять кусков про Петергоф
        # и Кронштадт. Домашние дни не склеиваем: иначе весь отпуск у подъезда
        # превратится в один альбом на тысячу кадров.
        trips = []
        for day in merged:
            day_city = city_of(day)
            if not day_city or (home and day_city == home):
                # Снимок, залитый из дома посреди отпуска, — не повод резать
                # поездку на куски; домашние дни считаем отдельно.
                continue
            if not trips:
                trips.append([day])
                continue
            last = trips[-1]
            gap = day[0]["ts"] - last[-1][-1]["ts"]
            a_c, b_c = centroid(last[-1]), centroid(day)
            near = bool(a_c and b_c) and km(a_c[0], a_c[1], b_c[0], b_c[1]) <= rt.EV_TRIP_KM
            both_home = bool(home) and city_of(last[-1]) == home and city_of(day) == home
            if (near and not both_home and gap <= rt.EV_TRIP_GAP_S
                    and day[-1]["ts"] - last[0][0]["ts"] <= rt.EV_TRIP_SPAN_S):
                last.append(day)
            else:
                trips.append([day])

        def city_title(ev):
            """Город для подписи: из справочника, а район — только за неимением."""
            cc = collections.Counter(i["place"] for i in ev if i["place"])
            if not cc:
                return ""
            best, best_pop = "", 0
            for nm in cc:
                pop = city_population(nm)
                if pop > best_pop:
                    best, best_pop = nm, pop
            return best or cc.most_common(1)[0][0]

        for ev in trips:
            flat = [i for day in ev for i in day]
            city = city_title(flat)
            if not city:
                # без места это «какой-то день» — такое больше не предлагаем
                continue
            dur = flat[-1]["ts"] - flat[0]["ts"]
            if dur < rt.EV_MIN_DUR_S:
                continue
            group = cand_of(flat)
            photos = [i for i in group if i["kind"] == "photo"]
            need = rt.EV_HOME_MIN if city == home else rt.EV_PLACE_MIN
            if len(photos) < need:
                continue
            key = "pp:%s:%d" % (city, int(flat[0]["ts"]))
            if key in skipped:
                continue
            e = pack("place", key,
                     self._ev_place_title(flat[0]["ts"], flat[-1]["ts"], city, off),
                     group, city)
            if e:
                events.append(e)

        # Чужие события не предлагаем: в учётке сестры не должно быть подсказки
        # «собери альбом про поездку отца». Событие — это «где был я».
        if my_photos:
            keep = []
            for e in events:
                own = e.pop("_own", False)
                if own or sum(1 for i in e["ids"] if i in my_photos) >= rt.EV_PERSON_MIN:
                    keep.append(e)
            events = keep

        # --- тематические подборки ------------------------------------------
        # Считаются после личного фильтра: тема — это содержимое кадра, а не
        # «где был я», и лицо владельца в ней не обязательно.
        theme_packed = []
        for th in self._theme_events(user, skipped):
            e = pack("theme", th["key"], th["title"], th["group"])
            if e:
                theme_packed.append(e)
        theme_packed.sort(key=lambda e: -e["photos"])
        events.extend(theme_packed[:rt.TH_CHIPS])

        # Крупное вперёд, но по очереди: если сортировать только по размеру,
        # пять чипов забьют поездки, и праздники с днями рождения человек
        # вообще не увидит. Поэтому берём по одному из каждого вида.
        events.sort(key=lambda e: (-e["photos"], -e["start"]))
        buckets = {}
        for e in events:
            buckets.setdefault(e["kind"], []).append(e)
        order = sorted(buckets, key=lambda k: -max(
            [e["photos"] for e in buckets[k]] or [0]))
        mixed = []
        while any(buckets[k] for k in order):
            for k in order:
                if buckets[k]:
                    mixed.append(buckets[k].pop(0))
        events = mixed
        rt.EV_CACHE.update({"ts": now, "user": user["id"], "tz": tz,
                         "data": events, "stale": False})
        return events

    def _theme_events(self, user, skipped):
        """Тематические подборки: «осенняя прогулка», «рыбалка» и прочее.

        Темы ищутся смысловым поиском, а не разметкой. Тема считается
        «есть в архиве», если верх выдачи заметно выделяется на фоне всей
        библиотеки: сервис отдаёт p99 (косинус, выше которого лишь процент
        фото), и порог берём от него. Без этого «рыбалка» набиралась бы из
        любых кадров у воды, а «цветы» — из всего, где есть зелень.

        Кэш отдельный и долгий: темы не про свежесть, а каждый промах — это
        десяток запросов к сервису поиска по 0.2 с.
        """
        if not rt.SEARCH_URL:
            return []
        now = time.time()
        got = rt.TH_CACHE.get(user["id"])
        if got and now - got[0] < rt.TH_TTL:
            found = got[1]
        else:
            # Тем почти полсотни, а каждый запрос — обращение к сервису
            # поиска. За проход проверяем случайную горсть, найденное копим:
            # через несколько проходов в банке оказывается весь архив, а
            # человек каждый раз видит другие подборки.
            found = list(got[1]) if got else []
            have = {x[0] for x in found}
            pool = [x for x in rt.EV_THEMES if x[0] not in have]
            for slug, title, query in random.sample(
                    pool, min(rt.TH_SAMPLE, len(pool))):
                try:
                    body = json.dumps({"q": query, "k": rt.TH_K}).encode("utf-8")
                    req = urllib.request.Request(
                        rt.SEARCH_URL + "/search", body,
                        {"Content-Type": "application/json"})
                    with urllib.request.urlopen(req, timeout=rt.TH_TIMEOUT) as r:
                        data = json.load(r)
                except Exception:
                    # сервис поиска лежит — просто нет тематических подсказок,
                    # остальные события считаются как обычно
                    continue
                res = data.get("results") or []
                if not res:
                    continue
                try:
                    p99 = float(data.get("p99") or 0.0)
                    top1 = float(res[0].get("cos") or 0.0)
                except (TypeError, ValueError):
                    continue
                thr = max(p99 * 1.30, top1 * 0.70)
                ids = [int(x["photo_id"]) for x in res
                       if float(x.get("cos") or 0.0) >= thr]
                if len(ids) < rt.TH_MIN:
                    continue
                found.append((slug, title, ids[:rt.TH_MAX]))
            # старые темы не выбрасываем — они и есть банк; режем только
            # хвост, чтобы память не росла бесконечно
            found = found[-rt.TH_BANK_MAX:]
            rt.TH_CACHE[user["id"]] = (now, found)
        if not found:
            return []
        vis, vparams = access_sql(user)
        if vis is None:
            return []
        # «Документы» и мелочь отсекаем как в ленте: скан бумаги не «пикник»
        with db() as conn:
            docs = {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_label WHERE label = 1")}
            docs |= {r[0] for r in conn.execute(
                "SELECT photo_id FROM doc_flags WHERE score >= ?",
                (docs_threshold(),))}
            out = []
            # порядок в банке — порядок находок, а человеку нужны разные
            # подборки от захода к заходу: перемешиваем при каждом показе
            for slug, title, ids in random.sample(found, len(found)):
                key = "th:" + slug
                if key in skipped:
                    continue
                marks = ",".join("?" * len(ids))
                rows = conn.execute(
                    "SELECT id, path, kind, w, h, taken AS ts FROM photos"
                    " WHERE id IN (" + marks + ") AND " + vis,
                    list(ids) + vparams).fetchall()
                group = []
                for r in rows:
                    if r["id"] in docs or r["ts"] is None:
                        continue
                    w, h = r["w"] or 0, r["h"] or 0
                    if w and h and min(w, h) < rt.EV_TINY_PX:
                        continue
                    group.append({"id": r["id"], "path": r["path"],
                                  "kind": r["kind"], "w": w, "h": h,
                                  "ts": float(r["ts"]), "y": 0, "md": ""})
                if len(group) < rt.TH_MIN:
                    continue
                days = {time.strftime("%Y-%m-%d", time.gmtime(i["ts"]))
                        for i in group}
                if len(days) < rt.TH_DAYS:
                    continue
                out.append({"kind": "theme", "key": key, "title": title,
                            "group": group})
            return out

    def _events_suggest(self, query, user):
        """Чипсы «Собрать?»: несколько крупнейших событий без альбома."""
        try:
            limit = min(max(int(query.get("limit", ["5"])[0] or 5), 1), 20)
        except ValueError:
            limit = 5
        events = self._events_compute(user, self._tz_mod(query))
        # Тем в кэше шесть, а показываем три: каждый заход в приложение —
        # другой набор. Сами события при этом не трогаем.
        themes = [e for e in events if e.get("kind") == "theme"]
        if len(themes) > rt.TH_PICK:
            rest = [e for e in events if e.get("kind") != "theme"]
            events = rest + random.sample(themes, rt.TH_PICK)
        out = []
        for e in events[:limit]:
            out.append({
                "key": e["key"],
                "kind": e["kind"],
                "title": e["title"],
                "date": datetime.fromtimestamp(e["start"]).strftime("%Y-%m-%d"),
                "start": e["start"], "end": e["end"],
                "place": e["place"],
                "photos": e["photos"], "videos": e["videos"],
                "count": e["count"],
                "cover_id": e["cover_id"],
                "cover": self._thumb_url(e["cover_path"]),
            })
        return {"events": out, "total": len(events)}

    def _events_accept(self, user):
        """Собрать альбом из события. {'key': 'ev:...'}"""
        data = self._read_json() or {}
        key = (data.get("key") or "").strip()
        if not key:
            self._json(400, {"error": "нужен key события"})
            return
        # Пояс берём тот же, с каким только что считали полку: у кадров около
        # полуночи 31 декабря год события зависит от пояса, и с другим поясом
        # ключ не нашёлся бы — человек получил бы «обновите страницу» на ровном
        # месте.
        tz = rt.EV_CACHE.get("tz") if rt.EV_CACHE.get("user") == user["id"] else None
        events = self._events_compute(user, tz)
        ev = next((e for e in events if e["key"] == key), None)
        if ev is None:
            # событие могло измениться после скана — честно говорим об этом
            self._json(404, {"error": "событие не найдено — обновите страницу"})
            return
        base = ev["title"]
        title, n = base, 1
        while self._album_title_taken(user, title) is not None:
            n += 1
            if n > 30:
                self._json(400, {"error": "не удалось подобрать имя альбома"})
                return
            title = "%s · %d" % (base, n)
        ids = ev["ids"]
        now = time.time()
        with db() as conn:
            # Владелец — тот, кто собрал. Раньше у админа писался None, а None
            # значит «общий, виден всем»: как только в галерее появились другие
            # пользователи, они увидели всю полку админа без выдачи доступа.
            cur = conn.execute(
                "INSERT INTO albums (title, owner_id, created_ts) VALUES (?,?,?)",
                (title, user["id"], now))
            vid = cur.lastrowid
            vis, vparams = access_sql(user)
            allowed = set()
            if vis is not None:
                marks = ",".join("?" * len(ids))
                allowed = {r[0] for r in conn.execute(
                    "SELECT id FROM photos WHERE id IN (" + marks + ") AND " + vis,
                    list(ids) + list(vparams))}
            added = 0
            for pid in ids:
                if pid not in allowed:
                    continue
                cur2 = conn.execute(
                    "INSERT OR IGNORE INTO album_photos (album_id, photo_id, ts)"
                    " VALUES (?,?,?)", (vid, pid, now))
                added += cur2.rowcount
            conn.execute(
                "INSERT OR REPLACE INTO album_events"
                " (album_id, key, start_ts, end_ts, place, created)"
                " VALUES (?,?,?,?,?,?)",
                (vid, key, ev["start"], ev["end"], ev["place"], now))
            conn.commit()
        rt.EV_CACHE["stale"] = True
        rt.drop_caches()
        self._json(200, {"ok": True, "album_id": vid, "title": title,
                         "added": added})

    def _events_skip(self, user):
        """«Не надо»: запомнить отказ, чтобы событие не предлагалось снова."""
        data = self._read_json() or {}
        key = (data.get("key") or "").strip()
        if not key:
            self._json(400, {"error": "нужен key события"})
            return
        with db() as conn:
            conn.execute("INSERT OR IGNORE INTO event_skip (key, created)"
                         " VALUES (?,?)", (key, time.time()))
            conn.commit()
        rt.EV_CACHE["stale"] = True
        self._json(200, {"ok": True})
