"""Люди: лица, имена, родня и пользователи."""

from .. import runtime as rt
from .. import auth
from ..db import db
from ..textutil import fold
from ..textutil import fold2
import os
from ..textutil import parse_birth
import re
from ..names import rebuild_name_forms
import sqlite3
from .. import uploads
from ..rights import valid_root_path


class PeopleMixin:
    def _admin_faces(self, query, user):
        """Список кластеров лиц: обложка, размер, имя.

        Сортировка: именованные сверху (по размеру), потом безымянные по размеру.
        Админ видит все лица; обычный пользователь сюда не попадает.
        """
        try:
            limit = min(int(query.get("limit", ["300"])[0] or 300), 2000)
            offset = max(int(query.get("offset", ["0"])[0] or 0), 0)
            min_size = max(int(query.get("min_size", ["3"])[0] or 3), 1)
        except ValueError:
            limit, offset, min_size = 300, 0, 3
        named = (query.get("named", [""])[0] or "").strip()
        q = (query.get("q", [""])[0] or "").strip()
        with db() as conn:
            where = ["size >= ?"]
            params = [min_size]
            if named == "yes":
                where.append("name IS NOT NULL AND name <> ''")
            elif named == "no":
                where.append("(name IS NULL OR name = '')")
            # Поиск по имени и псевдонимам. SQLite LIKE не знает кириллицу,
            # а именованных кластеров сотни — фильтруем в Python и подставляем id.
            if q:
                ql = q.casefold()
                hit = set()
                for r in conn.execute("SELECT id, name FROM face_cluster"):
                    if ql in (r["name"] or "").casefold():
                        hit.add(r["id"])
                for a in conn.execute("SELECT cluster_id, alias FROM face_alias"):
                    if ql in (a["alias"] or "").casefold():
                        hit.add(a["cluster_id"])
                if not hit:
                    where.append("1 = 0")
                else:
                    where.append("id IN (" + ",".join("?" * len(hit)) + ")")
                    params.extend(sorted(hit))
            clause = " WHERE " + " AND ".join(where)
            total = conn.execute("SELECT COUNT(*) FROM face_cluster" + clause,
                                 params).fetchone()[0]
            unnamed = conn.execute(
                "SELECT COUNT(*) FROM face_cluster WHERE name IS NULL OR name = ''"
                ).fetchone()[0]
            rows = conn.execute(
                "SELECT id, size, photo_id, x1, y1, x2, y2, name, birth"
                " FROM face_cluster"
                + clause +
                " ORDER BY (name IS NULL OR name = '') ASC, size DESC"
                " LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
            ids = [r["id"] for r in rows]
            alias_map = {}
            if ids:
                marks = ",".join("?" * len(ids))
                for a in conn.execute(
                        "SELECT cluster_id, alias FROM face_alias WHERE cluster_id IN ("
                        + marks + ") ORDER BY cluster_id, rowid", ids):
                    alias_map.setdefault(a["cluster_id"], []).append(a["alias"])
        return {
            "total": total,
            "unnamed": unnamed,
            "limit": limit,
            "offset": offset,
            "clusters": [
                {"id": r["id"], "size": r["size"], "photo_id": r["photo_id"],
                 "box": [r["x1"], r["y1"], r["x2"], r["y2"]],
                 "name": r["name"] or "",
                 "birth": r["birth"] or "",
                 "aliases": alias_map.get(r["id"], [])}
                for r in rows
            ],
        }

    def _admin_face_birth(self, user):
        """Дата рождения человека: по ней работает запрос «день рождения мамы».

        Пустая строка стирает дату. Год необязателен — «14.05» тоже годится:
        для поиска фото нужен только день и месяц.
        """
        data = self._read_json() or {}
        try:
            cid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "id: нужно число"})
            return
        raw = (data.get("birth") or "").strip()
        iso = parse_birth(raw)
        if iso is None:
            self._json(400, {"error": "дата: дд.мм.гггг или дд.мм"})
            return
        iso = iso or None
        with db() as conn:
            row = conn.execute("SELECT 1 FROM face_cluster WHERE id = ?",
                               (cid,)).fetchone()
            if not row:
                self._json(404, {"error": "такого человека нет"})
                return
            conn.execute("UPDATE face_cluster SET birth = ? WHERE id = ?", (iso, cid))
        self._json(200, {"ok": True, "id": cid, "birth": iso or ""})

    def _admin_face_name(self, user):
        """Задать имя кластера и его псевдонимы через запятую.

        «Вова, Владимир, Вовка» — три отдельных псевдонима. Поиск по любому
        из них найдёт человека. Основное имя (первое) идёт в face_cluster.name,
        все варианты — в face_alias.
        Пустая строка снимает метку и все псевдонимы.
        """
        data = self._read_json() or {}
        try:
            cid = int(data.get("id"))
        except (TypeError, ValueError):
            self._json(400, {"error": "id: нужно число"})
            return
        raw = (data.get("name") or "").strip()
        # Разбираем «Вова, Владимир» и нормализуем пробелы внутри.
        parts = [" ".join(p.split()) for p in raw.split(",")]
        aliases = []
        seen = set()
        for p in parts:
            if not p:
                continue
            key = fold(p)
            if not key or key in seen:
                continue
            seen.add(key)
            aliases.append((p, key))
        if len(aliases) > 20:
            self._json(400, {"error": "не больше 20 имён"})
            return
        long_alias = [p for p, _ in aliases if len(p) > 60]
        if long_alias:
            self._json(400, {"error": "имя длиннее 60 символов"})
            return
        name = aliases[0][0] if aliases else ""
        with db() as conn:
            row = conn.execute("SELECT id FROM face_cluster WHERE id = ?",
                               (cid,)).fetchone()
            if row is None:
                self._json(404, {"error": "кластер не найден"})
                return
            conn.execute("UPDATE face_cluster SET name = ? WHERE id = ?",
                         (name or None, cid))
            conn.execute("DELETE FROM face_alias WHERE cluster_id = ?", (cid,))
            for alias, key in aliases:
                conn.execute("INSERT OR IGNORE INTO face_alias VALUES (?, ?, ?)",
                             (cid, alias, key))
            rebuild_name_forms(conn, cid)
            conn.commit()
        self._json(200, {"ok": True, "id": cid, "name": name,
                         "aliases": [a for a, _ in aliases]})

    def _admin_face_merge(self, user):
        """Слить несколько кластеров лиц в один.

        Принимает `ids: [1, 2, 3]` и необязательный `target` — кто останется.
        Без target главным становится именованный (самый крупный из именованных),
        иначе самый крупный вообще. Имена остальных переезжают псевдонимами,
        лица переносятся без дублей, лишние кластеры удаляются.
        Старый формат {from, into} тоже принимается.
        """
        data = self._read_json() or {}
        raw = data.get("ids")
        if raw is None and data.get("from") is not None and data.get("into") is not None:
            raw = [data.get("from"), data.get("into")]
        if not isinstance(raw, list):
            self._json(400, {"error": "ids: нужен список кластеров"})
            return
        try:
            ids = sorted({int(v) for v in raw})
        except (TypeError, ValueError):
            self._json(400, {"error": "ids: нужны числа"})
            return
        if len(ids) < 2:
            self._json(400, {"error": "нужно минимум два кластера"})
            return
        if len(ids) > 50:
            self._json(400, {"error": "не больше 50 кластеров за раз"})
            return
        try:
            target = data.get("target")
            target = int(target) if target is not None else None
        except (TypeError, ValueError):
            self._json(400, {"error": "target: нужно число"})
            return
        if target is not None and target not in ids:
            self._json(400, {"error": "target должен быть среди ids"})
            return

        marks = ",".join("?" * len(ids))
        with db() as conn:
            rows = conn.execute(
                "SELECT id, size, name FROM face_cluster WHERE id IN (" + marks + ")",
                ids).fetchall()
            if len(rows) != len(ids):
                self._json(404, {"error": "кластер не найден"})
                return
            by_id = {r["id"]: r for r in rows}
            if target is None:
                named = [r for r in rows if (r["name"] or "").strip()]
                pool = named or rows
                target = max(pool, key=lambda r: r["size"] or 0)["id"]

            # Целевой без имени, а у кого-то имя есть — берём имя, иначе
            # при слиянии «безымянный + Ксюша» человек потерял бы имя.
            t_name = (by_id[target]["name"] or "").strip()
            if not t_name:
                named = [r for r in rows if (r["name"] or "").strip()]
                if named:
                    best = max(named, key=lambda r: r["size"] or 0)
                    conn.execute("UPDATE face_cluster SET name = ? WHERE id = ?",
                                 (best["name"], target))

            # Birthdays travel the same way: the merged clusters are deleted,
            # so a date left on one of them would be lost forever.
            t_birth = conn.execute("SELECT birth FROM face_cluster WHERE id = ?",
                                   (target,)).fetchone()[0]
            if not (t_birth or "").strip():
                for r in rows:
                    if r["id"] == target:
                        continue
                    src_birth = conn.execute(
                        "SELECT birth FROM face_cluster WHERE id = ?",
                        (r["id"],)).fetchone()[0]
                    if (src_birth or "").strip():
                        conn.execute(
                            "UPDATE face_cluster SET birth = ? WHERE id = ?",
                            (src_birth, target))
                        break

            srcs = [i for i in ids if i != target]
            smarks = ",".join("?" * len(srcs))

            # Лица: фото, уже привязанные к целевому, не дублируем — иначе
            # счётчик размера и выдачи по имени начнут врать.
            have = {r[0] for r in conn.execute(
                "SELECT photo_id FROM face_member WHERE cluster_id = ?", (target,))}
            if have:
                conn.executemany(
                    "DELETE FROM face_member WHERE cluster_id IN (" + smarks +
                    ") AND photo_id = ?",
                    [tuple(srcs) + (pid,) for pid in have])
            conn.execute(
                "UPDATE face_member SET cluster_id = ? WHERE cluster_id IN (" + smarks + ")",
                [target] + srcs)

            # Псевдонимы переезжают вместе с лицами, иначе поиск по имени
            # молча перестанет их находить.
            for src in srcs:
                conn.execute("UPDATE OR IGNORE face_alias SET cluster_id = ?"
                             " WHERE cluster_id = ?", (target, src))
                conn.execute("DELETE FROM face_alias WHERE cluster_id = ?", (src,))

            size = conn.execute("SELECT COUNT(*) FROM face_member WHERE cluster_id = ?",
                                (target,)).fetchone()[0]
            conn.execute("UPDATE face_cluster SET size = ? WHERE id = ?", (size, target))
            conn.executemany("DELETE FROM face_cluster WHERE id = ?", [(i,) for i in srcs])
            rebuild_name_forms(conn, target)
            conn.commit()
            name = conn.execute("SELECT name FROM face_cluster WHERE id = ?",
                                (target,)).fetchone()[0]
        self._json(200, {"ok": True, "id": target, "size": size,
                         "name": name or "", "merged": len(srcs)})

    def _kin_for(self, conn, user_id):
        """Родня пользователя: термин → имя кластера."""
        out = []
        for r in conn.execute(
                "SELECT term, cluster_id FROM user_kin WHERE user_id = ?"
                " ORDER BY term", (user_id,)):
            row = conn.execute("SELECT name, birth FROM face_cluster WHERE id = ?",
                               (r["cluster_id"],)).fetchone()
            out.append({"term": r["term"], "cluster_id": r["cluster_id"],
                        "name": (row["name"] if row and row["name"] else ""),
                        "birth": (row["birth"] if row and row["birth"] else "")})
        return out

    def _set_kin(self, conn, user_id, items):
        """Заменить всю родню пользователя. Невалидные строки молча пропускаем.

        Один человек может приходиться сразу кем-то нескольким («брат, друг»,
        «тёща, тётя»), поэтому термин можно писать через запятую, точку с запятой
        или слэш — каждая часть станет отдельной строкой user_kin.
        """
        conn.execute("DELETE FROM user_kin WHERE user_id = ?", (user_id,))
        seen = set()
        # Что не приняли и почему — вернём в ответе, иначе в редакторе слово
        # просто исчезает и выглядит как «не сохранилось».
        dropped = []
        for it in items or []:
            if not isinstance(it, dict):
                continue
            try:
                cid = int(it.get("cluster_id"))
            except (TypeError, ValueError):
                continue
            if conn.execute("SELECT 1 FROM face_cluster WHERE id = ?",
                            (cid,)).fetchone() is None:
                dropped.append(str(it.get("term") or "") + " (человек не найден)")
                continue
            raw = str(it.get("term") or "")
            for piece in re.split(r"\s*[,;/]\s*", raw):
                term = " ".join(piece.split())
                key = fold(term)
                # Одно слово разным людям — законно: два брата, две бабушки.
                # Отбрасываем только точный повтор пары «слово + человек».
                if not key:
                    continue
                if len(key) > 30:
                    dropped.append(term + " (слишком длинно)")
                    continue
                if (key, cid) in seen:
                    continue
                seen.add((key, cid))
                conn.execute(
                    "INSERT OR REPLACE INTO user_kin(user_id, term, term_fold, cluster_id)"
                    " VALUES (?, ?, ?, ?)", (user_id, term, key, cid))
        return dropped

    def _users_out(self, conn):
        """Список учёток с тем, что нужно админке: роли родни, мини-фото и
        признак «на связи»."""
        users = auth.list_users(conn)
        online = auth.online_users(conn)
        avatars = self._user_avatars(conn, users)
        for u in users:
            u["kin"] = self._kin_for(conn, u["id"])
            # Аватар — обложка лица из «Людей» с тем же именем, что в учётке.
            # Не нашли человека — клиент нарисует кружок с инициалами.
            u["avatar"] = avatars.get(u["id"])
            u["online"] = u["id"] in online
        return users

    def _user_avatars(self, conn, users):
        """Учётка → мини-фото человека. Имя в учётке и имя в «Людях» — одно
        слово, поэтому связь не храним, а ищем по имени, фамилии и псевдонимам.

        Сначала пробуем полное совпадение («Владимир Алешков»), потом отдельные
        слова: «Галина» находит человека «Галина Николаевна», фамилия — того,
        у кого она записана в имени.
        """
        exact, words = self._cluster_maps(conn)
        out = {}
        for u in users:
            cid = self._match_cluster(exact, words, u)
            if cid:
                out[u["id"]] = "/api/face/cover/%d" % cid
        return out

    def _cluster_maps(self, conn):
        """Имена «Людей» → id кластера: точные строки и отдельные слова.

        Крупные кластеры первыми: при равном имени берём того, у кого больше фото.
        """
        exact, words = {}, {}

        def add_exact(text, cid):
            key = fold2(text)
            if key and key not in exact:
                exact[key] = cid

        def add_words(text, cid):
            for word in fold2(text).split():
                if len(word) >= 3 and word not in words:
                    words[word] = cid

        for r in conn.execute(
                "SELECT id, name FROM face_cluster"
                " WHERE name IS NOT NULL AND name != '' ORDER BY size DESC"):
            add_exact(r["name"], r["id"])
            add_words(r["name"], r["id"])
        for a in conn.execute("SELECT cluster_id, alias FROM face_alias"):
            add_exact(a["alias"], a["cluster_id"])
            add_words(a["alias"], a["cluster_id"])
        return exact, words

    def _match_cluster(self, exact, words, u):
        """Кластер лица для учётки: сначала полное имя, потом отдельные слова.

        Связи «учётка ↔ человек» в базе нет и не нужно: имя в учётке и имя
        человека — одно слово. Полные варианты точнее одного слова, поэтому
        сначала «Владимир Алешков», потом «Владимир».
        """
        full = (u.get("full_name") or "").strip()
        first = (u.get("first_name") or "").strip()
        last = (u.get("last_name") or "").strip()
        wholes = [x for x in (full,
                              (first + " " + last).strip(),
                              (last + " " + first).strip()) if x]
        for cand in wholes:
            cid = exact.get(fold2(cand))
            if cid:
                return cid
        for cand in (first, last):
            if not cand:
                continue
            key = fold2(cand)
            cid = exact.get(key) or words.get(key)
            if cid:
                return cid
        return None

    def _person_cluster_id(self, conn, user):
        """Человек из «Людей», который соответствует учётке. None — не нашли."""
        exact, words = self._cluster_maps(conn)
        return self._match_cluster(exact, words, user)

    def _admin_users(self, path, self_user):
        data = self._read_json() or {}
        action = data.get("action") or ""
        # Живут только в ветке create, но читаются после try — объявляем заранее,
        # иначе «delete» падал с NameError и рвал соединение.
        generated = ""
        created_username = ""
        dropped = []
        with db() as conn:
            try:
                if action == "create":
                    # Пароль на руки не выдаём: генерируем сами и показываем
                    # админу один раз. Типографский пароль — тоже временный.
                    pwd = (data.get("password") or "").strip()
                    if not pwd:
                        pwd = auth.gen_password()
                        generated = pwd
                    user = auth.create_user(conn, data.get("username"),
                                            pwd,
                                            bool(data.get("is_admin")),
                                            bool(data.get("albums_only")),
                                            data.get("full_name") or "",
                                            must_change=True,
                                            first_name=data.get("first_name") or "",
                                            last_name=data.get("last_name") or "",
                                            birth=data.get("birth") or "",
                                            can_hide=bool(data.get("can_hide")),
                                            can_delete=bool(data.get("can_delete")))
                    roots = [r for r in (data.get("roots") or [])
                             if valid_root_path(r)]
                    auth.set_roots(conn, user["id"], roots)
                    # Личный каталог создаётся вместе с учёткой: `<корень>/<логин>`
                    # (загрузчик кладёт файлы в его подпапку `phone`). В нём
                    # человек сам скрывает и удаляет свои файлы, а без корня он
                    # не увидел бы даже их.
                    try:
                        base = uploads._base_dir(user) or ""
                        if base:
                            personal = os.path.dirname(base.rstrip("/")) or base
                            os.makedirs(base, exist_ok=True)
                            if personal not in roots:
                                auth.add_root(conn, user["id"], personal)
                    except OSError:
                        pass
                    if data.get("phone_upload") is not None:
                        auth.update_user(conn, user["id"],
                                         phone_upload=bool(data.get("phone_upload")))
                    deny = [r for r in (data.get("deny") or [])
                            if valid_root_path(r)]
                    auth.set_deny(conn, user["id"], deny)
                    if data.get("search_mode"):
                        auth.update_user(conn, user["id"],
                                         search_mode=data.get("search_mode"))
                    if data.get("kin") is not None:
                        self._set_kin(conn, user["id"], data.get("kin"))
                    created_username = user["username"]
                elif action == "update":
                    uid = int(data.get("id") or 0)
                    target = auth.get_user(conn, uid)
                    if not target:
                        raise ValueError("Пользователь не найден")
                    if uid == self_user["id"] and data.get("is_admin") is False:
                        raise ValueError("Нельзя снять админа с самого себя")
                    pwd = data.get("password") or None
                    albums_only = data.get("albums_only")
                    if uid == self_user["id"] and albums_only:
                        raise ValueError("Себе «только альбомы» включить нельзя")
                    auth.update_user(conn, uid, password=pwd,
                                     username=data.get("username"),
                                     is_admin=data.get("is_admin"),
                                     disabled=data.get("disabled"),
                                     search_mode=data.get("search_mode"),
                                     albums_only=albums_only,
                                     full_name=data.get("full_name"),
                                     first_name=data.get("first_name"),
                                     last_name=data.get("last_name"),
                                     birth=data.get("birth"),
                                     phone_upload=data.get("phone_upload"),
                                     phone_quota=data.get("phone_quota"),
                                     can_hide=data.get("can_hide"),
                                     can_delete=data.get("can_delete"))
                    if data.get("roots") is not None:
                        roots = [r for r in (data.get("roots") or [])
                                 if valid_root_path(r)]
                        auth.set_roots(conn, uid, roots)
                    if data.get("deny") is not None:
                        deny = [r for r in (data.get("deny") or [])
                                if valid_root_path(r)]
                        auth.set_deny(conn, uid, deny)
                    if data.get("kin") is not None:
                        dropped = self._set_kin(conn, uid, data.get("kin"))
                elif action == "delete":
                    uid = int(data.get("id") or 0)
                    if uid == self_user["id"]:
                        raise ValueError("Нельзя удалить самого себя")
                    auth.delete_user(conn, uid)
                elif action == "logout_all":
                    uid = int(data.get("id") or 0)
                    conn.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
                    conn.commit()
                else:
                    raise ValueError("Неизвестное действие")
                users = self._users_out(conn)
            except (ValueError, sqlite3.Error) as exc:
                self._json(400, {"error": str(exc)})
                return
        out = {"users": users, "all_roots": rt.ROOTS}
        if dropped:
            # Роли, которые не легли: пусть админка скажет об этом прямо.
            out["kin_dropped"] = dropped
        if generated:
            # Один раз и только в ответе на создание: пароль нужен, чтобы
            # передать его человеку. В списке пользователей его нет.
            out["created_password"] = generated
            out["created_username"] = created_username
        self._json(200, out)
