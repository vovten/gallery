"""Экран настроек и служебные ручки админа."""

from .. import runtime as rt











from ..settings_store import DOCS_FLAG
from ..settings_store import DOCS_THR
from ..settings_store import DOC_THRESHOLD_MAX
from ..settings_store import DOC_THRESHOLD_MIN
from ..settings_store import FUNNEL_CODES
from ..settings_store import JUNK_FLAG
from ..settings_store import SEARCH_DELAY_MAX
from ..settings_store import SEARCH_DELAY_MIN
from ..maintenance import TRASH_DAYS_MAX
from ..maintenance import TRASH_EVERY_DEFAULT
from ..maintenance import TRASH_EVERY_MIN
from ..settings_store import TRASH_FLAG
from ..maintenance import TRASH_MODES
from ..db import db
from ..settings_store import doc_threshold
from ..settings_store import docs_hidden
from ..settings_store import docs_threshold
from ..settings_store import funnel_kinds
import json
from ..settings_store import junk_hidden
import os
import re
from ..scanner import scan_config
from ..maintenance import scan_config_public
from ..settings_store import search_delay_ms
from ..settings_store import set_setting
import time
from ..maintenance import trash_config


class SettingsMixin:
    def _admin_settings(self, user):
        """Глобальные настройки — правит только админ, действуют на всех."""
        if self.command == "GET":
            with db() as conn:
                self._json(200, {
                    "search_delay_ms": search_delay_ms(conn),
                    "min": SEARCH_DELAY_MIN,
                    "max": SEARCH_DELAY_MAX,
                    "hide_documents": docs_hidden(),
                    "hide_junk": junk_hidden(),
                    # Два разных порога: документы (своя настройка) и мусор
                    # (обученный фильтр). Клиенты раньше видели один.
                    "docs_threshold": docs_threshold(),
                    "trash_threshold": doc_threshold(),
                    "docs_flagged": self._docs_flagged(conn),
                    "funnel_kinds": funnel_kinds(conn),
                })
            return
        data = self._read_json() or {}

        # Какие пункты воронки видят обычные пользователи. Админ отмечает
        # галочками прямо в меню воронки, остальным список приходит в /api/me.
        raw_funnel = data.get("funnel_kinds")
        if raw_funnel is not None:
            if isinstance(raw_funnel, str):
                raw_funnel = raw_funnel.split(",")
            if not isinstance(raw_funnel, (list, tuple)):
                self._json(400, {"error": "funnel_kinds: нужен список"})
                return
            codes = []
            for part in raw_funnel:
                code = str(part).strip()
                if code not in FUNNEL_CODES:
                    self._json(400, {"error": "funnel_kinds: неизвестный пункт %r"
                                             % code})
                    return
                if code not in codes:
                    codes.append(code)
            if not codes:
                self._json(400, {"error": "funnel_kinds: нужен хотя бы один пункт"})
                return
            # "all" не съедает "hidden": скрытые — отдельная опт-ин галочка,
            # «всё» их не включает. Остальные поштучные коды при "all" всё равно
            # не имеют смысла — клиенты их не дают выставить.
            if "all" in codes:
                codes = ["all"] + [c for c in codes if c == "hidden"]
            with db() as conn:
                set_setting(conn, "funnel_kinds", ",".join(codes))
            self._json(200, {"ok": True, "funnel_kinds": codes})
            return

        # Порог документов — своя настройка (вкладка «Документы»).
        raw_docs_thr = data.get("docs_threshold")
        if raw_docs_thr is not None:
            try:
                dt = float(raw_docs_thr)
            except (TypeError, ValueError):
                self._json(400, {"error": "docs_threshold: нужно число"})
                return
            if not (DOC_THRESHOLD_MIN <= dt <= DOC_THRESHOLD_MAX):
                self._json(400, {"error": "docs_threshold: допустимо %.2f..%.2f"
                                         % (DOC_THRESHOLD_MIN, DOC_THRESHOLD_MAX)})
                return
            with db() as conn:
                set_setting(conn, "docs_threshold", "%.4f" % dt)
            DOCS_THR["val"] = None
            DOCS_THR["ts"] = 0.0
            rt.drop_caches()
            with db() as conn:
                flagged = self._docs_flagged(conn)
            self._json(200, {"ok": True, "docs_threshold": dt,
                             "docs_flagged": flagged})
            return

        # Порог скрытия мусора — отдельно от флагов и задержки.
        raw_thr = data.get("doc_threshold")
        if raw_thr is not None:
            try:
                thr = float(raw_thr)
            except (TypeError, ValueError):
                self._json(400, {"error": "doc_threshold: нужно число"})
                return
            if not (DOC_THRESHOLD_MIN <= thr <= DOC_THRESHOLD_MAX):
                self._json(400, {"error": "doc_threshold: допустимо %.2f..%.2f"
                                         % (DOC_THRESHOLD_MIN, DOC_THRESHOLD_MAX)})
                return
            with db() as conn:
                set_setting(conn, "doc_threshold", "%.4f" % thr)
            TRASH_FLAG["val"] = None
            TRASH_FLAG["ts"] = 0.0
            rt.drop_caches()
            with db() as conn:
                flagged = self._docs_flagged(conn)
            self._json(200, {"ok": True, "docs_threshold": thr,
                             "docs_flagged": flagged})
            return

        # Скрытие документов — булев флаг, можно менять отдельно от задержки.
        if "hide_documents" in data:
            raw = data.get("hide_documents")
            if isinstance(raw, str):
                on = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                on = bool(raw)
            with db() as conn:
                set_setting(conn, "hide_documents", "1" if on else "0")
            DOCS_FLAG["on"] = None
            DOCS_FLAG["ts"] = 0.0
            rt.drop_caches()

        # Мусор прячется отдельной галочкой: свой флаг, свой смысл.
        if "hide_junk" in data:
            raw = data.get("hide_junk")
            if isinstance(raw, str):
                jon = raw.strip().lower() in ("1", "true", "yes", "on")
            else:
                jon = bool(raw)
            with db() as conn:
                set_setting(conn, "hide_junk", "1" if jon else "0")
            JUNK_FLAG["on"] = None
            JUNK_FLAG["ts"] = 0.0
            rt.drop_caches()

        raw = data.get("search_delay_ms")
        if raw is None:
            if "hide_documents" in data or "hide_junk" in data:
                self._json(200, {"ok": True, "hide_documents": docs_hidden(),
                                 "hide_junk": junk_hidden()})
            else:
                self._json(400, {"error": "нечего сохранять"})
            return
        try:
            val = int(raw)
        except (TypeError, ValueError):
            self._json(400, {"error": "search_delay_ms: нужно число"})
            return
        if not (SEARCH_DELAY_MIN <= val <= SEARCH_DELAY_MAX):
            self._json(400, {"error": "search_delay_ms: допустимо %d..%d"
                                     % (SEARCH_DELAY_MIN, SEARCH_DELAY_MAX)})
            return
        with db() as conn:
            set_setting(conn, "search_delay_ms", val)
        self._json(200, {"ok": True, "search_delay_ms": val,
                         "hide_documents": docs_hidden()})

    def _admin_scan_config(self, user):
        """Расписание полного скана: mode/every/at/tz.

        Время приходит от браузера вместе со смещением пояса (JavaScript знает
        его точно), поэтому в базе лежит и то и другое: контейнер в UTC и «04:00»
        без пояса означало бы другое время.
        """
        data = self._read_json() or {}
        if not isinstance(data, dict):
            self._json(400, {"error": "нужен JSON"})
            return
        with db() as conn:
            cfg = scan_config(conn)
            mode = data.get("mode", cfg["mode"])
            if mode not in rt.SCAN_MODES:
                self._json(400, {"error": "mode: off, interval или daily"})
                return
            every = cfg["every"] or rt.SCAN_EVERY_DEFAULT
            if "every" in data:
                try:
                    every = int(data["every"])
                except (TypeError, ValueError):
                    self._json(400, {"error": "every: нужно число секунд"})
                    return
            if every and every < rt.SCAN_EVERY_MIN:
                self._json(400, {"error": "every: не чаще раза в %d минут"
                                          % (rt.SCAN_EVERY_MIN // 60)})
                return
            at = str(data.get("at") or cfg["at"]).strip()
            if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
                self._json(400, {"error": "at: нужно время ЧЧ:ММ"})
                return
            try:
                tz = int(data.get("tz", cfg["tz"]))
            except (TypeError, ValueError):
                tz = cfg["tz"]
            tz = max(-720, min(840, tz))
            set_setting(conn, "scan_mode", mode)
            set_setting(conn, "scan_every", every)
            set_setting(conn, "scan_at", at)
            set_setting(conn, "scan_tz", tz)
            cfg = scan_config(conn)

            # Расписание очистки корзины приходит отдельным блоком: у него свои
            # mode/every/at и срок хранения. Нет блока — не трогаем.
            tdata = data.get("trash")
            if isinstance(tdata, dict):
                tc = trash_config(conn)
                tmode = tdata.get("mode", tc["mode"])
                if tmode not in TRASH_MODES:
                    self._json(400, {"error": "trash.mode: off, interval или daily"})
                    return
                tevery = tc["every"] or TRASH_EVERY_DEFAULT
                if "every" in tdata:
                    try:
                        tevery = int(tdata["every"])
                    except (TypeError, ValueError):
                        self._json(400, {"error": "trash.every: нужно число секунд"})
                        return
                if tevery and tevery < TRASH_EVERY_MIN:
                    self._json(400, {"error": "trash.every: не чаще раза в %d минут"
                                              % (TRASH_EVERY_MIN // 60)})
                    return
                tat = str(tdata.get("at") or tc["at"]).strip()
                if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", tat):
                    self._json(400, {"error": "trash.at: нужно время ЧЧ:ММ"})
                    return
                tdays = tc["days"]
                if "days" in tdata:
                    try:
                        tdays = int(tdata["days"])
                    except (TypeError, ValueError):
                        self._json(400, {"error": "trash.days: нужно число дней"})
                        return
                if not (1 <= tdays <= TRASH_DAYS_MAX):
                    self._json(400, {"error": "trash.days: допустимо 1..%d"
                                              % TRASH_DAYS_MAX})
                    return
                set_setting(conn, "trash_mode", tmode)
                set_setting(conn, "trash_every", tevery)
                set_setting(conn, "trash_at", tat)
                set_setting(conn, "trash_days", tdays)
                set_setting(conn, "trash_tz", tz)
        rt.drop_caches()
        self._json(200, scan_config_public(cfg))

    def _admin_roots(self, admin):
        """Добавить/удалить путь из корней сканирования нельзя на лету (нужен рестарт),
        поэтому отдаём просто подтверждение — оставлено как заготовка."""
        self._json(200, {"all_roots": rt.ROOTS})

    def _admin_app_upload(self, user):
        """Выложить новую сборку: тело запроса — сам APK, версия — в заголовках.

        Так публикация с ПК — один curl без ssh, base64 и docker cp:
        сокет на NAS, файл сразу там, где его читает /app.apk.
        """
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = 0
        if size <= 0:
            self._json(400, {"error": "пустое тело: нужен .apk"})
            return
        if size > 200 * 1024 * 1024:
            self._json(413, {"error": "файл больше 200 МБ"})
            return
        os.makedirs(rt.APP_DIR, exist_ok=True)
        tmp = self._app_path() + ".part"
        left = size
        with open(tmp, "wb") as fh:
            while left > 0:
                chunk = self.rfile.read(min(256 * 1024, left))
                if not chunk:
                    break
                fh.write(chunk)
                left -= len(chunk)
        if left != 0:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            self._json(400, {"error": "файл оборвался на %d байт" % left})
            return
        os.replace(tmp, self._app_path())
        meta = {
            "version": (self.headers.get("X-App-Version") or "").strip()[:32],
            "versionCode": (self.headers.get("X-App-Code") or "").strip()[:12],
            "size": size,
            "uploaded": int(time.time()),
            "by": user.get("username", ""),
        }
        with open(os.path.join(rt.APP_DIR, rt.APP_META), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False)
        print("APK обновлён:", meta, flush=True)
        self._json(200, dict(ok=True, **meta))
