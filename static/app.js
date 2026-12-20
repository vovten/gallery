(function () {
  "use strict";

  var el = {
    grid: document.getElementById("grid"),
    folders: document.getElementById("folders"),
    folderbar: document.getElementById("folderbar"),
    crumbs: document.getElementById("crumbs"),
    timeline: document.getElementById("timeline"),
    months: document.getElementById("months"),
    status: document.getElementById("status"),
    search: document.getElementById("search"),
    searchForm: document.getElementById("searchForm"),
    searchGo: document.getElementById("searchGo"),
    prefs: document.getElementById("prefs"),
    prefsDlg: document.getElementById("prefsDlg"),
    prefsClose: document.getElementById("prefsClose"),
    prefsAuto: document.getElementById("prefsAuto"),
    prefsButton: document.getElementById("prefsButton"),
    prefsHint: document.getElementById("prefsHint"),
    prefsSave: document.getElementById("prefsSave"),
    modeToggle: document.getElementById("modeToggle"),
    sort: document.getElementById("sort"),
    rescan: document.getElementById("rescan"),
    more: document.getElementById("more"),
    scanbar: document.getElementById("scanbar"),
    scanText: document.getElementById("scanText"),
    scanFill: document.getElementById("scanFill"),
    lightbox: document.getElementById("lightbox"),
    lbImg: document.getElementById("lbImg"),
    lbMeta: document.getElementById("lbMeta"),
    lbName: document.getElementById("lbName"),
    lbClose: document.getElementById("lbClose"),
    lbPrev: document.getElementById("lbPrev"),
    lbNext: document.getElementById("lbNext"),
    lbShare: document.getElementById("lbShare"),
    share: document.getElementById("share"),
    shareCard: document.querySelector(".share__card"),
    shareClose: document.getElementById("shareClose"),
    shareTitle: document.getElementById("shareTitle"),
    shareThumb: document.getElementById("shareThumb"),
    shareUrl: document.getElementById("shareUrl"),
    shareCopy: document.getElementById("shareCopy"),
    shareHint: document.getElementById("shareHint"),
    shareTargets: document.getElementById("shareTargets"),
    shareNative: document.getElementById("shareNative"),
    whoami: document.getElementById("whoami"),
    adminlink: document.getElementById("adminlink"),
    logout: document.getElementById("logout"),
    foldersToggle: document.getElementById("foldersToggle")
  };

  var state = {
    dir: "",
    q: "",
    sort: "taken_desc",
    year: "",
    month: "",
    offset: 0,
    limit: 120,
    total: 0,
    items: [],
    loading: false,
    pendingReset: null,
    timeline: null,
    // Режим поиска: "sem" — по содержанию, "name" — по части имени файла.
    // Смысловой требует живого сервиса; именной работает всегда.
    mode: "sem",
    searchReady: false,   // сервис смыслового поиска доступен
    searchMode: "auto"    // персональная настройка: auto | button
  };

  var MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];

  var scanTimer = null;

  /* ------------------------------------------------------ сворачивание папок */
  var FOLDERS_KEY = "gallery.folders";

  function setFoldersCollapsed(collapsed, remember) {
    document.body.classList.toggle("folders-collapsed", collapsed);
    if (el.foldersToggle) {
      el.foldersToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
      el.foldersToggle.title = collapsed ? "Показать папки (Ctrl+B)" : "Скрыть папки (Ctrl+B)";
    }
    if (remember) {
      try { localStorage.setItem(FOLDERS_KEY, collapsed ? "1" : "0"); } catch (e) {}
    }
  }

  function toggleFolders() {
    setFoldersCollapsed(!document.body.classList.contains("folders-collapsed"), true);
  }

  function initFoldersBar() {
    var saved = null;
    try { saved = localStorage.getItem(FOLDERS_KEY); } catch (e) {}
    // по умолчанию папки скрыты: строка появляется только по кнопке 📁
    setFoldersCollapsed(saved !== "0", false);

    if (el.foldersToggle) {
      el.foldersToggle.addEventListener("click", toggleFolders);
    }

    document.addEventListener("keydown", function (e) {
      if (e.key === "b" && (e.ctrlKey || e.metaKey) && !e.altKey) {
        e.preventDefault();
        toggleFolders();
      }
    });
  }

  function api(url) {
    return fetch(url, { credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (r) {
        if (r.status === 401) {
          location.href = "/login?next=" + encodeURIComponent(location.pathname + location.hash);
          throw new Error("unauthorized");
        }
        if (!r.ok) { throw new Error("HTTP " + r.status); }
        return r.json();
      });
  }

  function fmtSize(bytes) {
    var units = ["Б", "КБ", "МБ", "ГБ"];
    var i = 0;
    while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i++; }
    return bytes.toFixed(i === 0 ? 0 : 1) + " " + units[i];
  }

  function fmtDate(ts) {
    var d = new Date(ts * 1000);
    return d.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" });
  }

  // Подробная, но короткая дата для лайтбокса: «20 декабря 2026, 18:40».
  function fmtWhen(ts) {
    var d = new Date(ts * 1000);
    var day = d.toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });
    // ru-RU добавляет «г.» после года — в короткой подписи оно лишнее
    day = day.replace(/\s*г\.$/, "");
    var hh = String(d.getHours()).padStart(2, "0");
    var mm = String(d.getMinutes()).padStart(2, "0");
    return day + ", " + hh + ":" + mm;
  }

  /* ------------------------------------------------------------- folders */
  function renderFolders(data) {
    el.folders.textContent = "";
    if (state.dir) {
      el.folders.appendChild(makeFolder({
        name: "← Наверх",
        path: parentOf(state.dir),
        count: "",
        up: true
      }));
      el.folders.appendChild(makeFolder({
        name: "Вся папка (рекурсивно)",
        path: state.dir,
        count: "",
        self: true
      }));
    }
    (data.folders || []).forEach(function (f) {
      el.folders.appendChild(makeFolder({
        name: f.name,
        path: f.path,
        count: f.count
      }));
    });
    if (!el.folders.children.length) {
      var empty = document.createElement("div");
      empty.className = "folder";
      empty.style.color = "var(--muted)";
      empty.style.cursor = "default";
      empty.textContent = "Нет папок с фото";
      el.folders.appendChild(empty);
    }
  }

  function parentOf(path) {
    var idx = path.lastIndexOf("/");
    return idx > 0 ? path.slice(0, idx) : "";
  }

  function makeFolder(opt) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "folder" + (opt.up ? " folder--up" : "") +
      (opt.self ? " folder--active" : "");
    var icon = document.createElement("span");
    icon.className = "folder__icon";
    icon.textContent = opt.up ? "↰" : "📁";
    var name = document.createElement("span");
    name.className = "folder__name";
    name.textContent = opt.name;
    name.title = opt.path || opt.name;
    b.appendChild(icon);
    b.appendChild(name);
    if (opt.count !== "" && opt.count !== undefined) {
      var c = document.createElement("span");
      c.className = "folder__count";
      c.textContent = opt.count;
      b.appendChild(c);
    }
    b.addEventListener("click", function () {
      state.dir = opt.path || "";
      state.year = "";
      state.month = "";
      refreshAll();
    });
    return b;
  }

  function loadFolders() {
    var url = "/api/folders";
    if (state.dir) { url += "?parent=" + encodeURIComponent(state.dir); }
    api(url).then(renderFolders).catch(function () {});
  }

  /* -------------------------------------------------------------- crumbs */
  function renderCrumbs() {
    el.crumbs.textContent = "";
    var root = document.createElement("button");
    root.type = "button";
    root.textContent = "Все фото";
    root.addEventListener("click", function () {
      state.dir = "";
      refreshAll();
    });
    el.crumbs.appendChild(root);

    if (state.dir) {
      var parts = state.dir.split("/").filter(Boolean);
      var acc = "";
      parts.forEach(function (p) {
        acc += "/" + p;
        var sep = document.createElement("span");
        sep.textContent = "›";
        el.crumbs.appendChild(sep);
        var btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = p;
        var target = acc;
        btn.addEventListener("click", function () {
          state.dir = target;
          refreshAll();
        });
        el.crumbs.appendChild(btn);
      });
    }

    if (state.year) {
      var sepY = document.createElement("span");
      sepY.textContent = "·";
      el.crumbs.appendChild(sepY);
      var yBtn = document.createElement("button");
      yBtn.type = "button";
      yBtn.textContent = state.year;
      yBtn.addEventListener("click", function () {
        state.month = "";
        refreshAll();
      });
      el.crumbs.appendChild(yBtn);

      if (state.month) {
        var sepM = document.createElement("span");
        sepM.textContent = "›";
        el.crumbs.appendChild(sepM);
        var mBtn = document.createElement("button");
        mBtn.type = "button";
        mBtn.textContent = MONTHS[parseInt(state.month, 10) - 1];
        mBtn.addEventListener("click", function () {
          state.month = "";
          refreshAll();
        });
        el.crumbs.appendChild(mBtn);
      }
    }
  }

  function fmtNum(n) {
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  }

  /* -------------------------------------------------------------- timeline */
  function loadTimeline() {
    var url = "/api/timeline";
    var qs = [];
    if (state.dir) { qs.push("dir=" + encodeURIComponent(state.dir)); }
    if (state.q) { qs.push("q=" + encodeURIComponent(state.q)); }
    if (qs.length) { url += "?" + qs.join("&"); }
    api(url).then(function (data) {
      state.timeline = data;
      renderTimeline();
      renderMonths();
    }).catch(function () {});
  }

  function currentYear() {
    if (!state.timeline || !state.year) { return null; }
    var y = parseInt(state.year, 10);
    var found = null;
    (state.timeline.years || []).forEach(function (e) {
      if (e.year === y) { found = e; }
    });
    return found;
  }

  function renderTimeline() {
    el.timeline.textContent = "";
    var years = (state.timeline && state.timeline.years) || [];
    if (!years.length) { return; }

    var all = document.createElement("button");
    all.type = "button";
    all.className = "year" + (state.year ? "" : " year--active");
    var allLabel = document.createElement("span");
    allLabel.className = "year__label";
    allLabel.textContent = "Все";
    var allCount = document.createElement("span");
    allCount.className = "year__count";
    allCount.textContent = fmtNum((state.timeline && state.timeline.total) || 0);
    all.appendChild(allLabel);
    all.appendChild(allCount);
    all.addEventListener("click", function () {
      state.year = "";
      state.month = "";
      refreshAll();
    });
    el.timeline.appendChild(all);

    years.forEach(function (e) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "year" + (String(e.year) === state.year ? " year--active" : "");
      var label = document.createElement("span");
      label.className = "year__label";
      label.textContent = e.year;
      var cnt = document.createElement("span");
      cnt.className = "year__count";
      cnt.textContent = fmtNum(e.count);
      b.appendChild(label);
      b.appendChild(cnt);
      b.addEventListener("click", function () {
        if (state.year === String(e.year)) {
          state.year = "";
          state.month = "";
        } else {
          state.year = String(e.year);
          state.month = "";
        }
        refreshAll();
      });
      el.timeline.appendChild(b);
    });
  }

  function renderMonths() {
    el.months.textContent = "";
    var ent = currentYear();
    if (!ent) { return; }

    var allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.className = "month" + (state.month ? "" : " month--active");
    var allName = document.createElement("span");
    allName.className = "month__name";
    allName.textContent = "Весь " + ent.year;
    var allCnt = document.createElement("span");
    allCnt.className = "month__count";
    allCnt.textContent = fmtNum(ent.count);
    allBtn.appendChild(allName);
    allBtn.appendChild(allCnt);
    allBtn.addEventListener("click", function () {
      state.month = "";
      refreshAll();
    });
    el.months.appendChild(allBtn);

    (ent.months || []).forEach(function (m) {
      var b = document.createElement("button");
      b.type = "button";
      b.disabled = m.count === 0;
      b.className = "month" + (String(m.month) === state.month ? " month--active" : "");
      var name = document.createElement("span");
      name.className = "month__name";
      name.textContent = MONTHS[m.month - 1];
      var cnt = document.createElement("span");
      cnt.className = "month__count";
      cnt.textContent = m.count ? fmtNum(m.count) : "—";
      b.appendChild(name);
      b.appendChild(cnt);
      b.addEventListener("click", function () {
        var val = String(m.month);
        state.month = state.month === val ? "" : val;
        refreshAll();
      });
      el.months.appendChild(b);
    });
  }

  function loadPhotos(reset) {
    // Раньше быстрый клик по фильтру (год → месяц) молча терялся:
    // запрос ещё летел, второй клик отбрасывался. Теперь запомним
    // последнюю просьбу и выполним её сразу после текущего ответа.
    if (state.loading) {
      state.pendingReset = state.pendingReset || reset;
      return;
    }
    if (reset) {
      state.offset = 0;
      state.items = [];
      el.grid.textContent = "";
    }
    state.loading = true;
    el.status.textContent = "Загрузка…";

    // Два разных поиска: по содержанию (сервис на хосте) и по части названия
    // (обычный LIKE по локальной базе). Сортировка имеет смысл только
    // во втором случае — в смысловом порядок задаёт косинус.
    var useSem = state.mode === "sem" && !!state.q;
    var url;
    if (useSem) {
      url = "/api/search?limit=" + state.limit +
        "&offset=" + state.offset +
        "&q=" + encodeURIComponent(state.q);
    } else {
      url = "/api/photos?limit=" + state.limit +
        "&offset=" + state.offset +
        "&sort=" + encodeURIComponent(state.sort);
      if (state.q) { url += "&q=" + encodeURIComponent(state.q); }
    }
    if (state.dir) { url += "&dir=" + encodeURIComponent(state.dir); }
    if (state.year) { url += "&year=" + encodeURIComponent(state.year); }
    if (state.month) { url += "&month=" + encodeURIComponent(state.month); }

    el.sort.hidden = useSem;

    api(url).then(function (data) {
      state.total = data.total;
      var added = data.photos || [];
      var base = state.items.length;
      state.items = state.items.concat(added);
      state.offset = state.items.length;
      added.forEach(function (p, i) { appendTile(p, base + i); });
      renderCrumbs();
      if (useSem) {
        // у смыслового поиска нет честного «всего» — это ранжирование.
        // Показываем число выданных и намёк, что есть ещё.
        var tail = data.truncated ? " · есть ещё" : "";
        el.status.textContent = state.items.length
          ? "По описанию · показано " + state.items.length + tail
          : "По описанию ничего не нашлось";
      } else if (state.q) {
        el.status.textContent = state.total
          ? "По названию · найдено " + state.total + " · показано " + state.items.length
          : "По названию ничего не нашлось";
      } else {
        el.status.textContent = state.total
          ? "Найдено: " + state.total + " · показано " + state.items.length
          : "Ничего не найдено";
      }
      el.more.hidden = useSem ? !data.truncated
                             : (state.items.length >= state.total);
      if (reset) { el.grid.scrollIntoView({ block: "nearest" }); }
    }).catch(function (err) {
      state.loading = false;
      var msg = (err && err.message) || "сервер не ответил";
      if (useSem && /50[03]/.test(msg)) {
        el.status.textContent = "Поиск по описанию недоступен — показываю все фото";
        state.q = "";
        el.search.value = "";
        writeHash();
        loadPhotos(true);
        return;
      }
      el.status.textContent = "Ошибка загрузки: " +
        msg + " — попробуйте ещё раз";
    }).then(function () {
      state.loading = false;
      if (state.pendingReset !== null) {
        var again = state.pendingReset;
        state.pendingReset = null;
        loadPhotos(again);
      }
    });
  }

  function appendTile(p, index) {
    var tile = document.createElement("div");
    tile.className = "tile";
    tile.title = p.name + " · " + fmtSize(p.size) + " · " + fmtDate(p.ts);

    var img = document.createElement("img");
    img.loading = "lazy";
    img.alt = p.name;
    img.src = "/img/thumb/?p=" + encodeURIComponent(p.path);

    img.addEventListener("error", function () {
      img.remove();
      var fb = document.createElement("div");
      fb.className = "tile__fallback";
      fb.textContent = p.name;
      tile.appendChild(fb);
    });

    tile.appendChild(img);

    // в режиме поиска по смыслу показываем относительную похожесть:
    // сырой косинус SigLIP (0.12–0.17) человеку ничего не говорит
    if (p.score) {
      var badge = document.createElement("div");
      badge.className = "tile__score";
      badge.textContent = Math.round(p.score) + "%";
      tile.appendChild(badge);
    }

    var nm = document.createElement("div");
    nm.className = "tile__name";
    nm.textContent = p.name;
    tile.appendChild(nm);

    tile.addEventListener("click", function () { openLightbox(index); });

    el.grid.appendChild(tile);
  }

  /* ------------------------------------------------------------ lightbox */
  function openLightbox(index) {
    el.lightbox.hidden = false;
    el.lightbox.dataset.index = String(index);
    showLightbox(index);
  }

  function showLightbox(index) {
    var item = state.items[index];
    if (!item) { return; }
    el.lightbox.dataset.index = String(index);
    el.lbImg.src = "/img/preview/?p=" + encodeURIComponent(item.path);
    el.lbName.textContent = item.name;
    el.lbName.title = item.name;
    el.lbMeta.textContent = fmtWhen(item.ts) + " · " + fmtSize(item.size) +
      " · " + (index + 1) + "/" + state.items.length;
    el.lbPrev.style.visibility = index > 0 ? "visible" : "hidden";
    el.lbNext.style.visibility = index < state.items.length - 1 ? "visible" : "hidden";
  }

  function closeLightbox() {
    el.lightbox.hidden = true;
    el.lbImg.removeAttribute("src");
    closeShare();
  }

  /* --------------------------------------------------------------- share */
  var shareState = { url: "", token: "", item: null };

  function shareHint(text, kind) {
    el.shareHint.textContent = text || "";
    el.shareHint.className = "share__hint" + (kind ? " share__hint--" + kind : "");
  }

  // Родной бумажный самолётик Telegram (официальная иконка приложения).
  // Внутри SVG используем currentColor, чтобы плитка сама задавала цвет.
  var TG_PLANE = '<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true" focusable="false">' +
    '<path fill="currentColor" d="M23.91 3.79 20.3 20.84c-.25 1.21-.98 1.5-2 .94l-5.5-4.07-2.66 2.57c-.3.3-.55.56-1.1.56-.72 0-.6-.27-.84-.95l-1.9-6.24-5.4-1.7c-1.18-.35-1.19-1.16.26-1.75l21.1-8.14c.97-.43 1.9.24 1.57 1.73z"/>' +
    '</svg>';

  function shareTargets(link, title) {
    var u = encodeURIComponent(link);
    var t = encodeURIComponent(title);
    var both = encodeURIComponent(title + " " + link);
    return [
      // Telegram: не через t.me/share/url (на десктопе это JS-обёртка, которая
      // уводит в tg:// и оставляет пустую белую вкладку), а прямым протоколом.
      // Иконка — родной бумажный самолётик Telegram (SVG), а не эмодзи ✈️.
      { label: "Telegram", svg: TG_PLANE, scheme: "tg://msg_url?url=" + u + "&text=" + t },
      // MAX: официальный диплинк "Отправить в MAX" — открывает экран выбора чата
      // и подставляет текст. Это обычный https, поэтому идёт в новой вкладке.
      { label: "MAX", glyph: "🟣", href: "https://max.ru/:share?text=" + both },
      { label: "ВКонтакте", glyph: "🅥", href: "https://vk.com/share.php?url=" + u + "&title=" + t },
      { label: "Одноклассники", glyph: "🟠", href: "https://connect.ok.ru/offer?url=" + u + "&title=" + t },
      { label: "E-mail", glyph: "✉️", href: "mailto:?subject=" + t + "&body=" + both }
    ];
  }

  // Копирование с запасным путём: на http-ленте (не localhost) navigator.clipboard
  // отсутствует, поэтому нужен textarea + execCommand.
  function copyText(text) {
    return new Promise(function (resolve) {
      function fallback() {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.top = "-1000px";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        try { ta.setSelectionRange(0, text.length); } catch (e) { /* ignore */ }
        var ok = false;
        try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
        document.body.removeChild(ta);
        return ok;
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text)
          .then(function () { resolve(true); })
          .catch(function () { resolve(fallback()); });
        return;
      }
      resolve(fallback());
    });
  }

  // Запуск внешнего протокола — через обычную ссылку, чтобы не потерять жест.
  function renderShareTargets(link, title) {
    el.shareTargets.innerHTML = "";
    shareTargets(link, title).forEach(function (t) {
      var node;
      if (t.scheme) {
        // Обычная ссылка на протокол: клик — это жест пользователя, поэтому
        // Chrome/Android/iOS уверенно передают его приложению. Никаких
        // асинхронных запусков — иначе жест теряется. Ссылку дополнительно
        // копируем в буфер, чтобы можно было вставить вручную.
        node = document.createElement("a");
        node.className = "share__tile share__tile--app";
        node.href = t.scheme;
        node.addEventListener("click", function () {
          copyText(link).then(function (ok) {
            if (ok) {
              shareHint(t.label + " открывается. Ссылка скопирована — вставьте её в чат (Ctrl+V).", "ok");
            } else {
              el.shareUrl.focus();
              el.shareUrl.select();
              shareHint(t.label + " открывается. Ссылка выделена — нажмите Ctrl+C.", "err");
            }
          });
        });
      } else {
        node = document.createElement("a");
        node.className = "share__tile";
        node.href = t.href;
        node.target = "_blank";
        node.rel = "noopener noreferrer";
      }
      var g = document.createElement("span");
      g.className = "share__glyph";
      if (t.svg) {
        g.innerHTML = t.svg;
        node.classList.add("share__tile--brand");
      } else {
        g.textContent = t.glyph;
      }
      var n = document.createElement("span");
      n.textContent = t.label;
      node.appendChild(g);
      node.appendChild(n);
      el.shareTargets.appendChild(node);
    });
  }

  function openShare() {
    var idx = parseInt(el.lightbox.dataset.index || "0", 10);
    var item = state.items[idx];
    if (!item) { return; }
    shareState.item = item;
    el.share.hidden = false;
    el.shareUrl.value = "";
    shareHint("Готовлю ссылку…");
    el.shareThumb.innerHTML = "";
    var img = document.createElement("img");
    img.src = "/img/preview/?p=" + encodeURIComponent(item.path);
    img.alt = "";
    el.shareThumb.appendChild(img);
    el.shareTitle.textContent = item.name;
    el.shareNative.hidden = !(navigator.share);

    fetch("/api/share", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ p: item.path })
    }).then(function (r) {
      if (!r.ok) { throw new Error("HTTP " + r.status); }
      return r.json();
    }).then(function (d) {
      shareState.url = d.url;
      shareState.token = d.token;
      el.shareUrl.value = d.url;
      renderShareTargets(d.url, item.name);
      var days = Math.max(1, Math.round((d.expires - Date.now() / 1000) / 86400));
      shareHint("Ссылка работает без входа, срок — " + days + " дн.");
    }).catch(function () {
      shareHint("Не удалось создать ссылку", "err");
    });
  }

  function closeShare() {
    if (el.share.hidden) { return; }
    el.share.hidden = true;
    el.shareThumb.innerHTML = "";
    shareState.url = "";
  }

  function copyShareLink() {
    if (!shareState.url) { return; }
    copyText(shareState.url).then(function (ok) {
      if (ok) {
        shareHint("Ссылка скопирована", "ok");
      } else {
        el.shareUrl.focus();
        el.shareUrl.select();
        shareHint("Выделено — нажмите Ctrl+C", "err");
      }
    });
  }

  function step(delta) {
    var idx = parseInt(el.lightbox.dataset.index || "0", 10);
    var next = idx + delta;
    if (next < 0 || next >= state.items.length) {
      if (delta > 0 && state.items.length < state.total) {
        loadPhotos(false);
        setTimeout(function () { showLightbox(idx); }, 700);
      }
      return;
    }
    showLightbox(next);
    el.lbImg.scrollIntoView({ block: "nearest" });
  }

  /* ---------------------------------------------------------------- scan */
  function pollScan() {
    api("/api/scan").then(function (s) {
      if (s.running) {
        el.scanbar.hidden = false;
        el.scanText.textContent = "Сканирование: " + s.seen + " файлов · " +
          (s.added + s.updated) + " в базе";
        el.scanFill.style.width = "100%";
        scanTimer = setTimeout(pollScan, 1500);
      } else {
        el.scanbar.hidden = true;
        clearTimeout(scanTimer);
        loadFolders();
        loadPhotos(true);
      }
    }).catch(function () {
      scanTimer = setTimeout(pollScan, 3000);
    });
  }

  /* -------------------------------------------------------------- поиск */
  // Кнопка-лупа 🔍 всегда в поле. По настройке пользователя поиск либо идёт
  // сам через 1.2 с после паузы, либо только по лупе / Enter.
  var SEARCH_DELAY = 1200;
  var SEARCH_DELAY_MIN = 300;
  var SEARCH_DELAY_MAX = 5000;
  var searchTimer = null;

  function setSearchDelay(ms) {
    var v = parseInt(ms, 10);
    if (!isFinite(v)) { return; }
    SEARCH_DELAY = Math.max(SEARCH_DELAY_MIN, Math.min(SEARCH_DELAY_MAX, v));
  }

  function runSearch() {
    if (searchTimer) { clearTimeout(searchTimer); searchTimer = null; }
    var text = el.search.value.trim();
    if (text === state.q) { return; }
    state.q = text;
    state.year = "";
    state.month = "";
    refreshAll();
  }

  function scheduleSearch() {
    if (state.searchMode !== "auto") { return; }
    if (searchTimer) { clearTimeout(searchTimer); }
    searchTimer = setTimeout(runSearch, SEARCH_DELAY);
  }

  el.searchForm.addEventListener("submit", function (e) {
    e.preventDefault();
    runSearch();
  });

  el.search.addEventListener("input", scheduleSearch);

  el.sort.addEventListener("change", function () {
    state.sort = el.sort.value;
    loadPhotos(true);
  });

  /* ---------------------------------------------------------- режим поиска */
  // Одна крошечная тыкалка внутри поля: ✨ — по описанию, «Аа» — по названию.
  // Режим виден по иконке и по подсказке в поле, места в строке не занимает.
  function syncMode() {
    var sem = state.mode === "sem";
    var t = el.modeToggle;
    if (t) {
      t.textContent = sem ? "✨" : "Аа";
      t.classList.toggle("search__toggle--name", !sem);
      t.title = sem
        ? "Сейчас: по описанию. Нажмите — искать по названию файла"
        : "Сейчас: по названию. Нажмите — искать по описанию";
      t.setAttribute("aria-label", t.title);
      // смысловой режим недоступен — переключаться некуда
      t.disabled = !state.searchReady;
    }
    // В режиме «по смыслу» с автопоиском лупа справа не нужна — поиск идёт сам
    // по паузе, а Enter отправляет форму. Прячем её и отдаём место полю ввода.
    // Но если пользователь выбрал «искать только по кнопке», лупа — единственный
    // способ запуска, поэтому в этом случае она остаётся.
    var needGo = state.mode !== "sem" || state.searchMode === "button";
    if (el.searchGo) {
      el.searchGo.hidden = !needGo;
      el.searchGo.disabled = false;
      el.searchGo.classList.toggle("search__go--main", state.searchMode === "button");
    }
    var field = el.search.parentNode;
    if (field && field.classList) {
      field.classList.toggle("search__field--sem", !needGo);
    }
    if (sem) {
      el.search.placeholder = state.searchReady
        ? "Опишите, что на фото…"
        : "Поиск по описанию недоступен — нажмите ✨";
    } else {
      el.search.placeholder = "Часть названия файла, например: ова";
    }
  }

  function setMode(mode) {
    if (mode === state.mode) { return; }
    if (mode === "sem" && !state.searchReady) { return; }
    state.mode = mode;
    syncMode();
    // смена режима — сразу пересчёт, без ожидания паузы
    if (state.q || el.search.value.trim()) {
      state.q = el.search.value.trim();
      refreshAll();
    } else {
      el.search.focus();
    }
  }

  if (el.modeToggle) {
    el.modeToggle.addEventListener("click", function () {
      setMode(state.mode === "sem" ? "name" : "sem");
    });
  }

  el.more.addEventListener("click", function () { loadPhotos(false); });

  el.rescan.addEventListener("click", function () {
    el.rescan.disabled = true;
    fetch("/api/scan", { method: "POST" }).then(function () {
      el.rescan.disabled = false;
      el.scanbar.hidden = false;
      el.scanText.textContent = "Запущено сканирование…";
      pollScan();
    }).catch(function () {
      el.rescan.disabled = false;
    });
  });

  el.lbClose.addEventListener("click", closeLightbox);
  el.lbPrev.addEventListener("click", function () { step(-1); });
  el.lbNext.addEventListener("click", function () { step(1); });
  el.lbShare.addEventListener("click", openShare);
  el.shareClose.addEventListener("click", closeShare);
  el.shareCopy.addEventListener("click", copyShareLink);
  el.shareUrl.addEventListener("click", function () { el.shareUrl.select(); });
  el.share.addEventListener("click", function (e) {
    if (e.target === el.share) { closeShare(); }
  });
  el.shareNative.addEventListener("click", function () {
    var item = shareState.item;
    if (!item || !navigator.share) { return; }
    var url = shareState.url || location.href;
    navigator.share({ title: item.name, text: item.name, url: url })
      .then(function () { shareHint("Отправлено", "ok"); })
      .catch(function () { /* пользователь отменил — молчим */ });
  });
  el.lightbox.addEventListener("click", function (e) {
    if (e.target === el.lightbox) { closeLightbox(); }
  });

  document.addEventListener("keydown", function (e) {
    if (!el.share.hidden) {
      if (e.key === "Escape") { closeShare(); }
      return;
    }
    if (el.lightbox.hidden) { return; }
    if (e.key === "Escape") { closeLightbox(); }
    if (e.key === "ArrowLeft") { step(-1); }
    if (e.key === "ArrowRight") { step(1); }
    if (e.key === "s" || e.key === "S" || e.key === "ы" || e.key === "Ы") { openShare(); }
  });

  /* ------------------------------------------------------------ hash sync */
  function readHash() {
    var h = (location.hash || "").replace(/^#/, "");
    if (!h) { return {}; }
    var out = {};
    h.split("&").forEach(function (kv) {
      var i = kv.indexOf("=");
      if (i > 0) { out[kv.slice(0, i)] = decodeURIComponent(kv.slice(i + 1)); }
    });
    return out;
  }

  function writeHash() {
    var parts = [];
    if (state.dir) { parts.push("dir=" + encodeURIComponent(state.dir)); }
    if (state.q) { parts.push("q=" + encodeURIComponent(state.q)); }
    // режим в URL только если он не по умолчанию — чтобы ссылки жили долго
    if (state.q && state.mode !== "sem") { parts.push("mode=name"); }
    if (state.year) { parts.push("year=" + state.year); }
    if (state.month) { parts.push("month=" + state.month); }
    var next = parts.length ? "#" + parts.join("&") : "";
    if (location.hash !== next) {
      history.replaceState(null, "", location.pathname + location.search + next);
    }
  }

  function applyHash() {
    var h = readHash();
    state.dir = h.dir || "";
    state.q = h.q || "";
    state.year = h.year || "";
    state.month = h.month || "";
    state.mode = h.mode === "name" ? "name" : "sem";
    el.search.value = state.q;
  }

  function refreshAll() {
    state.offset = 0;
    writeHash();
    renderTimeline();
    renderMonths();
    loadFolders();
    loadTimeline();
    renderCrumbs();
    loadPhotos(true);
  }

  el.logout.addEventListener("click", function () {
    fetch("/api/logout", { method: "POST", credentials: "same-origin" })
      .then(function () { location.href = "/login"; });
  });

  /* ------------------------------------------------------- настройки поиска */
  function openPrefs() {
    if (!el.prefsDlg) { return; }
    (state.searchMode === "button" ? el.prefsButton : el.prefsAuto).checked = true;
    el.prefsHint.textContent = "";
    el.prefsHint.className = "share__hint";
    el.prefsDlg.hidden = false;
    el.prefsSave.focus();
  }

  function closePrefs() {
    if (el.prefsDlg) { el.prefsDlg.hidden = true; }
  }

  if (el.prefs) { el.prefs.addEventListener("click", openPrefs); }
  if (el.prefsClose) { el.prefsClose.addEventListener("click", closePrefs); }
  if (el.prefsDlg) {
    el.prefsDlg.addEventListener("click", function (e) {
      if (e.target === el.prefsDlg) { closePrefs(); }
    });
  }
  if (el.prefsSave) {
    el.prefsSave.addEventListener("click", function () {
      var mode = el.prefsButton.checked ? "button" : "auto";
      el.prefsSave.disabled = true;
      fetch("/api/prefs", {
        method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ search_mode: mode })
      }).then(function (r) {
        if (!r.ok) { throw new Error("HTTP " + r.status); }
        return r.json();
      }).then(function (d) {
        state.searchMode = d.search_mode === "button" ? "button" : "auto";
        if (searchTimer) { clearTimeout(searchTimer); searchTimer = null; }
        syncMode();
        el.prefsHint.className = "share__hint share__hint--ok";
        el.prefsHint.textContent = "Сохранено";
        setTimeout(closePrefs, 500);
      }).catch(function (e) {
        el.prefsHint.className = "share__hint share__hint--err";
        el.prefsHint.textContent = "Не удалось сохранить: " + e.message;
      }).then(function () {
        el.prefsSave.disabled = false;
      });
    });
  }

  /* ----------------------------------------------------------------- init */
  api("/api/me").then(function (d) {
    if (d.user) {
      el.whoami.textContent = d.user.username;
      if (d.user.is_admin) {
        el.adminlink.hidden = false;
        el.rescan.hidden = false;
      }
    }
    state.searchReady = !!d.search;
    state.searchMode = d.search_mode === "button" ? "button" : "auto";
    if (d.search_delay_ms != null) { setSearchDelay(d.search_delay_ms); }
    // смысловой поиск может быть недоступен — тогда сразу встаём в именной,
    // чтобы поле было живым и подсказка не врала
    if (!state.searchReady) { state.mode = "name"; }
    syncMode();
  }).catch(function () {
    state.searchReady = false;
    state.searchMode = "auto";
    state.mode = "name";
    syncMode();
  });

  applyHash();
  initFoldersBar();
  loadFolders();
  loadTimeline();
  renderCrumbs();
  loadPhotos(true);
  pollScan();
})();
