/* Админка: пользователи, пароли, права на каталоги. */
(function () {
  "use strict";

  var el = {
    me: document.getElementById("me"),
    list: document.getElementById("userlist"),
    editor: document.getElementById("editor"),
    logout: document.getElementById("logout"),
    newuser: document.getElementById("newuser"),
    delayInput: document.getElementById("delayInput"),
    hideDocs: document.getElementById("hideDocs"),
    docsThr: document.getElementById("docsThr"),
    docsStat: document.getElementById("docsStat"),
    trashMode: document.getElementById("trashMode"),
    trashEvery: document.getElementById("trashEvery"),
    trashEveryRow: document.getElementById("trashEveryRow"),
    trashAt: document.getElementById("trashAt"),
    trashAtRow: document.getElementById("trashAtRow"),
    trashDays: document.getElementById("trashDays"),
    trashLast: document.getElementById("trashLast"),
    scanMode: document.getElementById("scanMode"),
    scanEvery: document.getElementById("scanEvery"),
    scanEveryRow: document.getElementById("scanEveryRow"),
    scanAt: document.getElementById("scanAt"),
    scanAtRow: document.getElementById("scanAtRow"),
    scanNow: document.getElementById("scanNow"),
    scanLast: document.getElementById("scanLast"),
    facesBtn: document.querySelector('.admintab[data-tab="faces"]'),
    facesPane: document.getElementById("facespane"),
    facesStat: document.getElementById("facesStat"),
    facesSearch: document.getElementById("facesSearch"),
    facesUnnamed: document.getElementById("facesUnnamed"),
    facesMin: document.getElementById("facesMin"),
    facesHint: document.getElementById("facesHint"),
    facesGrid: document.getElementById("facesGrid"),
    facesMore: document.getElementById("facesMore"),
    facesPick: document.getElementById("facesPick"),
    facesPickCnt: document.getElementById("facesPickCnt"),
    facesPickAll: document.getElementById("facesPickAll"),
    facesMerge: document.getElementById("facesMerge"),
    faceBusy: document.getElementById("faceBusy"),
    facesPickCancel: document.getElementById("facesPickCancel"),
    tabs: document.getElementById("admintabs"),
    editbar: document.getElementById("editbar"),
    editBack: document.getElementById("editBack"),
    editWho: document.getElementById("editWho"),
    usersPane: document.getElementById("userspane"),
    settingsPane: document.getElementById("settingspane"),
    datesBtn: document.querySelector('.admintab[data-tab="dates"]'),
    datesPane: document.getElementById("datespane"),
    datesList: document.getElementById("datesList"),
    datesStat: document.getElementById("datesStat"),
    datesReload: document.getElementById("datesReload"),
    trashBtn: document.querySelector('.admintab[data-tab="trash"]'),
    trashPane: document.getElementById("trashpane"),
    trashStat: document.getElementById("trashStat"),
    trashSearch: document.getElementById("trashSearch"),
    trashView: document.getElementById("trashView"),
    trashHint: document.getElementById("trashHint"),
    trashGrid: document.getElementById("trashGrid"),
    trashMore: document.getElementById("trashMore"),
    trashTrain: document.getElementById("trashTrain"),
    trashTrainHint: document.getElementById("trashTrainHint"),
    trashThreshold: document.getElementById("trashThreshold"),
    junkHide: document.getElementById("junkHide")
  };

  var state = {
    // Одна вкладка за раз, как в телефоне: "users" | "faces" | "trash" | "dates" | "settings"
    tab: "users",
    dates: false,
    users: [],
    allRoots: [],
    selected: null,      // id выбранного пользователя
    creating: false,
    faces: false,        // открыта панель «Люди на фото»
    facesOffset: 0,
    facesLoaded: [],
    facesFilter: "",
    // выбор кластеров для слияния — как выбор фото на главном экране
    userTab: "general",  // у учётки две вкладки: «Общие» и «Родные и близкие»
    facesPicking: false,
    // Черновик ролей родни по id пользователя: пока идёт сохранение (900 мс)
    // карточка может перерисоваться, и набранное слово не должно пропадать.
    kinDraft: {},
    facesPicked: [],
    facesMergeBusy: false,
    trash: false,        // открыта панель «Мусор и документы»
    trashOffset: 0,
    trashLoaded: [],
    trashFilter: "",
    trashTotal: 0,
    trashCounts: null,   // счётчики с последнего ответа сервера
    trashHideOn: true,
    tree: {},            // parent -> [paths]
    open: {},            // раскрытые узлы
    checked: {},         // path -> true для выбранного пользователя
    deny: {},            // path -> true: вычеркнуто внутри отмеченного каталога
    notice: null
  };

  function api(url, opts) {
    return fetch(url, Object.assign({ credentials: "same-origin" }, opts || {}))
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok) { throw new Error(d.error || ("HTTP " + r.status)); }
          return d;
        });
      });
  }

  function post(url, body) {
    return api(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    });
  }

  var GB = 1024 * 1024 * 1024;

  // Размер по-человечески: «13,2 ГБ», «840 МБ». Одна функция на всю админку.
  function humanSize(bytes) {
    var b = Number(bytes) || 0;
    if (b >= GB) { return (b / GB).toFixed(1).replace(".", ",") + " ГБ"; }
    if (b >= 1024 * 1024) { return Math.round(b / (1024 * 1024)) + " МБ"; }
    if (b >= 1024) { return Math.round(b / 1024) + " КБ"; }
    return b + " Б";
  }

  /* Экранирование для вставки в innerHTML. Раньше здесь стояла заглушка
     (String(s)), то есть имя пользователя с «<» ломало разметку — сейчас
     честно меняем четыре опасных символа. */
  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  /* В буфер обмена: clipboard API требует https/localhost, поэтому запасной путь
     через скрытую textarea — галерея живёт на http, и это обычный случай. */
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(function () { fallbackCopy(text); });
      return;
    }
    fallbackCopy(text);
  }

  function fallbackCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch (e) { /* молча: не вышло — не беда */ }
    document.body.removeChild(ta);
  }

  /* «Сохранено» — подпись без плашки, почти незаметная. Всплывает внизу и
     сама гаснет: человек видит, что правка ушла на сервер, и ничего не мешает. */
  var savedFlashTimer = null;

  /* Что ещё не ушло на сервер из открытой карточки: правки имени живут до
     потери фокуса, а закрыть окно можно и с полем в фокусе. */
  var flushWhoPending = null;
  window.addEventListener("pagehide", function () {
    if (flushWhoPending) { flushWhoPending(); }
  });
  function savedFlash(text) {
    var n = document.getElementById("savedflash");
    if (!n) {
      n = document.createElement("div");
      n.id = "savedflash";
      n.className = "savedflash";
      document.body.appendChild(n);
    }
    n.textContent = text || "сохранено";
    n.classList.add("savedflash--on");
    if (savedFlashTimer) { clearTimeout(savedFlashTimer); }
    savedFlashTimer = setTimeout(function () {
      n.classList.remove("savedflash--on");
    }, 1600);
  }

  function toast(text, kind) {
    state.notice = { text: text, kind: kind || "ok" };
    render();
    setTimeout(function () {
      if (state.notice && state.notice.text === text) {
        state.notice = null;
        render();
      }
    }, 4000);
  }

  /* ---------------------------------------------------------------- boot */
  api("/api/me").then(function (d) {
    if (!d.user || !d.user.is_admin) {
      location.href = "/login?next=/admin";
      return;
    }
    el.me.textContent = d.user.username;
    state.allRoots = d.all_roots || [];
    setTab("users");
    loadUsers();
    loadSettings();
    loadScanCfg();
  }).catch(function () { location.href = "/login?next=/admin"; });

  function loadSettings() {
    api("/api/admin/settings").then(function (d) {
      el.delayInput.value = d.search_delay_ms;
      el.delayInput.min = d.min;
      el.delayInput.max = d.max;
      el.delaySaveMin = d.min;
      el.delaySaveMax = d.max;
      el.hideDocs.checked = !!d.hide_documents;
      el.junkHide.checked = d.hide_junk === undefined ? true : !!d.hide_junk;
      if (d.docs_threshold !== undefined) {
        el.docsThr.value = Number(d.docs_threshold).toFixed(2);
      }
      renderDocsStat(d.docs_flagged);
    }).catch(function (e) { toast(e.message, "err"); });
  }

  /* Счётчик распознанного — мелкой строкой под полем порога: это не
     пояснение, а факт, и он меняется после каждого обучения. */
  function renderDocsStat(flagged) {
    var f = flagged || {};
    var docs = f.docs || 0;
    // Только документы: мусор считает своя вкладка, здесь его число было
    // маслом масляным и читалось как одно и то же.
    el.docsStat.textContent = docs ? "распознано документов: " + docs : "";
  }

  /* Автосохранение числового поля: 900 мс после последней правки, как в
     мобилке. Кнопки «Сохранить» рядом с числами больше нет. */
  function autoSave(input, handler) {
    var timer = null;
    input.addEventListener("input", function () {
      if (timer) { clearTimeout(timer); }
      timer = setTimeout(function () { timer = null; handler(); }, 900);
    });
    input.addEventListener("blur", function () {
      if (timer) { clearTimeout(timer); timer = null; handler(); }
    });
  }

  /* -------------------------------------------------- полное сканирование */
  var scanCfg = null;

  function loadScanCfg() {
    api("/api/admin/scan_config").then(function (d) {
      renderScanCfg(d);
    }).catch(function (e) { toast(e.message, "err"); });
  }

  /* Человеку показываем местное время, а в базе лежит ещё и смещение пояса:
     контейнер живёт в UTC, и «04:00» без пояса означало бы 10:00 по Омску. */
  function localTz() {
    return -new Date().getTimezoneOffset();
  }

  function scanWhenText(d) {
    if (!d) { return ""; }
    if (d.mode === "off") { return "Автоматический скан выключен."; }
    if (d.mode === "daily") { return "Каждый день в " + d.at + "."; }
    var m = Math.round(d.every / 60);
    if (m % 60 === 0) { return "Каждые " + (m / 60) + " ч."; }
    return "Каждые " + m + " мин.";
  }

  function scanLastText(d) {
    var sc = d && d.scan;
    if (!sc || !sc.finished) {
      return sc && sc.running ? "Скан идёт прямо сейчас…" : "Ещё ни разу не сканировали.";
    }
    var when = new Date(sc.finished * 1000);
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    var stamp = pad(when.getDate()) + "." + pad(when.getMonth() + 1) + " " +
                pad(when.getHours()) + ":" + pad(when.getMinutes());
    return "Последний скан: " + stamp + ", файлов " + sc.seen +
           (sc.added ? ", новых " + sc.added : "") +
           (sc.removed ? ", убрано " + sc.removed : "") +
           (sc.last_error ? " · ошибка: " + sc.last_error : "");
  }

  function renderScanCfg(d) {
    scanCfg = d;
    el.scanMode.value = d.mode;
    // Частоты может не быть в списке (например, старое значение из окружения):
    // тогда добавляем свой пункт, иначе select молча покажет первое.
    var want = String(d.every || 1800);
    var has = false;
    for (var i = 0; i < el.scanEvery.options.length; i++) {
      if (el.scanEvery.options[i].value === want) { has = true; }
    }
    if (!has) {
      var opt = document.createElement("option");
      opt.value = want;
      opt.textContent = "каждые " + Math.round(d.every / 60) + " мин";
      el.scanEvery.appendChild(opt);
    }
    el.scanEvery.value = want;
    el.scanAt.value = d.at;
    el.scanEveryRow.hidden = d.mode !== "interval";
    el.scanAtRow.hidden = d.mode !== "daily";
    el.scanLast.textContent = scanLastText(d);
    renderTrashCfg(d.trash);
  }

  /* ------------------------------------------------ очистка корзины */
  function trashWhenText(t) {
    if (!t) { return ""; }
    if (t.mode === "off") { return "Очистка выключена."; }
    if (t.mode === "daily") { return "Каждый день в " + t.at + "."; }
    var m = Math.round(t.every / 60);
    if (m % 60 === 0) { return "Каждые " + (m / 60) + " ч."; }
    return "Каждые " + m + " мин.";
  }

  function stampOf(epoch) {
    var d = new Date(epoch * 1000);
    var pad = function (n) { return (n < 10 ? "0" : "") + n; };
    return pad(d.getDate()) + "." + pad(d.getMonth() + 1) + " " +
           pad(d.getHours()) + ":" + pad(d.getMinutes());
  }

  function renderTrashCfg(t) {
    if (!t) { return; }
    el.trashMode.value = t.mode;
    var want = String(t.every || 3600);
    var has = false;
    for (var i = 0; i < el.trashEvery.options.length; i++) {
      if (el.trashEvery.options[i].value === want) { has = true; }
    }
    if (!has) {
      var opt = document.createElement("option");
      opt.value = want;
      opt.textContent = "каждые " + Math.round(t.every / 60) + " мин";
      el.trashEvery.appendChild(opt);
    }
    el.trashEvery.value = want;
    el.trashAt.value = t.at;
    el.trashDays.value = t.days;
    el.trashEveryRow.hidden = t.mode !== "interval";
    el.trashAtRow.hidden = t.mode !== "daily";
    var st = t.state || {};
    if (st.running) {
      el.trashLast.textContent = "Корзина чистится прямо сейчас…";
    } else if (t.last) {
      el.trashLast.textContent = "Последняя очистка: " + stampOf(t.last) +
        (t.last_files ? ", файлов " + t.last_files : "") +
        (st.last_error ? " · ошибка: " + st.last_error : "");
    } else {
      el.trashLast.textContent = "Ещё ни разу не чистили.";
    }
  }

  function saveTrashCfg(patch) {
    var cur = (scanCfg && scanCfg.trash) || {};
    var t = {
      mode: patch.mode || cur.mode || "off",
      every: patch.every || cur.every || 3600,
      at: patch.at || cur.at || "05:00",
      days: patch.days || cur.days || 30
    };
    post("/api/admin/scan_config", { trash: t, tz: localTz() })
      .then(function (d) {
        renderScanCfg(d);
        savedFlash(trashWhenText(d.trash));
      })
      .catch(function (e) { toast(e.message, "err"); loadScanCfg(); });
  }

  function saveScanCfg(patch) {
    var body = Object.assign({}, patch, { tz: localTz() });
    post("/api/admin/scan_config", body).then(function (d) {
      renderScanCfg(d);
      savedFlash(scanWhenText(d));
    }).catch(function (e) { toast(e.message, "err"); });
  }

  el.scanMode.addEventListener("change", function () {
    saveScanCfg({ mode: el.scanMode.value });
  });
  el.scanEvery.addEventListener("change", function () {
    saveScanCfg({ every: parseInt(el.scanEvery.value, 10) });
  });
  el.scanAt.addEventListener("change", function () {
    if (!el.scanAt.value) { return; }
    saveScanCfg({ at: el.scanAt.value });
  });
  // Полный скан идёт фоном: вместо «сохранено» показываем процент прямо
  // на кнопке, иначе человек ищет плашку сохранения и не понимает, идёт ли скан.
  var scanPoll = null;

  function scanLabel(pct) {
    el.scanNow.textContent = pct == null ? "🔍 Сканировать сейчас"
      : "⏳ Сканирую… " + pct + " %";
  }

  function pollScan() {
    if (scanPoll) { return; }
    scanPoll = setInterval(function () {
      api("/api/scan").then(function (d) {
        scanLabel(d.pct == null ? 0 : d.pct);
        if (!d.running) {
          clearInterval(scanPoll);
          scanPoll = null;
          scanLabel(null);
          el.scanNow.disabled = false;
          loadScanCfg();
          savedFlash("скан завершён");
        }
      }).catch(function () {}); // один таймаут — не повод бросать опрос
    }, 900);
  }

  el.scanNow.addEventListener("click", function () {
    el.scanNow.disabled = true;
    scanLabel(0);
    post("/api/scan", {}).then(function () {
      pollScan();
    }).catch(function (e) {
      scanLabel(null);
      el.scanNow.disabled = false;
      toast(e.message, "err");
    });
  });

  el.trashMode.addEventListener("change", function () {
    saveTrashCfg({ mode: el.trashMode.value });
  });
  el.trashEvery.addEventListener("change", function () {
    saveTrashCfg({ every: parseInt(el.trashEvery.value, 10) });
  });
  el.trashAt.addEventListener("change", function () {
    if (el.trashAt.value) { saveTrashCfg({ at: el.trashAt.value }); }
  });
  autoSave(el.trashDays, function () {
    var v = parseInt(el.trashDays.value, 10);
    if (!isFinite(v) || v < 1) { return; }
    saveTrashCfg({ days: v });
  });

  /* Пояснение по нажатию на «i»: одна всплывашка на страницу, ставим рядом
     с пиктограммкой. Текст берём из data-i. */
  (function () {
    var pop = document.getElementById("infoPop");
    if (!pop) { return; }
    document.addEventListener("click", function (e) {
      var dot = e.target && e.target.closest ? e.target.closest(".infodot") : null;
      if (dot) {
        var txt = dot.getAttribute("data-i") || "";
        if (!pop.hidden && pop.dataset.for === txt) { pop.hidden = true; return; }
        pop.textContent = txt;
        pop.dataset.for = txt;
        pop.hidden = false;
        var r = dot.getBoundingClientRect();
        var w = Math.min(320, window.innerWidth - 16);
        pop.style.width = w + "px";
        var left = r.right - w;
        if (left < 8) { left = 8; }
        if (left + w > window.innerWidth - 8) { left = window.innerWidth - w - 8; }
        pop.style.left = left + "px";
        pop.style.top = (r.bottom + window.scrollY + 6) + "px";
        return;
      }
      if (!pop.hidden && (!e.target.closest || !e.target.closest("#infoPop"))) {
        pop.hidden = true;
      }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { pop.hidden = true; }
    });
  })();

  el.hideDocs.addEventListener("change", function () {
    var on = el.hideDocs.checked;
    el.hideDocs.disabled = true;
    post("/api/admin/settings", { hide_documents: on })
      .then(function (d) {
        el.hideDocs.checked = !!d.hide_documents;
        savedFlash(d.hide_documents ? "Документы скрыты" : "Документы показываются");
      })
      .catch(function (e) {
        el.hideDocs.checked = !on;
        toast(e.message, "err");
      })
      .then(function () { el.hideDocs.disabled = false; });
  });

  // Мусор — свой переключатель: раньше он прятался вместе с документами,
  // и одна галочка отвечала за два разных дела.
  el.junkHide.addEventListener("change", function () {
    var on = el.junkHide.checked;
    el.junkHide.disabled = true;
    post("/api/admin/settings", { hide_junk: on })
      .then(function (d) {
        el.junkHide.checked = !!d.hide_junk;
        savedFlash(d.hide_junk ? "Мусор прячется" : "Мусор показывается");
        loadTrash(true);
      })
      .catch(function (e) {
        el.junkHide.checked = !on;
        toast(e.message, "err");
      })
      .then(function () { el.junkHide.disabled = false; });
  });

  autoSave(el.delayInput, function () {
    var v = parseInt(el.delayInput.value, 10);
    if (!isFinite(v)) { return; }
    if (v < (el.delaySaveMin || 300) || v > (el.delaySaveMax || 5000)) { return; }
    post("/api/admin/settings", { search_delay_ms: v })
      .then(function (d) {
        el.delayInput.value = d.search_delay_ms;
        savedFlash("Задержка: " + d.search_delay_ms + " мс");
      })
      .catch(function (e) { toast(e.message, "err"); });
  });

  autoSave(el.docsThr, function () {
    var v = parseFloat(el.docsThr.value);
    if (!isFinite(v) || v < -1 || v > 1) { return; }
    post("/api/admin/settings", { docs_threshold: v })
      .then(function (d) {
        el.docsThr.value = Number(d.docs_threshold).toFixed(2);
        renderDocsStat(d.docs_flagged);
        savedFlash("Порог документов: " + el.docsThr.value);
      })
      .catch(function (e) { toast(e.message, "err"); });
  });

  el.logout.addEventListener("click", function () {
    post("/api/logout").then(function () { location.href = "/login"; });
  });

  el.newuser.addEventListener("click", function () {
    // Форма создания живёт на вкладке учёток: с другой вкладки она бы просто
    // не показалась, и это выглядело бы как «кнопка не работает».
    setTab("users");
    state.creating = true;
    state.selected = null;
    state.checked = {};
    render();
  });

  function loadUsers() {
    api("/api/admin/users").then(function (d) {
      state.users = d.users || [];
      state.allRoots = d.all_roots || state.allRoots;
      if (state.selected && !findUser(state.selected)) { state.selected = null; }
      render();
    }).catch(function (e) { toast(e.message, "err"); });
  }

  function findUser(id) {
    for (var i = 0; i < state.users.length; i++) {
      if (state.users[i].id === id) { return state.users[i]; }
    }
    return null;
  }

  /* -------------------------------------------------------------- render */
  /* --------------------------------------------------- люди на фото --- */
  function facesUrl(offset) {
    var u = "/api/admin/faces?limit=120&offset=" + (offset || 0) +
            "&min_size=" + (parseInt(el.facesMin.value, 10) || 3);
    if (el.facesUnnamed.checked) { u += "&named=no"; }
    // Поиск идёт на сервере — по имени и псевдонимам сразу по всем кластерам,
    // а не только по тем 120, что уже подгружены в сетку.
    var q = (state.facesFilter || "").trim();
    if (q) { u += "&q=" + encodeURIComponent(q); }
    return u;
  }

  function loadFaces(reset) {
    if (reset) {
      state.facesOffset = 0;
      state.facesLoaded = [];
      el.facesGrid.textContent = "";
    }
    el.facesHint.textContent = "Загрузка…";
    api(facesUrl(state.facesOffset)).then(function (d) {
      el.facesHint.textContent = "";
      el.facesStat.textContent = d.total + " кластеров · без имени: " + d.unnamed;
      (d.clusters || []).forEach(function (c) {
        state.facesLoaded.push(c);
        el.facesGrid.appendChild(faceCard(c));
      });
      state.facesOffset += (d.clusters || []).length;
      el.facesMore.hidden = state.facesOffset >= d.total;
      applyFacesFilter();
      facesPickSync();
    }).catch(function (e) {
      el.facesHint.textContent = "Ошибка: " + e.message;
    });
  }

  function applyFacesFilter() {
    var q = state.facesFilter.trim().toLowerCase();
    Array.prototype.forEach.call(el.facesGrid.children, function (card) {
      var nm = (card.getAttribute("data-name") || "").toLowerCase();
      card.hidden = !!q && nm.indexOf(q) < 0;
    });
  }

  /* ---------------------------------------- слияние кластеров (выбор) ---
   * Жест тот же, что на главном экране: долгое нажатие включает режим,
   * дальше клик по карточке ставит/снимает галочку. */
  function facesPickSync() {
    var n = state.facesPicked.length;
    el.facesPick.hidden = !state.facesPicking;
    el.facesPickCnt.textContent = "выбрано: " + n;
    el.facesMerge.disabled = n < 2 || state.facesMergeBusy;
    el.facesPickAll.textContent = n > 0 && n === el.facesGrid.children.length
      ? "Снять все" : "Все";
    el.facesPane.classList.toggle("faces--picking", state.facesPicking);
    Array.prototype.forEach.call(el.facesGrid.children, function (card) {
      var id = parseInt(card.getAttribute("data-id"), 10);
      card.classList.toggle("facecard--picked",
        state.facesPicking && state.facesPicked.indexOf(id) >= 0);
    });
  }

  function facesPickStart(id) {
    state.facesPicking = true;
    if (state.facesPicked.indexOf(id) < 0) { state.facesPicked.push(id); }
    facesPickSync();
  }

  function facesPickToggle(id) {
    var i = state.facesPicked.indexOf(id);
    if (i >= 0) { state.facesPicked.splice(i, 1); }
    else { state.facesPicked.push(id); }
    facesPickSync();
  }

  function facesPickEnd() {
    state.facesPicking = false;
    state.facesPicked = [];
    facesPickSync();
  }

  function mergeFaces() {
    if (state.facesPicked.length < 2 || state.facesMergeBusy) { return; }
    state.facesMergeBusy = true;
    facesPickSync();
    faceBusy(true);
    post("/api/admin/faces/merge", { ids: state.facesPicked.slice() }).then(function (d) {
      faceBusy(false);
      state.facesMergeBusy = false;
      state.facesPicking = false;
      state.facesPicked = [];
      toast("Объединено: " + d.merged + ", фото теперь: " + d.size);
      loadFaces(true);
    }).catch(function (e) {
      faceBusy(false);
      state.facesMergeBusy = false;
      facesPickSync();
      toast("Ошибка: " + e.message, "err");
    });
  }

  // Версия раскладки кластеров: bbox, пересчитанные при смене нормировки,
  // имеют те же id, поэтому без параметра браузер отдаёт старую обложку из кэша
  // (сутки). Меняем число при каждой пересборке кластеров.
  var FACE_COVER_VER = 3;

  // «1985-05-14» → «14.05.1985», «--05-14» → «14.05»: год необязателен.
  // «1985-05-14» → «14.05.1985», «--05-14» → «14.05».
  // Внимание: «--05-14».split("-") даёт 4 куска, а не 3 — из-за ведущих дефисов.
  // Поэтому префикс отрезаем руками, а не полагаемся на число частей.
  function birthRu(iso) {
    if (!iso) { return ""; }
    var s = String(iso).trim();
    var year = "";
    if (s.indexOf("--") === 0) {
      s = s.slice(2);                 // год неизвестен: остаётся «ММ-ДД»
    } else if (/^\d{4}-/.test(s)) {
      year = "." + s.slice(0, 4);
      s = s.slice(5);
    }
    var p = s.split("-");
    if (p.length !== 2) { return iso; }
    return p[1] + "." + p[0] + year;
  }

  function faceCard(c) {
    var card = document.createElement("div");
    card.className = "facecard";
    card.setAttribute("data-name", c.name || "");
    card.setAttribute("data-id", String(c.id));

    var img = document.createElement("img");
    img.className = "facecard__img";
    img.loading = "lazy";
    img.alt = c.name || "лицо";
    img.src = "/api/face/cover/" + c.id + "?v=" + FACE_COVER_VER;
    card.appendChild(img);

    var nm = document.createElement("input");
    nm.className = "input facecard__name";
    nm.type = "text";
    nm.maxLength = 200;
    nm.placeholder = "Имя (можно несколько через запятую)";
    nm.value = (c.aliases && c.aliases.length ? c.aliases.join(", ") : (c.name || ""));
    card.appendChild(nm);

    // Дата рождения — там же, где имя: это свойство человека, а не роли.
    // Год можно не писать, для поиска хватает дня и месяца.
    var birth = document.createElement("input");
    birth.className = "input facecard__birth";
    birth.type = "text";
    birth.placeholder = "дд.мм.гггг";
    birth.title = "Дата рождения: дд.мм.гггг (год можно не указывать)";
    birth.value = birthRu(c.birth);
    birth.addEventListener("change", function () {
      var raw = birth.value.trim();
      faceBusy(true);
      post("/api/admin/faces/birth", { id: c.id, birth: raw }).then(function (d) {
        faceBusy(false);
        c.birth = d.birth || "";
        birth.value = birthRu(c.birth);
        toast(d.birth ? "Дата рождения сохранена" : "Дата рождения стёрта");
      }).catch(function (e) {
        faceBusy(false);
        birth.value = birthRu(c.birth);
        toast("Ошибка: " + e.message, "err");
      });
    });
    card.appendChild(birth);

    var row = document.createElement("div");
    row.className = "facecard__row";
    var cnt = document.createElement("span");
    cnt.className = "facecard__cnt";
    cnt.textContent = c.size + " фото";
    row.appendChild(cnt);

    // Кнопки «Сохранить» нет: имя уходит само через 900 мс после правки,
    // как и все остальные настройки. Справа — честный статус.
    var stat = document.createElement("span");
    stat.className = "facecard__state";
    row.appendChild(stat);
    card.appendChild(row);

    var orig = nm.value;
    var timer = null;
    var busy = false;

    // Карточки, которые ждут, пока из них уйдут, чтобы спрятаться по фильтру
  // «только без имени». Имя сохраняется само через 900 мс, и раньше карточка
  // исчезала прямо между буквами.
  var pendingHide = [];

  function flushPendingHide() {
    pendingHide = pendingHide.filter(function (card) {
      if (!card.isConnected) { return false; }
      // фильтр сняли или имя стёрли — прятать нечего
      if (!el.facesUnnamed.checked || !card.getAttribute("data-name")) { return false; }
      // фокус всё ещё внутри (имя или дата рождения) — ждём дальше
      if (card.contains(document.activeElement)) { return true; }
      card.hidden = true;
      return false;
    });
  }

  /**
   * Спрятать карточку не раньше, чем человек закончил с ней.
   *
   * Отдельного таймера нет: ждём события фокуса. `focusin` надёжнее
   * `focusout` — он приходит уже с новым элементом, и не важно, куда ушли:
   * в соседнее поле той же карточки, в поиск или вообще из окна.
   */
  function queueHide(card) {
    if (pendingHide.indexOf(card) < 0) { pendingHide.push(card); }
    flushPendingHide();
  }

  // «Сохранение…» по центру экрана. Держим минимум 1,6 с: на быстром
  // ответе плашка иначе мигает и понять, было ли сохранение, нельзя.
  // Вове нужен такой же темп, как в мобилке (там 1,8 с).
  var busyCount = 0;
  var busyUntil = 0;
  var busyTimer = null;

  function faceBusy(on) {
    busyCount = Math.max(0, busyCount + (on ? 1 : -1));
    if (on) {
      busyUntil = Math.max(busyUntil, Date.now() + 1600);
      clearTimeout(busyTimer);
      busyTimer = null;
      el.faceBusy.hidden = false;
      return;
    }
    if (busyCount > 0) { return; }
    var left = busyUntil - Date.now();
    if (left <= 0) { el.faceBusy.hidden = true; return; }
    clearTimeout(busyTimer);
    busyTimer = setTimeout(function () {
      if (busyCount === 0) { el.faceBusy.hidden = true; }
    }, left);
  }

  document.addEventListener("focusin", flushPendingHide, true);
  document.addEventListener("focusout", flushPendingHide, true);
  window.addEventListener("blur", flushPendingHide);

  function pushName() {
      var val = nm.value.trim();
      if (val === orig.trim()) { stat.textContent = ""; return; }
      if (busy) { timer = setTimeout(pushName, 900); return; }
      busy = true;
      stat.textContent = "сохраняю…";
      faceBusy(true);
      post("/api/admin/faces/name", { id: c.id, name: val }).then(function (d) {
        busy = false;
        faceBusy(false);
        c.name = d.name || "";
        c.aliases = d.aliases || [];
        card.setAttribute("data-name", (c.aliases || []).join(" ") || c.name);
        var fresh = c.aliases && c.aliases.length ? c.aliases.join(", ") : c.name;
        // не затираем то, что человек успел набрать за время запроса
        if (nm.value.trim() === val) { nm.value = fresh; }
        orig = fresh;
        card.classList.toggle("facecard--named", !!c.name);
        stat.textContent = "сохранено";
        // Фильтр «без имени» убирает карточку только когда из неё ушли:
        // имя сохраняется на паузе 900 мс, и раньше карточка исчезала
        // прямо между буквами.
        if (el.facesUnnamed.checked && c.name) { queueHide(card); }
      }).catch(function (e) {
        busy = false;
        faceBusy(false);
        stat.textContent = "не сохранилось";
        toast("Ошибка: " + e.message, "err");
      });
    }

    // Пока поле в фокусе — не сохраняем вообще: на паузе 900 мс посреди
    // набора приходил ответ и подменял текст, буквы «исчезали».
    nm.addEventListener("input", function () {
      if (timer) { clearTimeout(timer); timer = null; }
      if (nm.value.trim() === orig.trim()) { stat.textContent = ""; return; }
      stat.textContent = "…";
    });
    nm.addEventListener("blur", function () {
      if (timer) { clearTimeout(timer); timer = null; }
      pushName();
    });
    // Enter — не ждать паузы.
    nm.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        ev.preventDefault();
        if (timer) { clearTimeout(timer); timer = null; }
        pushName();
      }
    });

    card.addEventListener("click", function (ev) {
      if (state.facesPicking) {
        ev.preventDefault();
        facesPickToggle(c.id);
        return;
      }
      if (ev.target === img) {
        window.open("/img/full/" + c.photo_id, "_blank", "noopener");
      }
    });
    img.style.cursor = "pointer";
    img.title = "Открыть это фото";

    // кружок выбора и долгое нажатие — только для слияния кластеров
    var pick = document.createElement("span");
    pick.className = "facecard__pick";
    card.appendChild(pick);
    var pressTimer = null;
    card.addEventListener("pointerdown", function (ev) {
      if (state.facesPicking) { return; }
      var t = ev.target;
      if (t && t.closest && t.closest("input,button")) { return; }
      pressTimer = setTimeout(function () {
        pressTimer = null;
        facesPickStart(c.id);
      }, 450);
    });
    ["pointerup", "pointerleave", "pointercancel"].forEach(function (name) {
      card.addEventListener(name, function () {
        if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; }
      });
    });
    card.addEventListener("contextmenu", function (ev) {
      if (state.facesPicking) { ev.preventDefault(); }
    });

    if (c.name) { card.classList.add("facecard--named"); }
    return card;
  }

  /* ------------------------------------------------------- мусор --- */
  function trashUrl(offset) {
    var u = "/api/admin/trash?limit=120&offset=" + (offset || 0) +
            "&view=" + encodeURIComponent(el.trashView.value);
    var q = el.trashSearch.value.trim();
    if (q) { u += "&q=" + encodeURIComponent(q); }
    return u;
  }

  function paintTrashStat() {
    var c = state.trashCounts;
    if (!c) { return; }
    el.trashStat.textContent = state.trashTotal + " фото" +
      " · мусор: " + c.trash +
      " · не мусор: " + c.keep +
      " · спрячется: " + c.auto +
      (state.trashHideOn ? "" : " · автоскрытие выключено");
  }

  function loadTrash(reset) {
    if (reset) {
      state.trashOffset = 0;
      state.trashLoaded = [];
      el.trashGrid.textContent = "";
    }
    el.trashHint.textContent = "Загрузка…";
    api(trashUrl(state.trashOffset)).then(function (d) {
      el.trashHint.textContent = "";
      state.trashTotal = d.total;
      state.trashCounts = d.counts;
      state.trashHideOn = d.hide_on;
      if (d.threshold !== undefined) { el.trashThreshold.value = d.threshold; }
      paintTrashStat();
      (d.photos || []).forEach(function (p) {
        state.trashLoaded.push(p);
        el.trashGrid.appendChild(trashCard(p));
      });
      state.trashOffset += (d.photos || []).length;
      el.trashMore.hidden = state.trashOffset >= d.total;
    }).catch(function (e) {
      el.trashHint.textContent = "Ошибка: " + e.message;
    });
  }

  function trashCard(p) {
    var card = document.createElement("div");
    card.className = "facecard trashcard" +
      (p.label === 1 ? " trashcard--trash" : "") +
      (p.label === 0 ? " trashcard--keep" : "") +
      (p.hidden ? " trashcard--hidden" : "");

    var img = document.createElement("img");
    img.className = "facecard__img";
    img.loading = "lazy";
    img.alt = p.name || "фото";
    img.src = "/img/thumb/?p=" + encodeURIComponent(p.path);
    card.appendChild(img);

    var bar = document.createElement("div");
    bar.className = "trashcard__bar";

    var trash = document.createElement("button");
    trash.type = "button";
    trash.className = "btn btn--mini";
    trash.textContent = p.label === 1 ? "🚫 в мусоре" : "🚫 мусор";
    bar.appendChild(trash);

    var keep = document.createElement("button");
    keep.type = "button";
    keep.className = "btn btn--mini";
    keep.textContent = p.label === 0 ? "✅ не мусор" : "✅ оставить";
    bar.appendChild(keep);

    card.appendChild(bar);

    var name = document.createElement("div");
    name.className = "facecard__hint trashcard__name";
    name.textContent = p.name || "";
    card.appendChild(name);

    function mark(label) {
      trash.disabled = true;
      keep.disabled = true;
      post("/api/admin/trash", { id: p.id, label: label }).then(function (d) {
        p.label = d.label;
        p.score = d.score;
        p.hidden = (d.label === 1);
        if (d.counts) {
          state.trashCounts = {
            trash: d.counts.trash,
            keep: d.counts.keep,
            auto: state.trashCounts ? state.trashCounts.auto : 0
          };
          paintTrashStat();
        }
        card.className = "facecard trashcard" +
          (p.label === 1 ? " trashcard--trash" : "") +
          (p.label === 0 ? " trashcard--keep" : "") +
          (p.hidden ? " trashcard--hidden" : "");
        trash.textContent = p.label === 1 ? "🚫 в мусоре" : "🚫 мусор";
        keep.textContent = p.label === 0 ? "✅ не мусор" : "✅ оставить";
        toast(label === 1 ? "Отмечено как мусор"
              : (label === 0 ? "Оставлено в галерее" : "Метка снята"));
      }).catch(function (e) {
        toast("Ошибка: " + e.message, "err");
      }).then(function () {
        trash.disabled = false;
        keep.disabled = false;
      });
    }

    trash.addEventListener("click", function (ev) {
      ev.stopPropagation();
      mark(p.label === 1 ? null : 1);
    });
    keep.addEventListener("click", function (ev) {
      ev.stopPropagation();
      mark(p.label === 0 ? null : 0);
    });

    img.addEventListener("click", function () {
      window.open("/img/full/?p=" + encodeURIComponent(p.path), "_blank", "noopener");
    });
    img.style.cursor = "pointer";

    return card;
  }

  /** Часовой пояс браузера в минутах на восток: сервер считает «день» по нему. */
  function tzMin() {
    return -new Date().getTimezoneOffset();
  }

  /**
   * Папки, где дата снимков похожа на ошибку. Сервер ищет два случая: дата
   * в имени папки расходится с базой, и вся папка стоит на 1 января (нет EXIF).
   */
  function loadDates() {
    el.datesStat.textContent = "Считаю…";
    el.datesList.textContent = "";
    api("/api/admin/dates/suspect?tz=" + tzMin()).then(function (d) {
      renderDates(d);
    }).catch(function (e) {
      el.datesStat.textContent = "Ошибка: " + e.message;
    });
  }

  function renderDates(d) {
    var groups = (d && d.groups) || [];
    el.datesList.textContent = "";
    el.datesStat.textContent = groups.length ? "папок: " + groups.length : "подозрительных папок нет";
    if (!groups.length) {
      var ok = document.createElement("div");
      ok.className = "notice";
      ok.textContent = "Все даты выглядят правдоподобно.";
      el.datesList.appendChild(ok);
      return;
    }
    groups.forEach(function (g) { el.datesList.appendChild(dateCard(g)); });
  }

  function dateCard(g) {
    var card = document.createElement("div");
    card.className = "datecard";

    var main = document.createElement("div");
    main.className = "datecard__main";
    var title = document.createElement("div");
    title.className = "datecard__title";
    title.textContent = g.title;
    main.appendChild(title);
    var sub = document.createElement("div");
    sub.className = "datecard__sub";
    sub.textContent = g.rel + " · " + g.count + " фото · сейчас " +
      g.have.split("-").reverse().join(".") +
      (g.kind === "stub" ? " (похоже, EXIF потерян)" : "");
    main.appendChild(sub);
    card.appendChild(main);

    var date = document.createElement("input");
    date.className = "input datecard__date";
    date.type = "date";
    date.value = g.suggest || g.have;
    card.appendChild(date);

    var days = document.createElement("input");
    days.className = "input datecard__days";
    days.type = "number";
    days.min = "1";
    days.max = "31";
    days.value = String(g.days || 1);
    days.title = "На сколько дней растянуть";
    card.appendChild(days);

    var go = document.createElement("button");
    go.type = "button";
    go.className = "btn btn--primary";
    go.textContent = "Поставить";
    go.addEventListener("click", function () {
      var v = (date.value || "").trim();
      if (!/^\d{4}-\d{2}-\d{2}$/.test(v)) {
        toast("Нужна дата вида ГГГГ-ММ-ДД", "err");
        return;
      }
      go.disabled = true;
      go.textContent = "Ставлю…";
      post("/api/admin/dates/apply", {
        root: g.root, rel: g.rel, date: v,
        days: parseInt(days.value, 10) || 1, tz: tzMin()
      }).then(function (res) {
        card.className = "datecard datecard--done";
        go.textContent = "Готово";
        savedFlash("Дата поставлена: " + res.count + " фото");
        setTimeout(function () {
          if (card.parentNode) { card.parentNode.removeChild(card); }
        }, 700);
      }).catch(function (e) {
        go.disabled = false;
        go.textContent = "Поставить";
        toast("Ошибка: " + e.message, "err");
      });
    });
    card.appendChild(go);
    return card;
  }

  /**
   * Переключение вкладок. Одна панель за раз, как в телефоне: раньше каждая
   * кнопка была отдельным тумблером, и приходилось помнить, что открыто.
   * Данные грузятся при первом заходе на вкладку, повторный заход не дёргает сервер.
   */
  function setTab(tab) {
    state.tab = tab;
    state.faces = tab === "faces";
    state.trash = tab === "trash";
    state.dates = tab === "dates";
    Array.prototype.forEach.call(el.tabs.querySelectorAll(".admintab"), function (b) {
      var on = b.getAttribute("data-tab") === tab;
      b.classList.toggle("admintab--on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    render();
    if (tab === "dates") { loadDates(); }
    if (tab === "trash" && !state.trashLoaded.length) { loadTrash(true); }
    if (tab === "faces" && !state.facesLoaded.length) { loadFaces(true); }
  }

  el.tabs.addEventListener("click", function (ev) {
    var b = ev.target.closest(".admintab");
    if (b) { setTab(b.getAttribute("data-tab")); }
  });

  el.editBack.addEventListener("click", function () {
    state.selected = null;
    state.creating = false;
    state.notice = null;
    render();
  });


  el.datesReload.addEventListener("click", function () { loadDates(); });

  el.trashMore.addEventListener("click", function () { loadTrash(false); });
  el.trashView.addEventListener("change", function () { loadTrash(true); });

  // Кнопка уборки: отправляет метки в сервис поиска, тот считает похожесть
  // и возвращает оценки; сервер сам перезаписывает doc_flags.
  el.trashTrain.addEventListener("click", function () {
    el.trashTrain.disabled = true;
    el.trashTrainHint.textContent = "Считаю…";
    post("/api/admin/trash/train", {}).then(function (d) {
      var s = d.stats || {};
      el.trashTrainHint.textContent =
        "Готово: оценено " + s.total + " фото · спрячется " + s.hidden_now +
        " · из отмеченных попало " + (s.would_hit || 0) + " из " + s.pos +
        " · " + (s.ms || 0) + " мс";
      if (s.threshold !== undefined) { el.trashThreshold.value = s.threshold; }
      toast("Похожий мусор убран");
      loadTrash(true);
    }).catch(function (e) {
      el.trashTrainHint.textContent = "Ошибка: " + e.message;
      toast("Ошибка: " + e.message, "err");
    }).then(function () {
      el.trashTrain.disabled = false;
    });
  });

  // Порог мусора — значение, а не действие: сохраняется сам, кнопки нет.
  autoSave(el.trashThreshold, function () {
    var v = parseFloat(el.trashThreshold.value);
    if (isNaN(v)) { return; }
    post("/api/admin/settings", { doc_threshold: v }).then(function (d) {
      savedFlash("Порог мусора: " + Number(d.docs_threshold).toFixed(2));
      loadTrash(true);
    }).catch(function (e) {
      toast("Ошибка: " + e.message, "err");
    });
  });

  var trashTimer = null;
  el.trashSearch.addEventListener("input", function () {
    clearTimeout(trashTimer);
    trashTimer = setTimeout(function () { loadTrash(true); }, 300);
  });

  el.facesMore.addEventListener("click", function () { loadFaces(false); });

  el.facesPickAll.addEventListener("click", function () {
    var ids = [];
    Array.prototype.forEach.call(el.facesGrid.children, function (card) {
      if (card.hidden) { return; }
      var id = parseInt(card.getAttribute("data-id"), 10);
      if (id) { ids.push(id); }
    });
    state.facesPicked = state.facesPicked.length === ids.length ? [] : ids;
    facesPickSync();
  });
  el.facesMerge.addEventListener("click", mergeFaces);
  el.facesPickCancel.addEventListener("click", facesPickEnd);
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Escape" || !state.facesPicking) { return; }
    ev.stopPropagation();
    facesPickEnd();
  });

  el.facesMin.addEventListener("change", function () { loadFaces(true); });
  el.facesUnnamed.addEventListener("change", function () { loadFaces(true); });

  var facesTimer = null;
  el.facesSearch.addEventListener("input", function () {
    clearTimeout(facesTimer);
    facesTimer = setTimeout(function () {
      state.facesFilter = el.facesSearch.value;
      // фильтруем на сервере: он знает и псевдонимы, и кластеры за пределами страницы
      loadFaces(true);
    }, 250);
  });

  function render() {
    var users = state.tab === "users";
    var card = users && (state.creating || state.selected !== null);
    renderList();
    el.usersPane.hidden = !users || card;
    el.editbar.hidden = !card;
    el.editor.hidden = !card;
    el.settingsPane.hidden = state.tab !== "settings";
    el.facesPane.hidden = state.tab !== "faces";
    el.trashPane.hidden = state.tab !== "trash";
    el.datesPane.hidden = state.tab !== "dates";
    if (card) {
      renderEditor();
      var u = state.creating ? null : findUser(state.selected);
      el.editWho.textContent = state.creating
        ? "Новый пользователь"
        : (u ? userTitle(u) : "");
    }
  }

  /** Как зовут человека: имя и фамилия, логин — только если имени нет. */
  function userTitle(u) {
    var full = ((u.first_name || "") + " " + (u.last_name || "")).trim();
    return full || (u.full_name || "").trim() || u.username || "";
  }

  function renderList() {
    el.list.textContent = "";
    state.users.forEach(function (u) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "userrow" + (u.id === state.selected ? " userrow--active" : "");
      // Мини-фото владельца: сервер ищет в «Людях» человека с тем же именем.
      // Не нашёл — кружок с первой буквой имени, чтобы строка не прыгала.
      var ava = document.createElement("span");
      ava.className = "userrow__ava";
      if (u.avatar) {
        var img = document.createElement("img");
        img.src = u.avatar;
        img.alt = "";
        // обложка могла не отдаться — тогда остаётся буква
        img.addEventListener("error", function () { img.hidden = true; });
        ava.appendChild(img);
      }
      var ini = document.createElement("span");
      ini.className = "userrow__ini";
      ini.textContent = (u.first_name || u.username || "?").trim().charAt(0).toUpperCase();
      ava.appendChild(ini);
      b.appendChild(ava);

      var name = document.createElement("span");
      name.className = "userrow__name";
      // Логин в списке не показываем: человеку понятнее «Владимир Алешков»,
      // а не «vovten». Логин останется запасным, если имя не задано.
      name.textContent = (u.full_name || [u.first_name, u.last_name]
        .filter(function (x) { return x && x.trim(); }).join(" ") || u.username).trim();
      b.appendChild(name);
      if (u.is_admin) {
        var adm = document.createElement("span");
        adm.className = "badge badge--admin";
        adm.textContent = "админ";
        b.appendChild(adm);
      }
      if (u.must_change) {
        var tmp = document.createElement("span");
        tmp.className = "badge";
        tmp.textContent = "временный пароль";
        tmp.title = "Ещё не сменил пароль, выданный при создании";
        b.appendChild(tmp);
      }
      if (u.disabled) {
        var off = document.createElement("span");
        off.className = "badge badge--off";
        off.textContent = "выкл";
        b.appendChild(off);
      }
      var dot = document.createElement("span");
      dot.className = "userrow__dot" + (u.online ? " userrow__dot--on" : "");
      dot.title = u.online ? "На связи" : "Не в сети";
      b.appendChild(dot);

      b.addEventListener("click", function () {
        state.creating = false;
        state.selected = u.id;
        state.userTab = "general";
        state.checked = {};
        state.deny = {};
        (u.roots || []).forEach(function (p) { state.checked[p] = true; });
        (u.deny || []).forEach(function (p) { state.deny[p] = true; });
        state.tree = {};
        state.open = {};
        render();
        loadTree("");
        openTicked();
      });
      el.list.appendChild(b);
    });
  }

  function field(label, input) {
    // Если внутри есть кнопка («глазик»), берём div: клик по кнопке внутри
    // label перекинул бы фокус на поле и мог бы сработать дважды.
    var isWrap = input.classList && input.classList.contains("pwdwrap");
    var wrap = document.createElement(isWrap ? "div" : "label");
    wrap.className = "field";
    var span = document.createElement("span");
    span.className = "field__label";
    span.textContent = label;
    wrap.appendChild(span);
    wrap.appendChild(input);
    return wrap;
  }

  function textInput(value, type, placeholder) {
    var inp = document.createElement("input");
    inp.type = type || "text";
    inp.value = value == null ? "" : value;
    if (placeholder) { inp.placeholder = placeholder; }
    inp.autocomplete = type === "password" ? "new-password" : "off";
    inp.spellcheck = false;
    return inp;
  }

  // Кнопка-«глазик»: показать/скрыть введённый пароль. Возвращает обёртку,
  // у которой есть get/set .value (как у input), чтобы код вокруг не менялся.
  function withEye(inp) {
    if (!inp || inp.type !== "password") { return inp; }
    var wrap = document.createElement("span");
    wrap.className = "pwdwrap";
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pwdview";
    btn.setAttribute("aria-pressed", "false");
    btn.setAttribute("aria-label", "Показать пароль");
    btn.title = "Показать пароль";
    btn.innerHTML = '<svg class="eye-closed" viewBox="0 0 24 24" width="20" height="20"' +
      ' aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"' +
      ' stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M2 8a10.645 10.645 0 0 0 20 0"/>' +
      '<path d="m4 15 1.726-2.05"/><path d="m20 15-1.726-2.05"/>' +
      '<path d="m9 18 .722-3.25"/><path d="m15 18-.722-3.25"/></svg>' +
      '<svg class="eye-open" viewBox="0 0 24 24" width="20" height="20"' +
      ' aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"' +
      ' stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/>' +
      '<circle cx="12" cy="12" r="3"/></svg>';
    btn.addEventListener("click", function (ev) {
      ev.preventDefault();
      var on = inp.type === "password";
      inp.type = on ? "text" : "password";
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.setAttribute("aria-label", on ? "Скрыть пароль" : "Показать пароль");
      btn.title = on ? "Скрыть пароль" : "Показать пароль";
      btn.classList.toggle("pwdview--on", on);
      inp.focus();
    });
    wrap.appendChild(inp);
    wrap.appendChild(btn);
    Object.defineProperty(wrap, "value", {
      get: function () { return inp.value; },
      set: function (v) { inp.value = v; }
    });
    wrap.focus = function () { inp.focus(); };
    return wrap;
  }

  function renderEditor() {
    el.editor.textContent = "";

    if (state.notice) {
      var n = document.createElement("div");
      n.className = "notice notice--" + (state.notice.kind === "err" ? "err" : "ok");
      var ntx = document.createElement("span");
      ntx.textContent = state.notice.text;
      n.appendChild(ntx);
      // Временный пароль показывается один раз — даём сохранить его в буфер.
      if (state.notice.copy) {
        var copy = document.createElement("button");
        copy.type = "button";
        copy.className = "btn btn--mini notice__copy";
        copy.textContent = "Скопировать";
        copy.addEventListener("click", function () {
          copyText(state.notice ? state.notice.copy : "");
          copy.textContent = "Скопировано";
        });
        n.appendChild(copy);
      }
      el.editor.appendChild(n);
    }

    if (state.creating) {
      renderCreate();
      return;
    }
    var u = findUser(state.selected);
    if (!u) {
      var p = document.createElement("div");
      p.className = "notice";
      p.textContent = "Выберите пользователя слева или создайте нового.";
      el.editor.appendChild(p);
      return;
    }
    renderEdit(u);
  }

  function renderCreate() {
    var panel = document.createElement("div");
    panel.className = "panel";
    panel.innerHTML = "<h2 class=\"panel__title\">Новый пользователь</h2>";

    var username = textInput("", "text", "например, ksusha");
    var password = textInput("", "password", "пусто — сгенерирую сам");
    var firstName = textInput("", "text", "Владимир");
    var lastName = textInput("", "text", "Алешков");
    var birth = textInput("", "text", "дд.мм.гггг или дд.мм");
    var isAdmin = document.createElement("input");
    isAdmin.type = "checkbox";

    var row = document.createElement("div");
    row.className = "grid2";
    row.appendChild(field("Логин", username));
    row.appendChild(field("Пароль", withEye(password)));
    panel.appendChild(row);

    // Логин — это то, чем входят. Имя и фамилия — то, как человека зовут:
    // в списке учёток так понятнее, чем «vovten».
    var rowWho = document.createElement("div");
    rowWho.className = "grid2";
    rowWho.appendChild(field("Имя", firstName));
    rowWho.appendChild(field("Фамилия", lastName));
    panel.appendChild(rowWho);

    var rowBirth = document.createElement("div");
    rowBirth.className = "formrow";
    rowBirth.appendChild(field("Дата рождения", birth));
    panel.appendChild(rowBirth);

    var admWrap = document.createElement("label");
    admWrap.className = "check";
    admWrap.style.margin = "14px 0";
    admWrap.appendChild(isAdmin);
    var admText = document.createElement("span");
    admText.textContent = "Администратор (видит все фото и может менять доступы)";
    admWrap.appendChild(admText);
    panel.appendChild(admWrap);

    var phCreate = document.createElement("input");
    phCreate.type = "checkbox";
    var phCreateLabel = document.createElement("label");
    phCreateLabel.className = "check";
    phCreateLabel.style.margin = "0 0 14px";
    phCreateLabel.appendChild(phCreate);
    var phCreateSpan = document.createElement("span");
    phCreateSpan.textContent = "Разрешить загрузку фото и видео с телефона";
    phCreateLabel.appendChild(phCreateSpan);
    panel.appendChild(phCreateLabel);

    var hint = document.createElement("p");
    hint.className = "panel__hint";
    hint.textContent = "Пароль можно не придумывать: если оставить поле пустым, "
      + "сервер сгенерирует временный и покажет его один раз. При первом входе "
      + "человек обязан сменить его на свой.";
    panel.appendChild(hint);

    var actions = document.createElement("div");
    actions.className = "formrow";
    var save = document.createElement("button");
    save.className = "btn btn--primary";
    save.type = "button";
    save.textContent = "Создать";
    var cancel = document.createElement("button");
    cancel.className = "btn";
    cancel.type = "button";
    cancel.textContent = "Отмена";
    cancel.addEventListener("click", function () {
      state.creating = false;
      render();
    });
    save.addEventListener("click", function () {
      save.disabled = true;
      post("/api/admin/users", {
        action: "create",
        username: username.value.trim(),
        password: password.value,
        is_admin: isAdmin.checked,
        first_name: firstName.value.trim(),
        last_name: lastName.value.trim(),
        birth: birth.value.trim(),
        phone_upload: phCreate.checked
      }).then(function (d) {
        state.users = d.users || state.users;
        state.creating = false;
        var created = null;
        state.users.forEach(function (x) {
          if (x.username.toLowerCase() === username.value.trim().toLowerCase()) { created = x; }
        });
        if (created) {
          state.selected = created.id;
          state.checked = {};
          state.deny = {};
          state.tree = {};
          state.open = {};
          loadTree("");
          openTicked();
        }
        if (d.created_password) {
          state.notice = {
            kind: "ok",
            copy: d.created_password,
            text: "Пользователь " + d.users.filter(function (x) {
              return x.id === state.selected;
            }).map(function (x) { return x.username; }).join("")
              + " создан. Временный пароль: " + d.created_password
              + ". Передайте его человеку — при первом входе он сменит его сам."
          };
          render();
        } else {
          toast("Пользователь создан");
        }
      }).catch(function (e) {
        save.disabled = false;
        toast(e.message, "err");
      });
    });
    actions.appendChild(save);
    actions.appendChild(cancel);
    panel.appendChild(actions);

    el.editor.appendChild(panel);
  }

  function renderEdit(u) {
    // Две вкладки: «Общие» (логин, пароль, доступы) и «Родные и близкие»
    // (только сопоставление людей и ролей). Всё, что про кластеры и имена,
    // живёт во второй — чтобы общие настройки не тонули в списке родни.
    var genBox = document.createElement("div");
    genBox.className = "utabbox";
    var kinBox = document.createElement("div");
    kinBox.className = "utabbox";

    /* --- смена пароля --- */
    var pwdPanel = document.createElement("div");
    pwdPanel.className = "panel";
    pwdPanel.innerHTML = "<h2 class=\"panel__title\">" + esc(userTitle(u)) + "</h2>";

    // Логин: по нему входят, поэтому он правится отдельной кнопкой —
    // автопояск по буквам сломал бы вход и заставлял сервер ругаться на дубли.
    var loginInp = textInput(u.username, "text", "логин");
    var loginSave = document.createElement("button");
    loginSave.className = "btn";
    loginSave.type = "button";
    loginSave.textContent = "Изменить логин";
    loginSave.disabled = true;
    loginInp.addEventListener("input", function () {
      var want = loginInp.value.trim();
      loginSave.disabled = !want || want === u.username;
    });
    // Подтверждение своё, локальное: у админки нет общего диалога, а
    // молчаливая смена входа — ровно то, что человек не заметит.
    var loginAsk = document.createElement("div");
    loginAsk.className = "panel__hint";
    loginAsk.style.display = "none";
    var loginAskYes = document.createElement("button");
    loginAskYes.className = "btn btn--primary";
    loginAskYes.type = "button";
    loginAskYes.textContent = "Да, сменить";
    var loginAskNo = document.createElement("button");
    loginAskNo.className = "btn";
    loginAskNo.type = "button";
    loginAskNo.textContent = "Отмена";
    var loginAskRow = document.createElement("div");
    loginAskRow.className = "formrow";
    loginAskRow.style.display = "none";
    loginAskRow.appendChild(loginAskYes);
    loginAskRow.appendChild(loginAskNo);

    function hideAsk() {
      loginAsk.style.display = "none";
      loginAskRow.style.display = "none";
    }
    loginSave.addEventListener("click", function () {
      var want = loginInp.value.trim();
      if (!want || want === u.username) { return; }
      loginAsk.textContent = "Входить нужно будет по «" + want + "»."
        + " Старый «" + u.username + "» работать перестанет."
        + " Пароль и фото остаются на месте.";
      loginAsk.style.display = "";
      loginAskRow.style.display = "";
      loginAskYes.disabled = false;
    });
    loginAskNo.addEventListener("click", hideAsk);
    loginAskYes.addEventListener("click", function () {
      var want = loginInp.value.trim();
      if (!want || want === u.username) { hideAsk(); return; }
      loginAskYes.disabled = true;
      post("/api/admin/users", {
        action: "update", id: u.id, username: want
      }).then(function (d) {
        hideAsk();
        state.users = d.users || state.users;
        (d.users || []).forEach(function (x) {
          if (x.id === u.id) { state.selected = x.id; }
        });
        render();
        savedFlash("логин изменён");
      }).catch(function (e) {
        loginAskYes.disabled = false;
        toast(e.message, "err");
      });
    });
    var loginField = document.createElement("label");
    loginField.className = "field";
    var loginCap = document.createElement("span");
    loginCap.className = "field__label";
    loginCap.textContent = "Логин";
    loginField.appendChild(loginCap);
    loginField.appendChild(loginInp);
    pwdPanel.appendChild(loginField);
    var loginActions = document.createElement("div");
    loginActions.className = "formrow";
    loginActions.appendChild(loginSave);
    pwdPanel.appendChild(loginActions);
    pwdPanel.appendChild(loginAsk);
    pwdPanel.appendChild(loginAskRow);

    var meta = document.createElement("p");
    meta.className = "panel__hint";
    meta.textContent = "Создан: " + new Date(u.created_at * 1000).toLocaleDateString("ru-RU");
    pwdPanel.appendChild(meta);

    // Имя, фамилия и дата рождения уходят одной посылкой, но не на каждую букву:
    // правка копится, пока поле в фокусе, и сохраняется, когда фокус уходит
    // (или по Enter). Так человек дописывает имя спокойно, без десятка запросов.
    var firstName = textInput(u.first_name || "", "text", "Владимир");
    var lastName = textInput(u.last_name || "", "text", "Алешков");
    // Год впереди видеть непривычно: русский интерфейс пишет день первым.
    var birth = textInput(birthRu(u.birth), "text", "дд.мм.гггг или дд.мм");
    var whoDirty = false;
    function saveWho() {
      post("/api/admin/users", {
        action: "update", id: u.id,
        first_name: firstName.value.trim(),
        last_name: lastName.value.trim(),
        birth: birth.value.trim()
      }).then(function (d) {
        state.users = d.users || state.users;
        (d.users || []).forEach(function (nu) {
          if (nu.id === u.id) {
            u.first_name = nu.first_name;
            u.last_name = nu.last_name;
            u.birth = nu.birth;
            u.full_name = nu.full_name;
          }
        });
        savedFlash("сохранено");
      }).catch(function (e) { toast(e.message, "err"); });
    }
    // Правка уходит на сервер только когда поле отпустили: недописанное имя
    // больше не сохраняется само посреди набора.
    function flushWho() {
      if (!whoDirty) { return; }
      // Пользователя могли уже удалить, пока правка висела в поле.
      if (!findUser(u.id)) { whoDirty = false; return; }
      whoDirty = false;
      saveWho();
    }
    // Уход со вкладки или закрытие окна: blur у поля в этом случае не всегда
    // успевает, поэтому подстраховываемся.
    flushWhoPending = flushWho;
    [firstName, lastName, birth].forEach(function (inp) {
      inp.addEventListener("input", function () { whoDirty = true; });
      inp.addEventListener("change", flushWho);
      inp.addEventListener("blur", flushWho);
      inp.addEventListener("keydown", function (e) {
        if (e.key === "Enter") { inp.blur(); }
      });
    });
    var rowWho = document.createElement("div");
    rowWho.className = "grid3";
    rowWho.appendChild(field("Имя", firstName));
    rowWho.appendChild(field("Фамилия", lastName));
    rowWho.appendChild(field("Дата рождения", birth));
    pwdPanel.appendChild(rowWho);

    var newPwd = textInput("", "password", "оставьте пустым, чтобы не менять");
    var rowPwd = document.createElement("div");
    rowPwd.className = "formrow";
    rowPwd.appendChild(field("Новый пароль", withEye(newPwd)));

    var savePwd = document.createElement("button");
    savePwd.className = "btn";
    savePwd.type = "button";
    savePwd.textContent = "Сменить пароль";
    savePwd.addEventListener("click", function () {
      if (!newPwd.value) { toast("Введите пароль", "err"); return; }
      post("/api/admin/users", {
        action: "update", id: u.id, password: newPwd.value
      }).then(function () {
        newPwd.value = "";
        toast("Пароль изменён, все сессии сброшены");
      }).catch(function (e) { toast(e.message, "err"); });
    });
    rowPwd.appendChild(savePwd);
    pwdPanel.appendChild(rowPwd);

    var sep1 = document.createElement("div");
    sep1.className = "sep";
    pwdPanel.appendChild(sep1);

    /* --- флаги --- */
    var flags = document.createElement("div");
    flags.className = "formrow";

    var admBox = document.createElement("input");
    admBox.type = "checkbox";
    admBox.checked = u.is_admin;
    var admLabel = document.createElement("label");
    admLabel.className = "check";
    admLabel.appendChild(admBox);
    var admSpan = document.createElement("span");
    admSpan.textContent = "Администратор";
    admLabel.appendChild(admSpan);
    flags.appendChild(admLabel);

    var disBox = document.createElement("input");
    disBox.type = "checkbox";
    disBox.checked = u.disabled;
    var disLabel = document.createElement("label");
    disLabel.className = "check";
    disLabel.appendChild(disBox);
    var disSpan = document.createElement("span");
    disSpan.textContent = "Заблокирован";
    disLabel.appendChild(disSpan);
    flags.appendChild(disLabel);

    // «Только альбомы» — жёсткий режим: в ленте и поиске человек видит лишь то,
    // что лежит в выданных ему альбомах. Себе включить нельзя (сервер откажет).
    var albBox = document.createElement("input");
    albBox.type = "checkbox";
    albBox.checked = !!u.albums_only;
    albBox.disabled = !!u.is_admin;
    var albLabel = document.createElement("label");
    albLabel.className = "check";
    albLabel.appendChild(albBox);
    var albSpan = document.createElement("span");
    albSpan.textContent = "Только альбомы";
    albLabel.appendChild(albSpan);
    if (u.is_admin) { albLabel.title = "Администратор видит всё"; }
    flags.appendChild(albLabel);

    // Личные права на медиа: админских настроек не дают, только глазик и
    // корзину в просмотре. Админу галочки не нужны — он и так всё может.
    function mediaCheck(text, on, dis) {
      var box = document.createElement("input");
      box.type = "checkbox";
      box.checked = !!on;
      box.disabled = !!dis;
      var lab = document.createElement("label");
      lab.className = "check";
      lab.appendChild(box);
      var sp = document.createElement("span");
      sp.textContent = text;
      lab.appendChild(sp);
      flags.appendChild(lab);
      return box;
    }
    var hidBox = mediaCheck("Может скрывать фото", u.can_hide, u.is_admin);
    var delBox = mediaCheck("Может удалять фото", u.can_delete, u.is_admin);

    var saveFlags = document.createElement("button");
    saveFlags.className = "btn";
    saveFlags.type = "button";
    saveFlags.textContent = "Сохранить флаги";
    saveFlags.addEventListener("click", function () {
      post("/api/admin/users", {
        action: "update", id: u.id,
        is_admin: admBox.checked, disabled: disBox.checked,
        albums_only: albBox.checked,
        can_hide: hidBox.checked, can_delete: delBox.checked
      }).then(function (d) {
        state.users = d.users || state.users;
        (d.users || []).forEach(function (nu) {
          if (nu.id === u.id) {
            u.can_hide = nu.can_hide;
            u.can_delete = nu.can_delete;
          }
        });
        savedFlash("сохранено");
      }).catch(function (e) { toast(e.message, "err"); });
    });
    flags.appendChild(saveFlags);
    pwdPanel.appendChild(flags);

    /* --- фото и видео с телефона --- */
    // Разрешение выдаёт админ: без галочки ручки /api/upload/* отвечают 403.
    // Квота в гигабайтах, 0 — «как у всех» (сейчас 20 ГБ).
    var phRow = document.createElement("div");
    phRow.className = "formrow";

    var phBox = document.createElement("input");
    phBox.type = "checkbox";
    phBox.checked = !!u.phone_upload;
    var phLabel = document.createElement("label");
    phLabel.className = "check";
    phLabel.appendChild(phBox);
    var phSpan = document.createElement("span");
    phSpan.textContent = "Загружать фото и видео с телефона";
    phLabel.appendChild(phSpan);
    phRow.appendChild(phLabel);

    var phQuota = textInput(u.phone_quota ? String(Math.round(u.phone_quota / GB)) : "0",
      "number", "0 — 20 ГБ");
    phQuota.style.maxWidth = "120px";
    phRow.appendChild(field("Квота, ГБ", phQuota));

    var savePh = document.createElement("button");
    savePh.className = "btn";
    savePh.type = "button";
    savePh.textContent = "Сохранить загрузку";
    savePh.addEventListener("click", function () {
      var gb = parseInt(phQuota.value, 10);
      if (isNaN(gb) || gb < 0) { gb = 0; }
      post("/api/admin/users", {
        action: "update", id: u.id,
        phone_upload: phBox.checked,
        phone_quota: gb * GB
      }).then(function (d) {
        state.users = d.users || state.users;
        (d.users || []).forEach(function (nu) {
          if (nu.id === u.id) {
            u.phone_upload = nu.phone_upload;
            u.phone_quota = nu.phone_quota;
          }
        });
        savedFlash("сохранено");
        loadPhoneState();
      }).catch(function (e) { toast(e.message, "err"); });
    });
    phRow.appendChild(savePh);
    pwdPanel.appendChild(phRow);

    // Полоска занятого места на сервере — та же, что на экране выгрузки
    // в мобилке: видно, сколько осталось и не пора ли поднять квоту.
    var phBar = document.createElement("div");
    phBar.className = "usebar";
    var phBarFill = document.createElement("div");
    phBarFill.className = "usebar__fill";
    phBar.appendChild(phBarFill);
    pwdPanel.appendChild(phBar);

    var phInfo = document.createElement("p");
    phInfo.className = "panel__hint";
    phInfo.textContent = "…";
    pwdPanel.appendChild(phInfo);

    function loadPhoneState() {
      api("/api/admin/upload/state?user_id=" + u.id).then(function (st) {
        var frac = st.quota > 0 ? Math.min(1, st.used / st.quota) : 0;
        phBarFill.style.width = (frac * 100).toFixed(1) + "%";
        phBarFill.className = "usebar__fill"
          + (frac >= 0.95 ? " usebar__fill--bad" : (frac >= 0.85 ? " usebar__fill--warn" : ""));
        phInfo.textContent = "Занято " + humanSize(st.used) + " из " + humanSize(st.quota)
          + " · " + Math.round(frac * 100) + "% · свободно " + humanSize(Math.max(0, st.quota - st.used))
          + " · файлов " + st.files + " · папка " + (st.folder || "—");
      }).catch(function () { phInfo.textContent = "Занято: нет данных"; });
    }
    loadPhoneState();

    /* --- запуск поиска: персонально для пользователя --- */
    var smRow = document.createElement("div");
    smRow.className = "formrow";
    var smLabel = document.createElement("span");
    smLabel.className = "field__label";
    smLabel.textContent = "Запуск поиска";
    smRow.appendChild(smLabel);

    var modeAuto = document.createElement("input");
    modeAuto.type = "radio"; modeAuto.name = "smode" + u.id;
    modeAuto.value = "auto";
    modeAuto.checked = (u.search_mode || "auto") !== "button";
    var modeAutoL = document.createElement("label");
    modeAutoL.className = "check";
    modeAutoL.appendChild(modeAuto);
    var s1 = document.createElement("span");
    s1.textContent = "Сам по паузе";
    modeAutoL.appendChild(s1);
    smRow.appendChild(modeAutoL);

    var modeBtn = document.createElement("input");
    modeBtn.type = "radio"; modeBtn.name = "smode" + u.id;
    modeBtn.value = "button";
    modeBtn.checked = (u.search_mode || "auto") === "button";
    var modeBtnL = document.createElement("label");
    modeBtnL.className = "check";
    modeBtnL.appendChild(modeBtn);
    var s2 = document.createElement("span");
    s2.textContent = "Только по кнопке 🔍";
    modeBtnL.appendChild(s2);
    smRow.appendChild(modeBtnL);

    var saveMode = document.createElement("button");
    saveMode.className = "btn";
    saveMode.type = "button";
    saveMode.textContent = "Сохранить поиск";
    saveMode.addEventListener("click", function () {
      post("/api/admin/users", {
        action: "update", id: u.id,
        search_mode: modeBtn.checked ? "button" : "auto"
      }).then(function (d) {
        state.users = d.users || state.users;
        savedFlash("сохранено");
      }).catch(function (e) { toast(e.message, "err"); });
    });
    smRow.appendChild(saveMode);
    pwdPanel.appendChild(smRow);

    var sep2 = document.createElement("div");
    sep2.className = "sep";
    pwdPanel.appendChild(sep2);

    /* --- опасные действия: отдельным блоком, иначе кнопки читаются как поля --- */
    var danger = document.createElement("div");
    danger.className = "formrow dangerrow";

    var kill = document.createElement("button");
    kill.className = "btn";
    kill.type = "button";
    kill.textContent = "Выйти на всех устройствах";
    kill.addEventListener("click", function () {
      post("/api/admin/users", { action: "logout_all", id: u.id })
        .then(function () { toast("Сессии завершены"); })
        .catch(function (e) { toast(e.message, "err"); });
    });
    danger.appendChild(kill);

    var del = document.createElement("button");
    del.className = "btn";
    del.type = "button";
    del.textContent = "Удалить пользователя";
    del.style.color = "#ff9d96";
    del.addEventListener("click", function () {
      if (!confirm("Удалить " + u.username + "? Действие необратимо.")) { return; }
      post("/api/admin/users", { action: "delete", id: u.id })
        .then(function (d) {
          state.users = d.users || [];
          state.selected = null;
          toast("Пользователь удалён");
        }).catch(function (e) { toast(e.message, "err"); });
    });
    danger.appendChild(del);
    pwdPanel.appendChild(danger);

    genBox.appendChild(pwdPanel);

    /* --- каталоги --- */
    var rootsPanel = document.createElement("div");
    rootsPanel.className = "panel";
    rootsPanel.innerHTML =
      "<h2 class=\"panel__title\">Доступные каталоги</h2>" +
      "<p class=\"panel__hint\">Отметьте папки, которые видит " + esc(u.username) + "." +
      (u.is_admin ? " Администратор видит всё независимо от галочек." : "") + "</p>";

    var toolrow = document.createElement("div");
    toolrow.className = "roottree__tools";

    var btnAll = document.createElement("button");
    btnAll.type = "button";
    btnAll.className = "btn btn--small";
    btnAll.id = "roots-all";
    btnAll.textContent = "✓ Выбрать всё";
    btnAll.title = "Отметить все корневые каталоги — доступ ко всем фото";

    var btnNone = document.createElement("button");
    btnNone.type = "button";
    btnNone.className = "btn btn--small";
    btnNone.id = "roots-none";
    btnNone.textContent = "✕ Снять всё";

    var counter = document.createElement("span");
    counter.className = "roottree__count";
    counter.id = "roots-count";

    toolrow.appendChild(btnAll);
    toolrow.appendChild(btnNone);
    toolrow.appendChild(counter);
    rootsPanel.appendChild(toolrow);

    var tree = document.createElement("div");
    tree.className = "roottree";
    tree.id = "roottree";
    rootsPanel.appendChild(tree);

    if (u && u.is_admin) {
      btnAll.disabled = true;
      btnNone.disabled = true;
    }

    btnAll.addEventListener("click", function () {
      state.checked = {};
      state.deny = {};
      var bases = state.allRoots.length ? state.allRoots : [""];
      bases.forEach(function (p) { state.checked[p] = true; });
      renderTree();
      updateCount();
    });

    btnNone.addEventListener("click", function () {
      state.checked = {};
      state.deny = {};
      renderTree();
      updateCount();
    });

    var actions2 = document.createElement("div");
    actions2.className = "formrow";
    actions2.style.marginTop = "14px";
    var saveRoots = document.createElement("button");
    saveRoots.className = "btn btn--primary";
    saveRoots.type = "button";
    saveRoots.textContent = "Сохранить доступы";
    saveRoots.addEventListener("click", function () {
      var checked = selectedRoots();
      /* оставить только верхние: потомки уже покрыты родителем */
      var roots = checked.filter(function (p) {
        return !checked.some(function (q) {
          return q !== p && p.indexOf(q + "/") === 0;
        });
      });
      /* вычеркивания: только внутри выданного и только верхние */
      var den = Object.keys(state.deny).filter(function (p) {
        var inside = roots.some(function (q) { return p.indexOf(q + "/") === 0; });
        if (!inside) { return false; }
        return !Object.keys(state.deny).some(function (q) {
          return q !== p && p.indexOf(q + "/") === 0;
        });
      });
      post("/api/admin/users", { action: "update", id: u.id, roots: roots, deny: den })
        .then(function (d) {
          state.users = d.users || state.users;
          savedFlash(den.length ? "сохранено · исключено папок: " + den.length
                           : "сохранено");
        }).catch(function (e) { toast(e.message, "err"); });
    });
    actions2.appendChild(saveRoots);
    rootsPanel.appendChild(actions2);

    genBox.appendChild(rootsPanel);

    /* --- родня: «мама» и «папа» у каждого пользователя свои --- */
    // Термин — не подпись лица, а роль относительно того, кто смотрит.
    // Поэтому хранится в связке «пользователь + слово → человек».
    var kinPanel = document.createElement("div");
    kinPanel.className = "panel";

    var kinTitle = document.createElement("h2");
    kinTitle.className = "panel__title";
    kinTitle.textContent = "Родные и друзья";
    kinPanel.appendChild(kinTitle);

    var kinHint = document.createElement("p");
    kinHint.className = "panel__hint";
    kinHint.textContent = "Слева человек, справа — кто он вам. Пишите так, как говорите: папа, мама, тёща, брат, друг. Несколько ролей — через запятую: «брат, друг». У каждого пользователя свой список, поэтому у Вовы «тёща» и у Ксюши «мама» могут быть разными людьми. В поиске работают падежи: «шашлыки с тёщей», «фото мамы», «папина машина».";

    kinPanel.appendChild(kinHint);

    var kinFilter = document.createElement("input");
    kinFilter.className = "input kin__filter";
    kinFilter.type = "text";
    kinFilter.placeholder = "Найти человека по имени";
    kinPanel.appendChild(kinFilter);

    var kinRows = document.createElement("div");
    kinRows.className = "kinrows";
    kinPanel.appendChild(kinRows);

    // cluster_id → термин. Ключ — человек, значение — роль: так заполнять
    // проще (список имён уже есть, надо только вписать слово напротив).
    // Черновик переживает перерисовку: берём его, если он уже есть, и только
    // при первом открытии наполняем из сервера. Иначе повторная заливка
    // приклеивала бы к уже сохранённому слову то же слово ещё раз.
    var kinRoles = state.kinDraft[u.id];
    if (!kinRoles) {
      kinRoles = {};
      (u.kin || []).forEach(function (k) {
        var prev = kinRoles[k.cluster_id];
        kinRoles[k.cluster_id] = prev ? (prev + ", " + k.term) : k.term;
      });
      state.kinDraft[u.id] = kinRoles;
    }
    // у одного человека может быть несколько ролей — склеиваем их через запятую

    function kinFaces() {
      if (state.faceNames) { return Promise.resolve(state.faceNames); }
      return api("/api/admin/faces?named=yes&limit=2000").then(function (d) {
        state.faceNames = (d.clusters || []).map(function (c) {
          return { id: c.id, name: c.name || ("#" + c.id) };
        });
        return state.faceNames;
      });
    }

    function updateKinCount() {
      var n = Object.keys(kinRoles).length;
      kinCount.textContent = n ? "заполнено: " + n : "пока никого";
    }

    function renderKin() {
      var needle = kinFilter.value.trim().toLowerCase();
      kinRows.textContent = "";
      (state.faceNames || []).forEach(function (f) {
        var role = kinRoles[f.id] || "";
        // при поиске показываем и тех, у кого роль уже есть — чтобы не терять
        if (needle && !role && f.name.toLowerCase().indexOf(needle) < 0) {
          return;
        }
        var row = document.createElement("div");
        row.className = "kinrow" + (role ? " kinrow--on" : "");
        row.setAttribute("data-cid", String(f.id));

        var who = document.createElement("span");
        who.className = "kinrow__name";
        who.textContent = f.name;
        row.appendChild(who);

        var term = document.createElement("input");
        term.className = "kinrow__term";
        term.type = "text";
        term.placeholder = "папа, мама, тёща…";
        term.value = role;
        term.setAttribute("list", "kinterms");
        term.addEventListener("input", function () {
          var v = term.value.trim();
          if (v) { kinRoles[f.id] = v; } else { delete kinRoles[f.id]; }
          row.classList.toggle("kinrow--on", !!v);
          updateKinCount();
          scheduleKin();
        });
        // ушли из поля — сохраняем, не дожидаясь паузы
        term.addEventListener("change", function () { pushKin(); });
        row.appendChild(term);

        kinRows.appendChild(row);
      });
      updateKinCount();
    }

    kinFilter.addEventListener("input", renderKin);

    var kinTools = document.createElement("div");
    kinTools.className = "formrow";
    kinTools.style.marginTop = "10px";

    var kinCount = document.createElement("span");
    kinCount.className = "roottree__count";
    kinTools.appendChild(kinCount);

    // Статус пустой до первой правки: подсказка «изменения сохраняются сами»
    // внизу карточки только мешала читать.
    var kinStatus = document.createElement("span");
    kinStatus.className = "roottree__count";
    kinStatus.style.marginLeft = "10px";
    kinTools.appendChild(kinStatus);

    // Сохраняем сами, через 900 мс после последней правки: кнопка тут только мешает.
    var kinTimer = null;
    var kinSaving = false;

    /* Сервер — источник правды: после сохранения переписываем поля из ответа.
       Иначе при перерисовке карточки в поле возвращалось старое слово,
       и выглядело это как «не сохранилось». */
    function kinFromServer(list) {
      Object.keys(kinRoles).forEach(function (k2) { delete kinRoles[k2]; });
      (list || []).forEach(function (k) {
        var id = k.cluster_id;
        kinRoles[id] = kinRoles[id] ? (kinRoles[id] + ", " + k.term) : k.term;
      });
      Array.prototype.forEach.call(document.querySelectorAll(".kinrow"), function (row) {
        var v = kinRoles[row.getAttribute("data-cid")] || "";
        var inp = row.querySelector(".kinrow__term");
        // в поле, где сейчас печатают, не лезем
        if (inp && inp !== document.activeElement && inp.value !== v) { inp.value = v; }
        row.classList.toggle("kinrow--on", !!v);
      });
      updateKinCount();
    }

    function pushKin() {
      if (kinSaving) { scheduleKin(); return; }
      var clean = Object.keys(kinRoles).map(function (cid) {
        return { term: kinRoles[cid], cluster_id: parseInt(cid, 10) };
      });
      kinSaving = true;
      kinStatus.textContent = "сохраняю…";
      post("/api/admin/users", { action: "update", id: u.id, kin: clean })
        .then(function (d) {
          state.users = d.users || state.users;
          (d.users || []).forEach(function (nu) {
            if (nu.id === u.id) { u.kin = nu.kin || []; }
          });
          kinSaving = false;
          kinStatus.textContent = "";
          var mine = null;
          (d.users || []).forEach(function (nu) { if (nu.id === u.id) { mine = nu; } });
          if (mine) {
            u.kin = mine.kin || [];
            kinFromServer(u.kin);
          }
          // Часть слов сервер не принял (человека нет, слово слишком длинное).
          // Молча стирать ввод нельзя — говорим, что именно не легло.
          var lost = d.kin_dropped || [];
          if (lost.length) {
            kinStatus.textContent = "не сохранилось: " + lost.join("; ");
          } else {
            savedFlash("сохранено");
          }
        }).catch(function (e) {
          kinSaving = false;
          kinStatus.textContent = "не сохранилось: " + e.message;
        });
    }

    function scheduleKin() {
      if (kinTimer) { clearTimeout(kinTimer); }
      kinStatus.textContent = "сохраняю…";
      kinTimer = setTimeout(pushKin, 900);
    }

    kinPanel.appendChild(kinTools);

    var kinList = document.createElement("datalist");
    kinList.id = "kinterms";
    ["мама", "папа", "баба", "дед", "брат", "сестра", "сын", "дочь",
     "жена", "муж", "тёща", "тесть", "внук", "внучка"].forEach(function (t) {
      var o = document.createElement("option");
      o.value = t;
      kinList.appendChild(o);
    });
    kinPanel.appendChild(kinList);

    kinFaces().then(renderKin).catch(renderKin);
    kinBox.appendChild(kinPanel);

    /* --- альбомы (виртуальные подборки) --- */
    // Альбомы выдаются тут же, рядом с каталогами: «видит эти папки и эти
    // подборки» — одна мысль в одном месте. Отдельный ключик у каждого
    // альбома в галерее убрали, чтобы не было двух мест для одного действия.
    var albPanel = document.createElement("div");
    albPanel.className = "panel";
    albPanel.innerHTML =
      "<h2 class=\"panel__title\">Доступные альбомы</h2>" +
      "<p class=\"panel__hint\">Отметьте подборки, которые видит " +
      esc(u.username) + "." +
      (u.is_admin ? " Администратор видит все альбомы." :
        " Чтобы человек видел <b>только</b> альбомы, включите флаг" +
        " «Только альбомы» выше.") + "</p>";

    var albList = document.createElement("div");
    albList.className = "albumsacl";
    albPanel.appendChild(albList);
    genBox.appendChild(albPanel);
    loadAlbumGrants(u, albList);

    /* --- переключатель вкладок --- */
    var tabs = document.createElement("div");
    tabs.className = "utabs";
    var tabDefs = [
      { id: "general", label: "Общие" },
      { id: "kin", label: "Родные и близкие" }
    ];
    var tabBtns = {};
    tabDefs.forEach(function (d) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "utabs__btn";
      b.textContent = d.label;
      b.addEventListener("click", function () {
        state.userTab = d.id;
        syncTabs();
      });
      tabs.appendChild(b);
      tabBtns[d.id] = b;
    });
    function syncTabs() {
      var on = state.userTab === "kin" ? "kin" : "general";
      genBox.hidden = on !== "general";
      kinBox.hidden = on !== "kin";
      Object.keys(tabBtns).forEach(function (k) {
        tabBtns[k].classList.toggle("utabs__btn--on", k === on);
      });
    }
    syncTabs();

    el.editor.appendChild(tabs);
    el.editor.appendChild(genBox);
    el.editor.appendChild(kinBox);

    renderTree();
  }

  /* Шапка названия для папки: «Новый год · 2009» → «Новый год»,
     «Санкт-Петербург, 5–11 августа 2022» → «Санкт-Петербург». Пустая строка
     значит «в папку не собирать»: короткие шапки, цифры, названия без букв. */
  function albumGroupKey(title) {
    var t = (title || "").trim();
    if (!t) { return ""; }
    var cut0 = t.split("·")[0].split(",")[0].trim();
    /* «Аня 2» → «Аня»: хвостовой номер — продолжение подборки, а не часть
       имени. Только когда разделителя нет: «Аня 2» → «Аня», а «Год 2020 ·
       весна» остаётся целиком. */
    var cut = cut0 === t ? cut0.replace(/[\s\-–—№#]*\d+$/, "").trim() : cut0;
    if (cut.length < 3 || cut === t) { return ""; }
    /* Цифры в шапке разрешены: «9 мая 2017» и «9 мая 2022» — папка
       «9 мая». Отсекаем только шапки без букв вообще. */
    if (!/[А-Яа-яЁёA-Za-z]/.test(cut)) { return ""; }
    return cut;
}

  /* --------------------------------------------------- доступ к альбомам */
  // Список альбомов берём из /api/valbums: админу он отдаёт заодно и тех,
  // кому доступ уже выдан (user_ids), поэтому одного запроса хватает.
  function loadAlbumGrants(u, box) {
    box.textContent = "Загрузка…";
    api("/api/valbums").then(function (d) {
      box.textContent = "";
      var albums = d.albums || [];
      if (!albums.length) {
        var none = document.createElement("p");
        none.className = "panel__hint";
        none.textContent = "Альбомов пока нет. Создайте их в галерее — кнопка «+» на полке «Альбомы».";
        box.appendChild(none);
        return;
      }

      var rows = [];
      var row = function (a, host) {
        var on = (a.user_ids || []).indexOf(u.id) >= 0;
        var lab = document.createElement("label");
        lab.className = "albumsacl__row";
        var cb = document.createElement("input");
        cb.type = "checkbox";
        // админ видит все альбомы — галочки у всех, но снять их нельзя
        cb.checked = u.is_admin ? true : on;
        cb.disabled = !!u.is_admin;
        var nm = document.createElement("span");
        nm.className = "albumsacl__name";
        nm.textContent = a.title;
        var mt = document.createElement("span");
        mt.className = "albumsacl__meta";
        mt.textContent = (a.shared ? "общий · " : "") + (a.count || 0) + " файлов";
        lab.appendChild(cb);
        lab.appendChild(nm);
        lab.appendChild(mt);
        host.appendChild(lab);
        rows.push({ id: a.id, cb: cb, was: on });
      };

      // Папки по «шапке» названия: «Новый год · 2009» и «Новый год · 2012» —
      // одна папка «Новый год». Ключ — часть названия до «·» или запятой,
      // если такая шапка повторяется у двух и более альбомов. Одиночные
      // («Рыбалка», «Закаты») остаются как есть: прятать в папку нечего.
      var groups = [];
      var seen = {};
      albums.forEach(function (a) {
        var key = albumGroupKey(a.title);
        if (!key) {
          groups.push({ title: "", items: [a] });
          return;
        }
        if (!seen[key]) {
          seen[key] = { title: key, items: [] };
          groups.push(seen[key]);
        }
        seen[key].items.push(a);
      });

      // «Рыбалка» и «Рыбалка · 2»: альбом без хвоста должен уехать в ту же
      // папку, иначе на экране две «Рыбалки» — строка и папка рядом.
      groups = groups.filter(function (g) {
        if (g.items.length === 1 && seen[g.items[0].title]) {
          seen[g.items[0].title].items.unshift(g.items[0]);
          return false;
        }
        return true;
      });

      groups.forEach(function (g) {
        var host = box;
        if (g.items.length > 1) {
          var det = document.createElement("details");
          det.className = "albumsacl__group";
          var sum = document.createElement("summary");
          sum.className = "albumsacl__sum";
          sum.appendChild(document.createTextNode(g.title));
          var cnt = document.createElement("span");
          cnt.className = "albumsacl__cnt";
          cnt.textContent = g.items.length;
          sum.appendChild(cnt);
          det.appendChild(sum);
          // Папку с уже выданным доступом раскрываем сразу: иначе админ
          // видит свёрнутую строку и решает, что галочек нет.
          det.open = !!u.is_admin || g.items.some(function (a) {
            return (a.user_ids || []).indexOf(u.id) >= 0;
          });
          box.appendChild(det);
          host = det;
        }
        g.items.forEach(function (a) { row(a, host); });
      });

      var actions = document.createElement("div");
      actions.className = "formrow";
      actions.style.marginTop = "14px";
      var save = document.createElement("button");
      save.className = "btn btn--primary";
      save.type = "button";
      save.textContent = "Сохранить альбомы";
      save.disabled = !!u.is_admin;
      save.addEventListener("click", function () {
        var todo = rows.filter(function (r) { return r.cb.checked !== r.was; });
        if (!todo.length) {
          toast("Изменений нет");
          return;
        }
        // по одному: два быстрых запроса по одному альбому гоняются за строку
        save.disabled = true;
        var i = 0;
        var step = function () {
          if (i >= todo.length) {
            savedFlash("сохранено");
            loadAlbumGrants(u, box);
            return;
          }
          var r = todo[i++];
          post("/api/valbums/access", { id: r.id, user_id: u.id, on: r.cb.checked })
            .then(step)
            .catch(function (e) {
              save.disabled = false;
              toast(e.message, "err");
            });
        };
        step();
      });
      actions.appendChild(save);
      box.appendChild(actions);
    }).catch(function (e) {
      box.textContent = "";
      var err = document.createElement("p");
      err.className = "panel__hint";
      err.textContent = "Не удалось загрузить альбомы: " + e.message;
      box.appendChild(err);
    });
  }

  /* ---------------------------------------------------------------- tree */
  function loadTree(parent) {
    if (state.tree[parent]) { renderTree(); return; }
    api("/api/admin/tree?parent=" + encodeURIComponent(parent)).then(function (d) {
      state.tree[parent] = d.folders || [];
      state.open[parent] = true;
      renderTree();
    }).catch(function (e) { toast(e.message, "err"); });
  }

  /*
   * Раскрыть ветки, в которых уже стоят галочки. Без этого повторный вход
   * в карточку выглядел как «всё слетело»: отметка лежит внутри свёрнутого
   * родителя, а сверху — пустые корни.
   */
  function openTicked() {
    var paths = selectedRoots().concat(Object.keys(state.deny));
    var need = [];
    paths.forEach(function (p) {
      var parts = p.split("/");
      for (var i = parts.length - 1; i >= 2; i--) {
        var up = parts.slice(0, i).join("/");
        var inside = state.allRoots.indexOf(up) >= 0 || state.allRoots.some(function (r) {
          return up.indexOf(r + "/") === 0;
        });
        if (!inside) { break; }
        if (need.indexOf(up) < 0) { need.push(up); }
      }
    });
    need.sort(function (a, b) { return a.split("/").length - b.split("/").length; });
    var chain = Promise.resolve();
    need.forEach(function (p) {
      chain = chain.then(function () {
        if (state.tree[p] || state.open[p]) { return null; }
        return api("/api/admin/tree?parent=" + encodeURIComponent(p)).then(function (d) {
          state.tree[p] = d.folders || [];
          state.open[p] = true;
        }).catch(function () { return null; });
      });
    });
    chain.then(function () { renderTree(); });
  }

  /* Есть ли под путём отмеченный потомок — тогда родитель рисуется «неполным». */
  function tickedBelow(path) {
    var pre = path + "/";
    return selectedRoots().some(function (p) { return p.indexOf(pre) === 0; });
  }

  /* Путь уже покрыт отмеченным родителем? Возвращает предка или null. */
  function coveredBy(path) {
    var parts = path.split("/");
    for (var i = parts.length - 1; i >= 1; i--) {
      var p = parts.slice(0, i).join("/");
      if (state.checked[p]) { return p; }
    }
    return null;
  }

  /* Путь вычеркнут сам или родителем? Возвращает виновника или null. */
  function deniedBy(path) {
    if (state.deny[path]) { return path; }
    var parts = path.split("/");
    for (var i = parts.length - 1; i >= 1; i--) {
      var p = parts.slice(0, i).join("/");
      if (state.deny[p]) { return p; }
    }
    return null;
  }

  /* Снять вычеркивание с пути и всего, что под ним. */
  function dropDenyInside(path) {
    Object.keys(state.deny).forEach(function (p) {
      if (p === path || p.indexOf(path + "/") === 0) { delete state.deny[p]; }
    });
  }

  function selectedRoots() {
    return Object.keys(state.checked).filter(function (k) { return state.checked[k]; });
  }

  function updateCount() {
    var el2 = document.getElementById("roots-count");
    if (!el2) { return; }
    var n = selectedRoots().length;
    var ex = Object.keys(state.deny).length;
    var tail = ex ? ", исключено подпапок: " + ex : "";
    if (!n) { el2.textContent = "ничего не выбрано — доступа нет"; }
    else if (n === 1) { el2.textContent = "выбран 1 каталог (со всеми подпапками)" + tail; }
    else { el2.textContent = "выбрано " + n + " каталога (со всеми подпапками)" + tail; }
  }

  function renderTree() {
    var host = document.getElementById("roottree");
    if (!host) { return; }
    host.textContent = "";

    var u = findUser(state.selected);
    var disabled = u && u.is_admin;

    function node(path, level) {
      var row = document.createElement("div");
      row.className = "rootline rootline--lvl" + Math.min(level, 3);

      var isOpen = !!state.open[path];
      var toggle = document.createElement("span");
      toggle.className = "roottree__toggle";
      toggle.textContent = isOpen ? "▾" : "▸";
      toggle.addEventListener("click", function () {
        if (isOpen) { state.open[path] = false; renderTree(); }
        else { loadTree(path); }
      });
      row.appendChild(toggle);

      var box = document.createElement("input");
      box.type = "checkbox";
      // Отметка родителя распространяется вниз, но потомки остаются
      // активными галочками: любую подпапку можно вычеркнуть поштучно.
      var cov = coveredBy(path);
      var den = deniedBy(path);
      // админ видит все каталоги — у него всё отмечено, менять нечего
      box.checked = disabled ? true : ((!!state.checked[path] || !!cov) && !den);
      box.disabled = !!disabled;
      if (den) {
        box.title = "вычеркнуто вместе с " + den;
        row.className += " rootline--deny";
      } else if (cov) {
        box.title = "входит в выбранный каталог " + cov;
      }
      // Внутри свёрнутой ветки есть отметки — рисуем «неполную» галочку,
      // иначе корень выглядит пустым и кажется, что доступа нет.
      if (!disabled && !box.checked && tickedBelow(path)) {
        box.indeterminate = true;
        box.title = "внутри есть отмеченные папки";
      }
      box.addEventListener("change", function () {
        if (box.checked) {
          // включаем: снимаем вычеркивание с себя и со всех потомков
          delete state.deny[path];
          dropDenyInside(path);
          if (!coveredBy(path)) { state.checked[path] = true; }
        } else if (state.checked[path]) {
          // была своя отметка — снимаем её (потомки станут недоступны)
          delete state.checked[path];
        } else if (coveredBy(path)) {
          // включено родителем — вычёркиваем именно эту папку
          state.deny[path] = true;
        }
        updateCount();
        renderTree();
      });
      row.appendChild(box);

      var name = document.createElement("span");
      name.className = "rootline__name";
      name.textContent = path.split("/").pop() || path;
      name.title = path;
      row.appendChild(name);

      if (level <= 1) {
        var code = document.createElement("code");
        code.textContent = path;
        row.appendChild(code);
      }
      host.appendChild(row);

      if (isOpen && state.tree[path]) {
        state.tree[path].forEach(function (child) { node(child, level + 1); });
      }
    }

    var parents = Object.keys(state.tree);
    if (!parents.length) {
      var loading = document.createElement("div");
      loading.className = "notice";
      loading.textContent = "Загрузка…";
      host.appendChild(loading);
      return;
    }
    (state.tree[""] || []).forEach(function (p) { node(p, 1); });
    updateCount();
  }
})();
