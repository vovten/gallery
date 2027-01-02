"""Обычные альбомы."""

from .. import runtime as rt











from ..rights import access_sql
from ..db import db
from ..settings_store import doc_sql
from ..textutil import like_prefix
import os
import time
from ..rights import user_deny


class AlbumsMixin:
    def _albums(self, user):
        """Альбомы = верхние папки (у нас их нет как отдельной сущности).

        Клиенту нужен плоский список с обложкой. Обложка — первое фото
        из папки по дате съёмки.
        """
        # Список альбомов — та же верхняя папка и та же обложка. Считаем его
        # раз в минуту на человека: раньше каждый заход «домой» заново
        # перебирал 30 папок с сортировкой по всем 29 тысячам строк, и кнопка
        # «домик» думала по две секунды, а под нагрузкой — по двадцать.
        now = time.time()
        cached = rt.ALBUMS_CACHE["data"].get(user["id"])
        if cached is not None and now - rt.ALBUMS_CACHE["ts"] < 60:
            return cached
        top = self._folders("", user)
        out = []
        vis, vparams = access_sql(user)
        if vis is None:
            return {"albums": []}
        doc, docparams = doc_sql()
        # Папки из _folders уже прошли права и корни, поэтому в запросе обложки
        # хватает самого пути и вычеркнутых подпапок: длинная цепочка OR по
        # корням не давала индексу шанса и превращала поиск обложки в скан.
        deny_parts, deny_params = [], []
        for d in user_deny(user):
            dr = os.path.realpath(d)
            deny_parts.append("path LIKE ? ESCAPE '\\'")
            deny_params.append(like_prefix(dr) + "/%")
        with db() as conn:
            for f in top.get("folders", []):
                # Пустая папка — сразу мимо: сортировка по индексу дат идёт от
                # самых новых снимков и, не найдя ни одного, проходит все 29 тысяч
                # строк. Именно на пустых папках список альбомов и висел.
                if not f.get("count"):
                    continue
                real = f["path"]
                sql = ("SELECT id, path, name, size, w, h, COALESCE(taken, mtime) AS ts"
                       " FROM photos WHERE path LIKE ? ESCAPE '\\'")
                prm = [like_prefix(real) + "/%"]
                if deny_parts:
                    sql += " AND NOT (" + " OR ".join(deny_parts) + ")"
                    prm += deny_params
                if doc:
                    sql += " AND " + doc
                    prm += docparams
                sql += " ORDER BY COALESCE(taken, mtime) DESC LIMIT 1"
                row = conn.execute(sql, prm).fetchone()
                if not row:
                    continue
                out.append({
                    "id": real,
                    "title": f["name"],
                    "name": f["name"],
                    "count": f["count"],
                    "count_photos": f["count"],
                    "path": real,
                    "cover": self._thumb_url(row["path"]),
                    "cover_id": row["id"],
                })
        out.sort(key=lambda a: a["title"].lower())
        result = {"albums": out, "items": out}
        rt.ALBUMS_CACHE["data"][user["id"]] = result
        rt.ALBUMS_CACHE["ts"] = now
        return result
