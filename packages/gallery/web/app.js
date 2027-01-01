(function () {
  "use strict";

  var el = {
    grid: document.getElementById("grid"),
    folders: document.getElementById("folders"),
    folderbar: document.getElementById("folderbar"),
    foldersBox: document.getElementById("foldersBox"),
    crumbs: document.getElementById("crumbs"),
    askbar: document.getElementById("askbar"),
    timeline: document.getElementById("timeline"),
    months: document.getElementById("months"),
    mems: document.getElementById("mems"),
    evstrip: document.getElementById("evstrip"),
    albumList: document.getElementById("valbums"),
    status: document.getElementById("status"),
    search: document.getElementById("search"),
    searchForm: document.getElementById("searchForm"),
    searchGo: document.getElementById("searchGo"),
    prefs: document.getElementById("prefs"),
    homeBtn: document.getElementById("homeBtn"),
    prefsDlg: document.getElementById("prefsDlg"),
    prefsClose: document.getElementById("prefsClose"),
    prefsAuto: document.getElementById("prefsAuto"),
    prefsButton: document.getElementById("prefsButton"),
    prefsHint: document.getElementById("prefsHint"),
    prefsAutoHint: document.getElementById("prefsAutoHint"),
    prefsSave: document.getElementById("prefsSave"),
    prefMems: document.getElementById("prefMems"),
    prefEvents: document.getElementById("prefEvents"),
    speedSlow: document.getElementById("speedSlow"),
    speedNorm: document.getElementById("speedNorm"),
    speedFast: document.getElementById("speedFast"),
    mkAlbum: document.getElementById("mkAlbum"),
    mkDlg: document.getElementById("mkDlg"),
    mkClose: document.getElementById("mkClose"),
    mkName: document.getElementById("mkName"),
    mkHint: document.getElementById("mkHint"),
    mkOk: document.getElementById("mkOk"),
    dupsOpen: document.getElementById("dupsOpen"),
    dupsDlg: document.getElementById("dupsDlg"),
    dupsClose: document.getElementById("dupsClose"),
    dupsSub: document.getElementById("dupsSub"),
    dupsList: document.getElementById("dupsList"),
    dupsPicked: document.getElementById("dupsPicked"),
    dupsAuto: document.getElementById("dupsAuto"),
    dupsHide: document.getElementById("dupsHide"),
    dupsDel: document.getElementById("dupsDel"),
    dupsMore: document.getElementById("dupsMore"),
    sort: document.getElementById("sort"),
    sortWrap: document.getElementById("sortWrap"),
    sortBtn: document.getElementById("sortBtn"),
    sortMenu: document.getElementById("sortMenu"),
    rescan: document.getElementById("rescan"),
    more: document.getElementById("more"),
    scanbar: document.getElementById("scanbar"),
    scanText: document.getElementById("scanText"),
    scanFill: document.getElementById("scanFill"),
    lightbox: document.getElementById("lightbox"),
    lbImg: document.getElementById("lbImg"),
    lbVideo: document.getElementById("lbVideo"),
    lbSeekLeft: document.getElementById("lbSeekLeft"),
    lbSeekRight: document.getElementById("lbSeekRight"),
    kindWrap: document.getElementById("kindWrap"),
    kindBtn: document.getElementById("kindBtn"),
    kindMenu: document.getElementById("kindMenu"),
    lbMeta: document.getElementById("lbMeta"),
    lbDate: document.getElementById("lbDate"),
    lbDateEdit: document.getElementById("lbDateEdit"),
    lbDateForm: document.getElementById("lbDateForm"),
    lbDateInput: document.getElementById("lbDateInput"),
    lbDateSave: document.getElementById("lbDateSave"),
    lbDateReset: document.getElementById("lbDateReset"),
    lbDateCancel: document.getElementById("lbDateCancel"),
    lbMetaRest: document.getElementById("lbMetaRest"),
    lbFolder: document.getElementById("lbFolder"),
    lbPlace: document.getElementById("lbPlace"),
    lbName: document.getElementById("lbName"),
    lbNamePill: document.getElementById("lbNamePill"),
    lbClose: document.getElementById("lbClose"),
    lbPrev: document.getElementById("lbPrev"),
    lbNext: document.getElementById("lbNext"),
    lbSimilar: document.getElementById("lbSimilar"),
    lbShare: document.getElementById("lbShare"),
    lbNote: document.getElementById("lbNote"),
    lbNoteCount: document.getElementById("lbNoteCount"),
    notes: document.getElementById("notes"),
    notesCard: document.querySelector(".notes__card"),
    notesClose: document.getElementById("notesClose"),
    notesList: document.getElementById("notesList"),
    notesHint: document.getElementById("notesHint"),
    noteInput: document.getElementById("noteInput"),
    noteAdd: document.getElementById("noteAdd"),
    lbFav: document.getElementById("lbFav"),
    lbHide: document.getElementById("lbHide"),
    lbHideSlash: document.getElementById("lbHideSlash"),
    lbDelete: document.getElementById("lbDelete"),
    kindHiddenItem: document.getElementById("kindHiddenItem"),
    confirm: document.getElementById("confirm"),
    confirmText: document.getElementById("confirmText"),
    confirmHint: document.getElementById("confirmHint"),
    confirmYes: document.getElementById("confirmYes"),
    confirmNo: document.getElementById("confirmNo"),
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
    adminBox: document.getElementById("adminBox"),
    logout: document.getElementById("logout"),
    foldersToggle: document.getElementById("foldersToggle"),
    albumsToggle: document.getElementById("albumsToggle"),
    foldersTitle: document.getElementById("foldersTitle"),
    foldersChev: document.getElementById("foldersChev"),
    folderFind: document.getElementById("folderFind"),
    albumFind: document.getElementById("albumFind"),
    albumSetName: document.getElementById("albumSetName"),
    albumSetInfo: document.getElementById("albumSetInfo"),
    albumSetDel: document.getElementById("albumSetDel"),
    albumSetNote: document.getElementById("albumSetNote"),
    albumSetNameField: document.getElementById("albumSetNameField"),
    albumSetAllRow: document.getElementById("albumSetAllRow"),
    albumSetHide: document.getElementById("albumSetHide"),
    albumSetHideBtn: document.getElementById("albumSetHideBtn"),
    albumGuest: document.getElementById("albumGuest"),
    albumHideNote: document.getElementById("albumHideNote"),
    albumHideInfo: document.getElementById("albumHideInfo"),
    albumGuestNote: document.getElementById("albumGuestNote"),
    albumGuestInfo: document.getElementById("albumGuestInfo"),
    prefsInfo: document.getElementById("prefsInfo"),
    prefsTabView: document.getElementById("prefsTabView"),
    prefsTabSearch: document.getElementById("prefsTabSearch"),
    prefsPaneView: document.getElementById("prefsPaneView"),
    prefsPaneSearch: document.getElementById("prefsPaneSearch"),
    prefsHidden: document.getElementById("prefsHidden"),
    // полка альбомов
    albumsBox: document.getElementById("albumsBox"),
    albumsTitle: document.getElementById("albumsTitle"),
    albumsChev: document.getElementById("albumsChev"),
    valbums: document.getElementById("valbums"),
    albumNew: document.getElementById("albumNew"),
    albumDlg: document.getElementById("albumDlg"),
    albumDlgClose: document.getElementById("albumDlgClose"),
    albumDlgTitle: document.getElementById("albumDlgTitle"),
    albumPick: document.getElementById("albumPick"),
    albumTitle: document.getElementById("albumTitle"),
    albumCreate: document.getElementById("albumCreate"),
    albumShared: document.getElementById("albumShared"),
    albumSharedBox: document.getElementById("albumSharedBox"),
    albumHint: document.getElementById("albumHint"),
    albumSetDlg: document.getElementById("albumSetDlg"),
    albumSetClose: document.getElementById("albumSetClose"),
    albumSetTitle: document.getElementById("albumSetTitle"),
    albumSetAll: document.getElementById("albumSetAll"),
    albumSetHint: document.getElementById("albumSetHint"),
    // гостевая ссылка на альбом
    albumGuestList: document.getElementById("albumGuestList"),
    albumGuestHint: document.getElementById("albumGuestHint"),
    albumGuestMake: document.getElementById("albumGuestMake"),
    albumGuestDays: document.getElementById("albumGuestDays"),
    albumGuestPwd: document.getElementById("albumGuestPwd"),
    albumGuestUp: document.getElementById("albumGuestUp"),
    // доступ к альбому (админ)
    accessDlg: document.getElementById("accessDlg"),
    accessClose: document.getElementById("accessClose"),
    accessTitle: document.getElementById("accessTitle"),
    accessList: document.getElementById("accessList"),
    accessHint: document.getElementById("accessHint"),
    // выделение
    selbar: document.getElementById("selbar"),
    selClear: document.getElementById("selClear"),
    selCount: document.getElementById("selCount"),
    selAll: document.getElementById("selAll"),
    selAdd: document.getElementById("selAdd"),
    selRemove: document.getElementById("selRemove"),
    selHide: document.getElementById("selHide"),
    selDelete: document.getElementById("selDelete"),
    confirmTitle: document.getElementById("confirmTitle")
  };

  var state = {
    dir: "",
    q: "",
    // текст в поле поиска папок: пока он есть, список показывает результаты
    folderQuery: "",
    // то же для альбомов
    albumQuery: "",
    sort: "taken_desc",
    // "" — всё, "photo" — снимки, "video" — ролики,
    // "fav" — избранное, "notes" — с заметками, "hidden" — скрытые (только у админа)
    kind: "",
    year: "",
    month: "",
    // «В этот день»: MM-DD. Отдельно от года/месяца — это одно число
    // в разных годах, поэтому у него своя крошка и свой параметр day.
    day: "",
    // Режим «похожие на это фото»: id исходного кадра и его имя для крошки.
    // Живёт отдельно от поиска: тут нет текста, только вектор.
    similar: "",
    place: "",
    similarName: "",
    // Полка свёрнута в одну строку. Выбор запоминаем на устройстве: кто её
    // свернул, тот не хочет видеть её и завтра, но вернуть должен уметь.
    memsOpen: memsPref(),
    offset: 0,
    limit: 120,
    total: 0,
    items: [],
    loading: false,
    // номер поколения запроса ленты: по нему отбрасываем устаревшие ответы
    gen: 0,
    pendingReset: null,
    timeline: null,
    // Поиск теперь один: сервер сам различает имя человека и описание кадра.
    // mode остаётся только чтобы помнить, что искать можно (searchReady).
    searchReady: false,   // сервис смыслового поиска доступен
    searchMode: "auto",   // персональная настройка: auto | button
    isAdmin: false,       // админу в просмотре доступна кнопка удаления
    // «Только альбомы»: у человека нет доступа к папкам на диске, поэтому
    // кнопка 📁 и панель папок ему не нужны — они открывались бы в пустоту.
    // Исключение — выгрузка с телефона: своя папка у него есть, и её надо видеть.
    albumsOnly: false,
    phoneUpload: false,   // выгрузка с телефона включена его галочкой
    canHide: false,       // право скрывать фото (админ или галочка в учётке)
    canDelete: false,     // право удалять фото (админ или галочка в учётке)
    // Какие пункты воронки разрешены обычным пользователям. Админ правит
    // галочками прямо в меню воронки, сервер хранит список глобально.
    funnelKinds: ["all"],
    // Виртуальные альбомы: список с сервера и id открытого альбома.
    // null — обычная лента по всему диску.
    albums: [],
    album: null,
    albumSet: null,
    albumTitle: "",
    // Чужие альбомы, которые человек спрятал у себя: сервер отдаёт их отдельным
    // списком, чтобы в настройках → «Просмотр» всегда было что вернуть.
    hiddenAlbums: [],
    // Выделение пачкой, как в Google Фото: id → сам объект плитки,
    // чтобы действия не искали элементы по всему массиву каждый раз.
    selecting: false,
    selected: {}
  };

  // плитка по id: нужно, чтобы подсвечивать выделение без перерисовки сетки
  var tileNodes = {};

  var MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"];
  // Родительный падеж нужен для подписи дня: «29 декабря», а не «29 Декабрь».
  var MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря"];

  // Свёрнута ли полка «В этот день». localStorage, а не сервер: это вкус
  // конкретного браузера, а не свойство человека.
  function memsPref() {
    try { return localStorage.getItem("gallery.mems") !== "0"; }
    catch (e) { return true; }
  }

  function saveMemsPref(v) {
    try { localStorage.setItem("gallery.mems", v ? "1" : "0"); } catch (e) {}
  }

  // Свёрнута ли полка «Собрать альбом?»: сворачивание (минус) — вкус браузера,
  // а вот крестик выключает её в настройках и там же возвращается.
  function evPref() {
    try { return localStorage.getItem("gallery.ev") !== "0"; }
    catch (e) { return true; }
  }

  function saveEvPref(v) {
    try { localStorage.setItem("gallery.ev", v ? "1" : "0"); } catch (e) {}
  }

  // MM-DD -> «29 декабря» (без года: год живёт отдельной крошкой)
  function dayLabel(day) {
    // формат сервера — MM-DD (так его понимает strftime)
    var parts = String(day || "").split("-");
    var m = parseInt(parts[0], 10);
    var d = parseInt(parts[1], 10);
    if (!m || !d || m < 1 || m > 12) { return ""; }
    return d + " " + MONTHS_GEN[m - 1];
  }

  var scanTimer = null;

  /* ------------------------------------------------------ сворачивание папок */
  var FOLDERS_KEY = "gallery.folders";
  var PANEL_KEY = "gallery.panel";     // "" | "folders" | "albums"
  var panel = "";

  /**
   * Панель открывается «по одной»: папки — диск, альбомы — подборки.
   * Раньше это было одно окно на два раздела, и на подборки оставалось
   * три строки. Повторное нажатие своей кнопки закрывает панель,
   * нажатие соседней — переключает на другой раздел.
   */
  function setPanel(which, remember) {
    panel = which || "";
    document.body.classList.toggle("folders-collapsed", panel === "");
    document.body.classList.toggle("panel-folders", panel === "folders");
    document.body.classList.toggle("panel-albums", panel === "albums");
    if (el.foldersToggle) {
      el.foldersToggle.setAttribute("aria-expanded", panel === "folders" ? "true" : "false");
      el.foldersToggle.title = panel === "folders" ? "Скрыть папки (Ctrl+B)"
        : "Показать папки (Ctrl+B)";
    }
    if (el.albumsToggle) {
      el.albumsToggle.setAttribute("aria-expanded", panel === "albums" ? "true" : "false");
      el.albumsToggle.title = panel === "albums" ? "Скрыть альбомы (Ctrl+Shift+B)"
        : "Показать альбомы (Ctrl+Shift+B)";
    }
    if (remember) {
      try { localStorage.setItem(PANEL_KEY, panel); } catch (e) {}
    }
    refreshMarqueesSoon();
  }

  /**
   * «Только альбомы»: прячем кнопку папок и раздел «Папки» в боковой панели,
   * а открытую панель папок закрываем. Стрелку-шеврон у кнопки тоже убираем —
   * она часть той же кнопки.
   */
  function applyAlbumsOnly() {
    // папки прячем только когда смотреть нечего: «только альбомы» и нет выгрузки.
    // Включена выгрузка — у человека появляется своя папка на диске, и панель нужна.
    var on = hideFolders();
    var wasHidden = state.foldersHidden === true;
    state.foldersHidden = on;
    // папки вернулись (админ включил выгрузку) — список надо перечитать,
    // иначе панель откроется пустой до перезагрузки страницы
    if (wasHidden && !on) { loadFolders(); }
    if (el.foldersToggle) {
      el.foldersToggle.hidden = on;
      var chev = el.foldersToggle.querySelector(".foldersBtn__chev");
      if (chev) { chev.hidden = on; }
    }
    if (el.foldersBox) { el.foldersBox.hidden = on; }
    if (el.folderbar) { el.folderbar.hidden = on; }
    if (on && panel === "folders") { setPanel("", true); }
  }

  /**
   * Прятать ли папки: «только альбомы» без выгрузки с телефона.
   * Выгрузка включена — файлы лежат в своей папке, и её человек должен видеть.
   */
  function hideFolders() {
    return state.albumsOnly && !state.phoneUpload;
  }

  function togglePanel(which) {
    setPanel(panel === which ? "" : which, true);
  }

  function toggleFolders() {
    // папок на диске нет — открывать нечего
    if (hideFolders()) { return; }
    togglePanel("folders");
  }

  /**
   * ⌄/⌃ у раздела: свёрнуто — три строки (118 px), развёрнуто — шесть (236 px).
   * Список не прячется, а именно ограничивается по высоте — как в мобилке.
   */
  /**
   * ⌄/⌃ у списка альбомов — как у папок. Разница в том, что у альбомов нет
   * своей прокрутки (1.44.3): «свернуть» здесь значит спрятать строки целиком,
   * а не обрезать до трёх. Состояние помним между заходами.
   */
  // Свёрнутые альбомы показывают три строки, раскрытые — восемь (дальше
  // прокрутка). Раньше «свернуть» прятало список целиком, и человек не
  // понимал, куда пропали подборки.
  var albumsFoldOpen = true;
  function applyAlbumsFold() {
    var list = el.valbums;
    if (!list) { return; }
    var rows = list.querySelectorAll(".albumrow");
    var h = rows.length ? rows[0].offsetHeight : 0;
    // Панель спрятана — мерить нечего, оставляем как есть до раскрытия.
    if (!h) { return; }
    list.style.maxHeight = (h + 2) * (albumsFoldOpen ? 8 : 3) + "px";
    list.style.overflowY = "auto";
  }

  function initAlbumsChev() {
    var btn = el.albumsChev;
    var list = el.valbums;
    if (!btn || !list) { return; }
    function apply(open) {
      albumsFoldOpen = open;
      list.classList.remove("sidepanel__list--closed");
      btn.textContent = open ? "⌃" : "⌄";
      btn.title = open ? "Свернуть до трёх строк" : "Развернуть до восьми строк";
      btn.setAttribute("aria-expanded", open ? "true" : "false");
      btn.classList.toggle("sidepanel__chev--open", open);
      applyAlbumsFold();
      refreshMarqueesSoon();
    }
    var open = true;
    try {
      open = localStorage.getItem("gallery.albumsOpen") !== "0";
    } catch (e) {}
    apply(open);
    btn.addEventListener("click", function () {
      var now = !albumsFoldOpen;
      apply(now);
      try { localStorage.setItem("gallery.albumsOpen", now ? "1" : "0"); } catch (e) {}
    });
  }

  function bindPanelChev(btn, list, titleOpen, titleClose) {
    if (!btn || !list) { return; }
    btn.addEventListener("click", function () {
      var open = list.classList.toggle("sidepanel__list--open");
      btn.classList.toggle("sidepanel__chev--open", open);
      refreshMarqueesSoon();
      btn.textContent = open ? "⌃" : "⌄";
      btn.title = open ? titleClose : titleOpen;
      btn.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  function initFoldersBar() {
    if (window.ResizeObserver && el.albumList) {
      var roTimer = null;
      new ResizeObserver(function () {
        clearTimeout(roTimer);
        roTimer = setTimeout(startAllMarquees, 60);
      }).observe(el.albumList);
    }
    var saved = null;
    var legacy = null;
    try {
      saved = localStorage.getItem(PANEL_KEY);
      legacy = localStorage.getItem(FOLDERS_KEY);
    } catch (e) {}
    // по умолчанию панель скрыта: строка появляется только по кнопке
    var start = "";
    if (saved === "albums" || saved === "folders") {
      start = saved;
    } else if (legacy === "0") {
      start = "folders";          // старый ключ: «папки были раскрыты»
    }
    setPanel(start, false);

    if (el.foldersToggle) {
      el.foldersToggle.addEventListener("click", toggleFolders);
    }
    if (el.albumsToggle) {
      el.albumsToggle.addEventListener("click", function () { togglePanel("albums"); });
    }

    // разделы внутри панели сворачиваются каждый сам по себе — как в мобилке
    if (el.folderFind) {
      el.folderFind.addEventListener("input", function () {
        clearTimeout(folderFindTimer);
        folderFindTimer = setTimeout(loadFolderFind, 350);
      });
    }
    if (el.albumFind) {
      el.albumFind.addEventListener("input", function () {
        clearTimeout(albumFindTimer);
        albumFindTimer = setTimeout(loadAlbumFind, 300);
      });
    }
    if (el.albumSetInfo) {
      el.albumSetInfo.addEventListener("click", toggleAlbumNote);
    }
    if (el.albumSetDel) {
      el.albumSetDel.addEventListener("click", deleteFromSettings);
    }
    if (el.albumHideInfo) {
      el.albumHideInfo.addEventListener("click", function (e) {
        e.preventDefault();
        e.stopPropagation();
        if (el.albumHideNote) { el.albumHideNote.hidden = !el.albumHideNote.hidden; }
      });
    }
    if (el.albumGuestInfo) {
      el.albumGuestInfo.addEventListener("click", function (e) {
        e.preventDefault();
        e.stopPropagation();
        if (el.albumGuestNote) { el.albumGuestNote.hidden = !el.albumGuestNote.hidden; }
      });
    }
    if (el.albumGuestMake) {
      el.albumGuestMake.addEventListener("click", createGuestLink);
    }
    // ширина панели меняется (сворачивание, окно) — пересчитываем бегущие строки
    var marqueeResize = null;
    window.addEventListener("resize", function () {
      clearTimeout(marqueeResize);
      marqueeResize = setTimeout(function () { startAllMarquees(); }, 250);
    });
    if (el.albumSetName) {
      el.albumSetName.addEventListener("input", function () {
        clearTimeout(albumNameTimer);
        var v = el.albumSetName.value;
        albumNameTimer = setTimeout(function () { saveAlbumTitle(v); }, 900);
      });
    }
    bindPanelChev(el.albumsChev, el.valbums, "Развернуть альбомы", "Свернуть альбомы");
    bindPanelChev(el.foldersChev, el.folders, "Развернуть папки", "Свернуть папки");
    initAlbumsChev();

    document.addEventListener("keydown", function (e) {
      if (e.key === "b" && (e.ctrlKey || e.metaKey) && !e.altKey) {
        e.preventDefault();
        // Ctrl+B — папки, Ctrl+Shift+B — альбомы
        if (e.shiftKey) { togglePanel("albums"); } else { toggleFolders(); }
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

  function postJson(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body)
    }).then(function (r) {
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

  // Длительность видео для плашки на плитке: «2:14», «1:02:05».
  function fmtDur(sec) {
    if (!sec || sec < 1) { return ""; }
    sec = Math.round(sec);
    var h = Math.floor(sec / 3600);
    var m = Math.floor((sec % 3600) / 60);
    var s = sec % 60;
    var ss = String(s).padStart(2, "0");
    if (h) { return h + ":" + String(m).padStart(2, "0") + ":" + ss; }
    return m + ":" + ss;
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
  // ------------------------------------------------- поиск папок по имени
  // Рекурсивный: сервер обходит всё дерево под корнями человека. В ленте
  // сотни каталогов, листать вглубь руками — минуты, а имя обычно помнят.
  var folderFindTimer = null;

  function loadFolderFind() {
    var q = el.folderFind ? el.folderFind.value.trim() : "";
    state.folderQuery = q;
    if (!q) {
      loadFolders();
      return;
    }
    api("/api/folders?q=" + encodeURIComponent(q)).then(function (d) {
      if (state.folderQuery !== q) { return; }   // ответ на устаревший ввод
      renderFolderFind(d.folders || [], q);
    }).catch(function () {});
  }

  function renderFolderFind(list, q) {
    el.folders.textContent = "";
    if (el.foldersTitle) {
      el.foldersTitle.textContent = "Папки · найдено " + list.length;
    }
    list.forEach(function (f) {
      el.folders.appendChild(makeFolder({
        name: f.rel || f.name,
        path: f.path,
        count: f.count
      }));
    });
    if (!list.length) {
      var empty = document.createElement("div");
      empty.className = "folder";
      empty.style.color = "var(--muted)";
      empty.style.cursor = "default";
      empty.textContent = "Папок с таким именем нет";
      el.folders.appendChild(empty);
    }
  }

  function renderFolders(data) {
    // пока в поле поиска есть текст, список показывает результаты поиска:
    // обычный список при загрузке его не затирает
    if (state.folderQuery) { return; }
    el.folders.textContent = "";
    var total = (data.folders || []).length;
    if (el.foldersTitle) {
      el.foldersTitle.textContent = "Папки" + (total ? " · " + total : "");
    }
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
      // переход из результатов поиска: поле чистим, иначе список так и
      // останется результатами, а не содержимым выбранной папки
      if (state.folderQuery) {
        state.folderQuery = "";
        if (el.folderFind) { el.folderFind.value = ""; }
      }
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

  /* ------------------------------------------------- настройки вида */
  // Блоки на главной и скорость прокрутки названий — дело вкуса, а не прав.
  // Поэтому живут на устройстве: у телефона и ноутбука они могут быть разными.
  var VIEW_KEY = "gallery.view";

  function viewPrefs() {
    var d = { mems: true, events: true, speed: 75 };
    try {
      var raw = localStorage.getItem(VIEW_KEY);
      if (raw) {
        var p = JSON.parse(raw);
        if (p && typeof p === "object") {
          if (p.mems === false) { d.mems = false; }
          if (p.events === false) { d.events = false; }
          var sp = parseInt(p.speed, 10);
          if (sp >= 20 && sp <= 300) { d.speed = sp; }
        }
      }
    } catch (e) {}
    return d;
  }

  function saveViewPrefs(p) {
    try { localStorage.setItem(VIEW_KEY, JSON.stringify(p)); } catch (e) {}
  }

  function readPrefsForm() {
    var sp = 75;
    if (el.speedSlow && el.speedSlow.checked) { sp = 45; }
    else if (el.speedFast && el.speedFast.checked) { sp = 130; }
    return {
      mems: !!(el.prefMems && el.prefMems.checked),
      events: !!(el.prefEvents && el.prefEvents.checked),
      speed: sp
    };
  }

  function fillPrefsForm() {
    var p = viewPrefs();
    if (el.prefMems) { el.prefMems.checked = p.mems; }
    if (el.prefEvents) { el.prefEvents.checked = p.events; }
    if (el.speedSlow) { el.speedSlow.checked = p.speed === 45; }
    if (el.speedNorm) { el.speedNorm.checked = p.speed === 75; }
    if (el.speedFast) { el.speedFast.checked = p.speed === 130; }
  }

  /** Применить настройки вида: полки на главной и скорость прокрутки. */
  function applyViewPrefs() {
    var p = viewPrefs();
    if (!p.mems) {
      el.mems.hidden = true;
      el.mems.textContent = "";
    } else { loadMemories(); }
    if (!p.events) {
      el.evstrip.hidden = true;
      el.evstrip.textContent = "";
    } else { loadEvents(); }
    startAllMarquees();
  }

  /* -------------------------------------------------------------- альбомы */
  // Альбом — это подборка, а не папка: файлы лежат где угодно на диске,
  // в альбоме хранятся только ссылки. Поэтому альбом открывается флагом
  // ?valbum=N в запросах, а папка при этом сбрасывается.
  // ------------------------------------------ название, которое не влезает
  // Многоточие в узкой панели оставляло три буквы — прочитать альбом нельзя.
  // Едем туда-обратно с постоянной скоростью ≈25 px/с: длинное имя не
  // проносится мимо глаз, короткое вообще не трогаем.
  function startMarquee(node) {
    if (!node) { return; }
    node.classList.remove("marquee--on");
    node.style.removeProperty("--shift");
    node.style.removeProperty("--dur");
    // Свёрнутая панель имеет нулевую ширину: любое измерение там — ложь,
    // и раньше все названия получали «прокрутку» длиной в пару пикселей.
    if (!node.clientWidth) { return; }
    var over = node.scrollWidth - node.clientWidth;
    if (over <= 2) { return; }
    // +8 px — воздух после последней буквы, иначе конец названия упирается
    // в край и читается как обрезанный.
    node.style.setProperty("--shift", (-(over + 8)) + "px");
    // Скорость берём из настроек и НЕ ограничиваем длиной: раньше длинное
    // название упиралось в потолок 6 с и ползло медленнее остальных — Вова
    // как раз это и заметил («на одном медленно, на других одинаково»).
    // Движение занимает 82 % цикла, остальное — паузы на концах.
    var speed = viewPrefs().speed;
    var dur = ((over + 8) / speed) / 0.82;
    // Нижний предел — только защита от деления на ноль, а не «чтобы не дёргалось»:
    // любой потолок у длинных названий и любой пол у коротких ломали главное —
    // одинаковую скорость у всех. Короткое название просто проезжает быстрее.
    node.style.setProperty("--dur", Math.max(0.35, dur).toFixed(2) + "s");
    node.classList.add("marquee--on");
  }

  // Названия альбомов из бегущей строки убраны: в списке из восьми строк
  // вечное движение мешало попасть пальцем по строке. Их двигают рукой.
  var MARQ_SEL = "#evstrip .evchip__title";

  function startAllMarquees(root) {
    var nodes = (root || document).querySelectorAll(MARQ_SEL);
    Array.prototype.forEach.call(nodes, startMarquee);
  }

  // Панель раскрыли/свернули, окно потянули — меряем заново: ширины изменились,
  // и «не влезает» может стать «влезает» (и наоборот).
  function refreshMarqueesSoon() { setTimeout(startAllMarquees, 40); }

  function albumById(id) {
    for (var i = 0; i < state.albums.length; i++) {
      if (state.albums[i].id === id) { return state.albums[i]; }
    }
    return null;
  }

  function currentAlbum() {
    return state.album ? albumById(state.album) : null;
  }

  function loadAlbums() {
    // Возвращаем промис: списку скрытых в настройках нужно рисоваться уже
    // после ответа, иначе там висит альбом, который только что вернули.
    return api("/api/valbums").then(function (d) {
      state.albums = d.albums || [];
      state.hiddenAlbums = d.hidden || [];
      var cur = state.album ? albumById(state.album) : null;
      if (state.album && !cur) {
        // альбом удалили в другой вкладке — не залипаем в пустом экране
        state.album = null;
        state.albumTitle = "";
        writeHash();
        loadPhotos(true);
      } else if (cur) {
        state.albumTitle = cur.title;
      }
      renderAlbums();
      renderCrumbs();
      syncSelBar();
    }).catch(function () {});
  }

  function makeAlbumRow(a, nested) {
    var row = document.createElement("div");
    row.className = "albumrow" + (state.album === a.id ? " albumrow--active" : "") +
      (nested ? " albumrow--nested" : "");

    var open = document.createElement("button");
    open.type = "button";
    open.className = "albumrow__open";
    open.title = a.title + (a.shared ? " · общий" : "") +
      " · файлов: " + fmtNum(a.count || 0);
    var ic = document.createElement("span");
    ic.className = "albumrow__icon";
    ic.textContent = a.shared ? "📚" : "🖼";
    // Счётчик переехал под название: справа и без него тесно — там значки
    // доступа и удаления. Две строки читаются спокойнее, чем три элемента в ряд.
    var txt = document.createElement("span");
    txt.className = "albumrow__txt";
    var nm = document.createElement("span");
    nm.className = "albumrow__name";
    nm.textContent = a.title;
    txt.appendChild(nm);
    open.appendChild(ic);
    open.appendChild(txt);
    open.addEventListener("click", function () { openAlbum(a.id, a.title); });
    row.appendChild(open);

    // Счётчик — отдельным блоком в правом конце строки. Внутри названия он
    // делил строку на «начало текста … цифра», и длинный путь обрывался
    // посередине, хотя справа было пусто. Пустой альбом цифру не показывает:
    // «0» рядом с названием читается как сломанный счётчик.
    if (a.count) {
      var cn = document.createElement("span");
      cn.className = "albumrow__count";
      cn.textContent = fmtNum(a.count);
      row.appendChild(cn);
    }

    // «Открыт всем» — отдельный значок, он ничего не делает, только говорит,
    // что альбом общий. Стоит ПЕРЕД шестерёнкой: шестерёнка всегда последняя и
    // прижата к правому краю, иначе её ищут не там, где она есть (30.12).
    if (a.visible_all) {
      var ppl = document.createElement("span");
      ppl.className = "albumrow__shared";
      ppl.textContent = "👥";
      ppl.title = "Альбом открыт всем";
      row.appendChild(ppl);
    }
    // Свой альбом можно открыть всем: настройки владельца, а не админские.
    // Шестерёнка — всегда шестерёнка: раньше она превращалась в 👥, и человек
    // переставал узнавать кнопку настроек.
    // У чужого альбома шестерёнка тоже нужна: в ней живёт «Скрыть из моих
    // подборок» — иначе альбом, которым с тобой поделились, не убрать.
    if (a.can_share || a.can_edit || a.can_hide) {
      var cfg = document.createElement("button");
      cfg.type = "button";
      cfg.className = "albumrow__act";
      cfg.title = "Настройки альбома";
      cfg.textContent = "⚙";
      cfg.addEventListener("click", function (e) {
        e.stopPropagation();
        openAlbumSet(a);
      });
      row.appendChild(cfg);
    }
    // Удаления в строке нет: оно живёт в настройках альбома. В списке на
    // корзину легко попасть пальцем вместо «открыть», а удаляют редко.
    return row;
  }

  /* Шапка названия для папки: «Новый год · 2009» → «Новый год»,
     «Санкт-Петербург, 5–11 августа 2022» → «Санкт-Петербург». Пустая строка —
     в папку не собирать (короткие шапки, цифры, одни эмодзи). Правило одно
     с админкой (admin.js: albumGroupKey) — копия здесь осознанно: файлы грузятся
     на разных страницах, общий модуль ради пятнадцати строк не заводим,
     а расхождение ловится глазами в двух местах сразу. */
  function albumFolderKey(title) {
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

  /* Раскладка альбомов по папкам с сохранением порядка сервера. Одиночка,
     чьё имя целиком совпало с шапкой («Рыбалка» рядом с «Рыбалка · 2»),
     уезжает в ту же папку и встаёт в ней первой. */
  function albumGroups(albums) {
    var groups = [];
    var seen = {};
    albums.forEach(function (a) {
      var key = albumFolderKey(a.title);
      if (!key) { groups.push({ title: "", items: [a] }); return; }
      if (!seen[key]) { seen[key] = { title: key, items: [] }; groups.push(seen[key]); }
      seen[key].items.push(a);
    });
    groups = groups.filter(function (g) {
      if (g.items.length === 1 && seen[g.items[0].title]) {
        seen[g.items[0].title].items.unshift(g.items[0]);
        return false;
      }
      return true;
    });
    return groups;
  }

  function renderAlbums() {
    if (!el.valbums) { return; }
    // пока в поиске есть текст, список показывает результаты — обычная
    // перерисовка их не затирает
    if (state.albumQuery) { return; }
    el.valbums.textContent = "";
    if (el.albumsTitle) {
      el.albumsTitle.textContent = "Альбомы" +
        (state.albums.length ? " · " + state.albums.length : "");
    }
    // Однотипные подборки — в раскрывающиеся папки, свёрнутые по умолчанию
    // (просьба Вовы 01.01). Состояние — один объект «ключ → открыта»:
    // два набора (открытые и закрытые) когда-то уже разъехались.
    state.albumFolders = state.albumFolders || {};
    albumGroups(state.albums).forEach(function (g) {
      if (g.items.length > 1) {
        var open = !!state.albumFolders[g.title];
        var hasActive = g.items.some(function (a) { return a.id === state.album; });
        var head = document.createElement("button");
        head.type = "button";
        head.className = "albumfolder" + (open ? " albumfolder--open" : "") +
          (hasActive ? " albumfolder--active" : "");
        head.title = g.title + " · альбомов: " + g.items.length;
        var car = document.createElement("span");
        car.className = "albumfolder__caret";
        car.textContent = open ? "\u25BE" : "\u25B8";
        var fol = document.createElement("span");
        fol.className = "albumfolder__icon";
        fol.textContent = "📁";
        var nm = document.createElement("span");
        nm.className = "albumfolder__name";
        nm.textContent = g.title;
        var cnt = document.createElement("span");
        cnt.className = "albumfolder__cnt";
        cnt.textContent = g.items.length;
        head.appendChild(car);
        head.appendChild(fol);
        head.appendChild(nm);
        head.appendChild(cnt);
        head.addEventListener("click", function () {
          state.albumFolders[g.title] = !open;
          renderAlbums();
          applyAlbumsFold();
          startAllMarquees();
        });
        el.valbums.appendChild(head);
        if (open) {
          g.items.forEach(function (a) { el.valbums.appendChild(makeAlbumRow(a, true)); });
        }
      } else {
        el.valbums.appendChild(makeAlbumRow(g.items[0], false));
      }
    });
    applyAlbumsFold();
    startAllMarquees();
    if (!state.albums.length) {
      var empty = document.createElement("span");
      empty.className = "albumrow__count";
      empty.textContent = "Подборок пока нет — выделите фото и нажмите «В альбом»";
      el.valbums.appendChild(empty);
    }
  }

  /* «Понял так»: фраза разобрана на человека, время, место и описание.
     Плашка нужна не для красоты — без неё непонятно, почему по запросу
     «Ксюша на море в 2019» в ленте именно эти кадры. */
  var ASK_SEASONS = {
    "12,1,2": "зима", "3,4,5": "весна", "6,7,8": "лето", "9,10,11": "осень"
  };

  function askTime(ask) {
    var out = [];
    if (ask.months && ask.months.length) {
      var key = ask.months.join(",");
      if (ASK_SEASONS[key]) {
        out.push(ASK_SEASONS[key]);
      } else if (ask.months.length === 1) {
        out.push(MONTHS[ask.months[0] - 1]);
      } else {
        out.push("месяцы " + ask.months.join(", "));
      }
    }
    if (ask.years && ask.years.length) {
      out.push(ask.years.join(", "));
    }
    return out.join(" ");
  }

  function renderAsk(ask) {
    if (!el.askbar) { return; }
    el.askbar.textContent = "";
    if (!ask) { el.askbar.hidden = true; return; }
    var chips = [];
    if (ask.person) { chips.push(["person", "👤 " + ask.person]); }
    var when = askTime(ask);
    if (when) { chips.push(["time", "🗓 " + when]); }
    if (ask.place) { chips.push(["place", "📍 " + ask.place]); }
    var rest = (ask.rest || "").trim();
    if (rest) { chips.push(["", "🔎 " + rest]); }
    if (!chips.length) { el.askbar.hidden = true; return; }

    var lead = document.createElement("span");
    lead.className = "askbar__lead";
    lead.textContent = "Понял так:";
    el.askbar.appendChild(lead);
    chips.forEach(function (c) {
      var chip = document.createElement("span");
      chip.className = "askbar__chip" + (c[0] ? (" askbar__chip--" + c[0]) : "");
      chip.textContent = c[1];
      el.askbar.appendChild(chip);
    });
    // крестик не «спрятать плашку», а вернуть всю ленту: скрытая плашка при
    // живом фильтре — это худший вариант, человек не поймёт, куда делись фото
    var x = document.createElement("button");
    x.type = "button";
    x.className = "askbar__x";
    x.title = "Сбросить поиск";
    x.setAttribute("aria-label", "Сбросить поиск");
    x.textContent = "✕";
    x.addEventListener("click", function () {
      state.q = "";
      el.search.value = "";
      renderAsk(null);
      refreshAll();
    });
    el.askbar.appendChild(x);
    el.askbar.hidden = false;
  }

  function openAlbum(id, title) {
    state.album = id;
    state.albumTitle = title || "";
    state.dir = "";
    state.q = "";
    state.kind = "";
    state.year = "";
    state.month = "";
    el.search.value = "";
    syncKindSeg();
    exitSelect();
    refreshAll();
    loadAlbums();
    scrollToFeed();
  }

  /* Полка альбомов длинная: человек тапает альбом в самом её низу, а лента
     остаётся там, где была, — и первое, что он видит, это конец списка
     альбомов, а не фотографии. Поднимаем страницу к фильтрам и датам. */
  function scrollToFeed() {
    // Прокручивается не страница, а колонка .content: у неё overflow-y.
    var scroller = document.querySelector(".content");
    var anchor = document.getElementById("timeline") ||
      document.getElementById("crumbs");
    if (!scroller || !anchor) { return; }
    var top = anchor.getBoundingClientRect().top -
      scroller.getBoundingClientRect().top + scroller.scrollTop;
    scroller.scrollTo({ top: Math.max(top - 8, 0), behavior: "smooth" });
  }

  function closeAlbum() {
    if (!state.album) { return; }
    state.album = null;
    state.albumTitle = "";
    exitSelect();
    refreshAll();
    loadAlbums();
  }

  /* ------------------------------------------------------------ выделение */
  // Кружок на плитке (как в Google Фото) включает режим; дальше клик по плитке
  // переключает отметку. Esc — выйти, Ctrl+A — выбрать всё загруженное.
  function itemById(id) {
    for (var i = 0; i < state.items.length; i++) {
      if (state.items[i].id === id) { return state.items[i]; }
    }
    return null;
  }

  function selectedIds() {
    var out = [];
    for (var k in state.selected) {
      if (Object.prototype.hasOwnProperty.call(state.selected, k)) {
        out.push(parseInt(k, 10));
      }
    }
    return out;
  }

  function enterSelect() {
    if (state.selecting) { return; }
    state.selecting = true;
    document.body.classList.add("selecting");
    el.selbar.hidden = false;
    syncSelBar();
  }

  function exitSelect() {
    state.selecting = false;
    state.selected = {};
    document.body.classList.remove("selecting");
    if (el.selbar) { el.selbar.hidden = true; }
    redrawSelection();
  }

  function redrawSelection() {
    for (var id in tileNodes) {
      if (!Object.prototype.hasOwnProperty.call(tileNodes, id)) { continue; }
      tileNodes[id].classList.toggle("tile--checked", !!state.selected[id]);
    }
  }

  function toggleSel(id) {
    var item = itemById(id);
    if (!item) { return; }
    if (state.selected[id]) { delete state.selected[id]; }
    else { state.selected[id] = item; }
    redrawSelection();
    syncSelBar();
  }

  function selectAllItems() {
    state.items.forEach(function (p) { state.selected[p.id] = p; });
    redrawSelection();
    syncSelBar();
  }

  function syncSelBar() {
    if (!el.selbar) { return; }
    var n = selectedIds().length;
    el.selCount.textContent = "Выбрано: " + n;
    var none = n === 0;
    el.selAll.textContent = (n > 0 && n >= state.items.length) ? "Снять все" : "Все";
    el.selAdd.disabled = none;

    var alb = currentAlbum();
    el.selRemove.hidden = !(alb && alb.can_edit);
    el.selRemove.disabled = none;

    // Право может быть не общим, а «на свои файлы»: смотрим на выбранные.
    var anyHide = state.canHide, anyDelete = state.canDelete;
    for (var sk in state.selected) {
      if (!Object.prototype.hasOwnProperty.call(state.selected, sk)) { continue; }
      if (state.selected[sk].can_hide) { anyHide = true; }
      if (state.selected[sk].can_delete) { anyDelete = true; }
    }
    el.selHide.hidden = !anyHide;
    el.selDelete.hidden = !anyDelete;
    el.selHide.disabled = none;
    el.selDelete.disabled = none;
    if (anyHide) {
      var allHidden = n > 0;
      for (var k in state.selected) {
        if (!Object.prototype.hasOwnProperty.call(state.selected, k)) { continue; }
        if (!state.selected[k].hidden) { allHidden = false; break; }
      }
      el.selHide.textContent = allHidden ? "Показать" : "Скрыть";
    }
  }

  function runSelHide() {
    var ids = selectedIds();
    if (!ids.length) { return; }
    // Скрываем только то, на что есть право: сервер остальное всё равно отвергнет
    ids = ids.filter(function (id) {
      var it = itemById(id);
      return state.canHide || (it && it.can_hide);
    });
    if (!ids.length) { return; }
    var allHidden = true;
    ids.forEach(function (id) {
      var it = itemById(id);
      if (it && !it.hidden) { allHidden = false; }
    });
    var on = !allHidden;
    postJson("/api/admin/photos/hide", { ids: ids, on: on }).then(function (d) {
      (d.ids || ids).forEach(function (id) {
        var it = itemById(id);
        if (it) { it.hidden = !!d.hidden; }
      });
      if (d.errors && d.errors.length) {
        flash("Не всё получилось: ошибок " + d.errors.length);
      } else {
        flash((d.hidden ? "Скрыто: " : "Снова видно: ") + (d.count || ids.length));
      }
      exitSelect();
      redrawGrid();
      loadAlbums();
    }).catch(function (e) {
      flash("Не удалось скрыть: " + e.message);
    });
  }

  function runSelDelete() {
    var ids = selectedIds();
    if (!ids.length) { return; }
    // Как и со скрытием: удаляем только то, на что есть право у этого человека.
    ids = ids.filter(function (id) {
      var it = itemById(id);
      return state.canDelete || (it && it.can_delete);
    });
    if (!ids.length) { return; }
    var single = ids.length === 1 ? itemById(ids[0]) : null;
    askConfirm({
      title: ids.length === 1 ? "Удалить файл?" : "Удалить файлы: " + ids.length + "?",
      text: single ? single.name : "Файлы уедут в корзину на сервере",
      yes: "Удалить",
      onYes: function () {
        el.confirmYes.disabled = true;
        el.confirmHint.className = "confirm__hint";
        el.confirmHint.textContent = "Удаляю…";
        postJson("/api/admin/photos/delete", { ids: ids }).then(function (d) {
          closeConfirm();
          var gone = d.ids || ids;
          gone.forEach(function (id) { removeItemLocally(id, true); });
          exitSelect();
          redrawGrid();
          flash("Удалено: " + (d.deleted || gone.length));
          loadAlbums();
          loadFolders();
          loadTimeline();
        }).catch(function (e) {
          el.confirmYes.disabled = false;
          el.confirmHint.className = "confirm__hint confirm__hint--err";
          el.confirmHint.textContent = "Не удалось удалить: " + e.message;
        });
      }
    });
  }

  function runSelRemove() {
    var alb = currentAlbum();
    var ids = selectedIds();
    if (!alb || !ids.length) { return; }
    postJson("/api/valbums/remove", { id: alb.id, ids: ids }).then(function (d) {
      exitSelect();
      flash("Убрано из альбома: " + (d.removed || ids.length));
      loadAlbums();
      loadPhotos(true);
      loadTimeline();
    }).catch(function (e) {
      flash("Не удалось убрать: " + e.message);
    });
  }

  function albumSetHint(text, kind) {
    if (!el.albumSetHint) { return; }
    el.albumSetHint.textContent = text || "";
    el.albumSetHint.className = "share__hint" + (kind ? " share__hint--" + kind : "");
  }

  /**
   * Спрятать чужой альбом у себя или вернуть его. Скрытие личное и обратимое:
   * сервер держит строку в album_hidden, права и сам альбом не меняются.
   */
  function hideAlbum(a, on, done) {
    postJson("/api/valbums/hide", { id: a.id, on: on }).then(function () {
      if (done) { done(true); }
      loadAlbums().then(renderHiddenAlbums);
      notice(on ? "Альбом скрыт — вернуть можно в настройках"
                 : "Альбом снова в подборках");
    }).catch(function (e) {
      if (done) { done(false); }
      notice("Не получилось: " + e.message);
    });
  }

  function openAlbumSet(a) {
    state.albumSet = a;
    var own = !!a.can_edit;
    el.albumSetTitle.textContent = a.title;
    el.albumSetTitle.classList.add("marquee");
    if (el.albumSetName) { el.albumSetName.value = a.title; }
    el.albumSetAll.checked = !!a.visible_all;
    el.albumSetAll.disabled = false;
    // Чужой альбом: переименовывать и раздавать его нельзя, зато можно
    // спрятать у себя. Свой — наоборот, прятать нечего.
    if (el.albumSetNameField) { el.albumSetNameField.hidden = !own; }
    if (el.albumSetAllRow) { el.albumSetAllRow.hidden = !own; }
    if (el.albumSetHide) { el.albumSetHide.hidden = !a.can_hide; }
    // пояснения спрятаны под «i» и при открытии диалога снова закрыты
    if (el.albumHideNote) { el.albumHideNote.hidden = true; }
    if (el.albumGuestNote) { el.albumGuestNote.hidden = true; }
    if (el.albumGuest) { el.albumGuest.hidden = !own; }
    if (el.albumSetDel) { el.albumSetDel.hidden = !a.can_edit; }
    if (el.albumSetNote) { el.albumSetNote.hidden = true; }
    if (el.albumSetInfo) { el.albumSetInfo.setAttribute("aria-expanded", "false"); }
    albumSetHint("");
    loadGuestLinks(a);
    el.albumSetDlg.hidden = false;
    // мерить можно только когда диалог уже видим
    requestAnimationFrame(function () { startMarquee(el.albumSetTitle); });
  }


  /* ------------------------------------------- гостевая ссылка на альбом */
  // Ссылка живёт только в базе: строку удалили — ссылка мертва.
  // Срок и пароль выбираются один раз, чужую ссылку поменять нельзя.
  function guestHint(text, kind) {
    if (!el.albumGuestHint) { return; }
    el.albumGuestHint.textContent = text || "";
    el.albumGuestHint.className = "share__hint" +
      (kind ? " share__hint--" + kind : "");
  }

  function guestDaysText(exp) {
    if (!exp) { return "бессрочно"; }
    var left = exp - Date.now() / 1000;
    if (left <= 0) { return "истекла"; }
    var days = Math.round(left / 86400);
    if (days < 1) { return "меньше суток"; }
    if (days === 1) { return "ещё сутки"; }
    return "ещё " + days + " дн.";
  }

  function guestRow(link) {
    var row = document.createElement("div");
    row.className = "guestlink__row";

    var main = document.createElement("div");
    main.className = "guestlink__main";
    var url = document.createElement("div");
    url.className = "guestlink__url";
    url.textContent = link.url;
    url.title = link.url;
    var meta = document.createElement("div");
    meta.className = "guestlink__meta";
    var bits = [guestDaysText(link.expires)];
    if (link.password) { bits.push("с паролем"); }
    bits.push(link.upload ? "можно загружать" : "только просмотр");
    if (link.views) { bits.push("открыли " + link.views + " раз"); }
    if (link.uploads) { bits.push("загружено " + link.uploads); }
    meta.textContent = bits.join(" · ");
    main.appendChild(url);
    main.appendChild(meta);

    var copy = document.createElement("button");
    copy.type = "button";
    copy.className = "guestlink__act";
    copy.textContent = "Копировать";
    copy.addEventListener("click", function () {
      copyText(link.url).then(function (ok) {
        guestHint(ok ? "Ссылка скопирована" : "Не удалось скопировать", ok ? "" : "err");
      });
    });

    var kill = document.createElement("button");
    kill.type = "button";
    kill.className = "guestlink__act guestlink__act--del";
    kill.textContent = "Отозвать";
    kill.addEventListener("click", function () {
      kill.disabled = true;
      postJson("/api/admin/album/link/revoke", { token: link.token })
        .then(function () {
          row.parentNode && row.parentNode.removeChild(row);
          guestHint("Ссылка отозвана");
        })
        .catch(function (e) {
          kill.disabled = false;
          guestHint("Не удалось: " + e.message, "err");
        });
    });

    row.appendChild(main);
    row.appendChild(copy);
    row.appendChild(kill);
    return row;
  }

  function renderGuestLinks(items) {
    if (!el.albumGuestList) { return; }
    el.albumGuestList.textContent = "";
    if (!items || !items.length) {
      var none = document.createElement("div");
      none.className = "guestlink__none";
      none.textContent = "Ссылок пока нет";
      el.albumGuestList.appendChild(none);
      return;
    }
    for (var i = 0; i < items.length; i++) {
      el.albumGuestList.appendChild(guestRow(items[i]));
    }
  }

  function loadGuestLinks(a) {
    if (!el.albumGuestList) { return; }
    el.albumGuestList.textContent = "Загрузка…";
    guestHint("");
    api("/api/admin/album/link?album_id=" + encodeURIComponent(a.id))
      .then(function (d) { renderGuestLinks((d && d.items) || []); })
      .catch(function (e) {
        el.albumGuestList.textContent = "";
        guestHint("Не удалось загрузить ссылки: " + e.message, "err");
      });
  }

  function createGuestLink() {
    var a = state.albumSet;
    if (!a) { return; }
    var body = {
      album_id: a.id,
      days: parseInt((el.albumGuestDays && el.albumGuestDays.value) || "7", 10),
      upload: !!(el.albumGuestUp && el.albumGuestUp.checked)
    };
    var pwd = (el.albumGuestPwd && el.albumGuestPwd.value || "").trim();
    if (pwd) { body.password = pwd; }
    if (el.albumGuestMake) { el.albumGuestMake.disabled = true; }
    guestHint("Создаю…");
    postJson("/api/admin/album/link", body).then(function (d) {
      if (el.albumGuestMake) { el.albumGuestMake.disabled = false; }
      if (el.albumGuestPwd) { el.albumGuestPwd.value = ""; }
      // список перерисовывается и сам гасит подсказку — пишем её после
      loadGuestLinks(a);
      guestHint("Ссылка готова — её можно отправлять");
      // сразу в буфер: почти всегда её тут же кому-то пересылают
      if (d && d.url) { copyText(d.url); }
    }).catch(function (e) {
      if (el.albumGuestMake) { el.albumGuestMake.disabled = false; }
      guestHint("Не удалось: " + e.message, "err");
    });
  }

  function closeAlbumSet() {
    if (el.albumSetDlg) { el.albumSetDlg.hidden = true; }
    state.albumSet = null;
  }

  // Имя альбома сохраняется само, как остальные настройки: 900 мс после конца
  // ввода. Ответ сервера — единственная правда: он же проверяет уникальность.
  var albumNameTimer = null;

  function deleteFromSettings() {
    var a = state.albumSet;
    if (!a) { return; }
    closeAlbumSet();
    askDeleteAlbum(a);
  }

  function toggleAlbumNote() {
    if (!el.albumSetNote) { return; }
    var show = el.albumSetNote.hidden;
    el.albumSetNote.hidden = !show;
    if (el.albumSetInfo) { el.albumSetInfo.setAttribute("aria-expanded", show ? "true" : "false"); }
  }

  function saveAlbumTitle(value) {
    var a = state.albumSet;
    if (!a) { return; }
    var title = (value || "").trim();
    if (!title) {
      albumSetHint("Название не может быть пустым", "err");
      return;
    }
    if (title === a.title) { albumSetHint(""); return; }
    albumSetHint("Сохраняю…");
    postJson("/api/valbums/rename", { id: a.id, title: title }).then(function (d) {
      a.title = (d && d.title) || title;
      el.albumSetTitle.textContent = a.title;
      requestAnimationFrame(function () { startMarquee(el.albumSetTitle); });
      albumSetHint("Сохранено");
      if (String(state.album) === String(a.id)) {
        state.albumTitle = a.title;
        renderCrumbs();
      }
      loadAlbums();
    }).catch(function (e) {
      albumSetHint("Не удалось: " + e.message, "err");
    });
  }

  function saveAlbumShare(on) {
    var a = state.albumSet;
    if (!a) { return; }
    el.albumSetAll.disabled = true;
    albumSetHint("Сохраняю…");
    postJson("/api/valbums/share", { id: a.id, on: on }).then(function () {
      a.visible_all = on;
      el.albumSetAll.disabled = false;
      albumSetHint("");
      loadAlbums();
      flash(on ? "Альбом открыт всем" : "Альбом снова только ваш");
    }).catch(function (e) {
      el.albumSetAll.disabled = false;
      el.albumSetAll.checked = !on;
      albumSetHint("Не удалось: " + e.message, "err");
    });
  }

  function askDeleteAlbum(a) {
    askConfirm({
      title: "Удалить альбом?",
      text: "«" + a.title + "» · файлов: " + fmtNum(a.count || 0) +
        ". Сами файлы останутся на диске.",
      yes: "Удалить",
      onYes: function () {
        el.confirmYes.disabled = true;
        el.confirmHint.className = "confirm__hint";
        el.confirmHint.textContent = "Удаляю…";
        postJson("/api/valbums/delete", { id: a.id }).then(function () {
          closeConfirm();
          flash("Альбом удалён");
          if (state.album === a.id) {
            state.album = null;
            state.albumTitle = "";
            refreshAll();
          }
          loadAlbums();
        }).catch(function (e) {
          el.confirmYes.disabled = false;
          el.confirmHint.className = "confirm__hint confirm__hint--err";
          el.confirmHint.textContent = "Не удалось: " + e.message;
        });
      }
    });
  }

  /* ------------------------------------------------- выбор альбома из пачки */
  function albumHint(text, kind) {
    if (!el.albumHint) { return; }
    el.albumHint.textContent = text || "";
    el.albumHint.className = "share__hint" + (kind ? " share__hint--" + kind : "");
  }

  function openAlbumPicker() {
    el.albumTitle.value = "";
    el.albumShared.checked = false;
    el.albumSharedBox.hidden = !state.isAdmin;
    el.albumCreate.disabled = false;
    albumHint("");
    renderPick();
    el.albumDlg.hidden = false;
    // фокус в поле — как в мобилке: окно только что раскрылось,
    // поэтому ставим его следующим тиком, иначе браузер его теряет
    setTimeout(function () { el.albumTitle.focus(); }, 30);
  }

  function closeAlbumDlg() {
    if (el.albumDlg) { el.albumDlg.hidden = true; }
  }

  function renderPick() {
    el.albumPick.textContent = "";
    // добавлять можно только в те альбомы, которые человек вправе менять
    var list = state.albums.filter(function (a) { return a.can_edit; });
    if (!list.length) {
      var e = document.createElement("div");
      e.className = "albumpick__empty";
      e.textContent = "Пока нет альбомов, куда вы можете добавлять.";
      el.albumPick.appendChild(e);
      return;
    }
    list.forEach(function (a) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "albumpick__item" +
        (state.album === a.id ? " albumpick__item--on" : "");
      var nm = document.createElement("span");
      nm.className = "albumpick__name";
      nm.textContent = a.title;
      var mt = document.createElement("span");
      mt.className = "albumpick__meta";
      mt.textContent = fmtNum(a.count || 0) + " файлов" + (a.shared ? " · общий" : "");
      b.appendChild(nm);
      b.appendChild(mt);
      b.addEventListener("click", function () { addToAlbum(a); });
      el.albumPick.appendChild(b);
    });
  }

  function addToAlbum(a) {
    var ids = selectedIds();
    if (!ids.length) { closeAlbumDlg(); return; }
    el.albumCreate.disabled = true;
    postJson("/api/valbums/add", { id: a.id, ids: ids }).then(function (d) {
      closeAlbumDlg();
      exitSelect();
      var msg = "Добавлено в «" + a.title + "»: " + (d.added || 0);
      if (d.skipped) { msg += " · пропущено " + d.skipped; }
      flash(msg);
      loadAlbums();
      if (state.album === a.id) { loadPhotos(true); }
    }).catch(function (e) {
      el.albumCreate.disabled = false;
      albumHint("Не удалось добавить: " + e.message, "err");
    });
  }

  function createAlbum() {
    var title = (el.albumTitle.value || "").trim();
    if (!title) {
      albumHint("Введите название", "err");
      el.albumTitle.focus();
      return;
    }
    // Двух альбомов с одинаковым именем быть не должно: в полке их не различить.
    // Сервер тоже проверяет (на случай гонки), но ответ ждать незачем.
    var dup = state.albums.filter(function (a) {
      return (a.title || "").trim().toLowerCase() === title.toLowerCase();
    })[0];
    if (dup) {
      albumHint("Альбом «" + dup.title + "» уже есть — введите другое имя", "err");
      el.albumTitle.focus();
      return;
    }
    el.albumCreate.disabled = true;
    albumHint("Создаю…");
    postJson("/api/valbums/create", { title: title, shared: !!el.albumShared.checked })
      .then(function (d) {
        el.albumCreate.disabled = false;
        var alb = d.album;
        if (!alb) {
          albumHint("Альбом создан, но сервер не вернул его — обновите страницу", "err");
          loadAlbums();
          return;
        }
        var ids = selectedIds();
        if (ids.length) {
          addToAlbum(alb);
        } else {
          closeAlbumDlg();
          openAlbum(alb.id, alb.title);
        }
      })
      .catch(function (e) {
        el.albumCreate.disabled = false;
        albumHint("Не удалось создать: " + e.message, "err");
      });
  }

  /* ------------------------------------------------ доступ к альбому (админ) */
  function accessHint(text, kind) {
    if (!el.accessHint) { return; }
    el.accessHint.textContent = text || "";
    el.accessHint.className = "share__hint" + (kind ? " share__hint--" + kind : "");
  }

  function closeAccess() {
    if (el.accessDlg) { el.accessDlg.hidden = true; }
  }

  function openAccess(a) {
    if (!state.isAdmin) { return; }
    el.accessTitle.textContent = "Доступ: " + a.title;
    el.accessList.textContent = "";
    accessHint("");
    el.accessDlg.hidden = false;
    // Пояснение сверху. Пустой список галочек у альбома, который «открыт всем»
    // или вообще общий, читается как «доступа не выдавали, а видят все» —
    // именно так этот баг и нашли (31.12).
    if (a.shared || a.visible_all) {
      var note = document.createElement("div");
      note.className = "share__hint";
      note.style.whiteSpace = "normal";
      note.style.marginBottom = "8px";
      note.textContent = a.shared
        ? "Общий альбом: виден всем вошедшим, галочки не нужны."
        : "Открыт всем: владелец разрешил смотреть его каждому пользователю.";
      el.accessList.appendChild(note);
    }
    api("/api/admin/users").then(function (d) {
      // админ и так видит всё — галочка ему не нужна
      var users = (d.users || []).filter(function (u) { return !u.is_admin; });
      var granted = {};
      (a.user_ids || []).forEach(function (id) { granted[id] = true; });
      if (!users.length) {
        var e = document.createElement("div");
        e.className = "albumpick__empty";
        e.textContent = "Кроме админа пользователей нет.";
        el.accessList.appendChild(e);
        return;
      }
      users.forEach(function (u) {
        var lab = document.createElement("label");
        lab.className = "albumpick__item";
        var cb = document.createElement("input");
        cb.type = "checkbox";
        cb.checked = !!granted[u.id];
        cb.style.accentColor = "var(--accent)";
        var nm = document.createElement("span");
        nm.className = "albumpick__name";
        nm.textContent = u.username;
        var mt = document.createElement("span");
        mt.className = "albumpick__meta";
        mt.textContent = u.albums_only ? "только альбомы" : "";
        lab.appendChild(cb);
        lab.appendChild(nm);
        lab.appendChild(mt);
        cb.addEventListener("change", function () {
          cb.disabled = true;
          postJson("/api/valbums/access", { id: a.id, user_id: u.id, on: cb.checked })
            .then(function (r) {
              a.user_ids = r.user_ids || [];
              accessHint(cb.checked ? "Доступ выдан" : "Доступ отозван", "ok");
            })
            .catch(function (e) {
              cb.checked = !cb.checked;
              accessHint("Не удалось: " + e.message, "err");
            })
            .then(function () { cb.disabled = false; });
        });
        el.accessList.appendChild(lab);
      });
    }).catch(function (e) {
      accessHint("Список пользователей недоступен: " + e.message, "err");
    });
  }

  /* -------------------------------------------------------------- crumbs */
  /* Домик синий только когда показана главная: ни папки, ни альбома, ни
     поиска, ни года, ни места. Иначе это просто выход наверх. */
  function syncHomeBtn() {
    if (!el.homeBtn) { return; }
    var home = !state.dir && !state.album && !state.q && !state.kind &&
      !state.year && !state.month && !state.day && !state.place && !state.similar;
    if (home) { el.homeBtn.classList.add("brand__logo--on"); }
    else { el.homeBtn.classList.remove("brand__logo--on"); }
  }

  function renderCrumbs() {
    syncHomeBtn();
    el.crumbs.textContent = "";
    var root = document.createElement("button");
    root.type = "button";
    // Имя всего собрания — «Фото и видео» у всех: «Всё» и путалось с админским
    // «Все» (то же, но со спрятанным), и требовало буквы ё.
    root.textContent = "Фото и видео";
    root.addEventListener("click", function () {
      state.dir = "";
      state.album = null;
      state.albumTitle = "";
      state.similar = "";
      state.similarName = "";
      refreshAll();
    });
    el.crumbs.appendChild(root);

    // «Похожие на …» — состояние, а не фильтр: крестик возвращает всю ленту
    if (state.similar) {
      var sSep = document.createElement("span");
      sSep.textContent = "›";
      el.crumbs.appendChild(sSep);
      var sBtn = document.createElement("button");
      sBtn.type = "button";
      sBtn.className = "crumbs__cur";
      sBtn.textContent = "Похожие на «" + (state.similarName || "фото") + "» ✕";
      sBtn.title = "Показать всё";
      sBtn.addEventListener("click", exitSimilar);
      el.crumbs.appendChild(sBtn);
    }

    // место: отдельная крошка с крестиком — видно, почему лента сузилась
    if (state.place) {
      var plSep = document.createElement("span");
      plSep.textContent = "›";
      el.crumbs.appendChild(plSep);
      var plBtn = document.createElement("button");
      plBtn.type = "button";
      plBtn.className = "crumbs__cur";
      plBtn.textContent = "📍 " + state.place + " ✕";
      plBtn.title = "Показать всё";
      plBtn.addEventListener("click", function () {
        state.place = "";
        state.items = [];
        state.offset = 0;
        refreshAll();
      });
      el.crumbs.appendChild(plBtn);
    }

    // открытый альбом: имя в крошках и крестик, чтобы вернуться к общей ленте
    if (state.album) {
      var alSep = document.createElement("span");
      alSep.textContent = "›";
      el.crumbs.appendChild(alSep);
      var alBtn = document.createElement("button");
      alBtn.type = "button";
      alBtn.className = "crumbs__album";
      alBtn.textContent = "🖼 " + (state.albumTitle || "Альбом");
      el.crumbs.appendChild(alBtn);
      var alX = document.createElement("button");
      alX.type = "button";
      alX.className = "crumbs__x";
      alX.textContent = "✕";
      alX.title = "Выйти из альбома";
      alX.setAttribute("aria-label", "Выйти из альбома");
      alX.addEventListener("click", closeAlbum);
      el.crumbs.appendChild(alX);
    }

    if (state.dir) {
      // Крошки были обрезаны до последнего каталога — «откуда пришёл» терялось.
      // Теперь вся цепочка; первые две части пути технические (photos и точка
      // монтирования), их не показываем: человек мыслит именами своих папок.
      // Длинную цепочку подрезаем с начала: «… › phone › 2026 › 11».
      var nodes = [];
      var acc = "";
      state.dir.split("/").filter(Boolean).forEach(function (p, i) {
        acc += "/" + p;
        if (i >= 2) { nodes.push({ name: p, path: acc }); }
      });
      var shown = nodes.length > 3 ? nodes.slice(-3) : nodes;
      if (nodes.length > shown.length) {
        var dots = document.createElement("span");
        dots.textContent = "…";
        el.crumbs.appendChild(dots);
      }
      shown.forEach(function (node, i) {
        var sep = document.createElement("span");
        sep.textContent = "›";
        el.crumbs.appendChild(sep);
        var btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = node.name;
        if (i === shown.length - 1) { btn.className = "crumbs__cur"; }
        btn.addEventListener("click", function () {
          state.dir = node.path;
          state.year = "";
          state.month = "";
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

    if (state.day) {
      var sepD = document.createElement("span");
      sepD.textContent = "›";
      el.crumbs.appendChild(sepD);
      var dBtn = document.createElement("button");
      dBtn.type = "button";
      dBtn.className = "crumbs__cur";
      dBtn.textContent = dayLabel(state.day) + " ✕";
      dBtn.title = "Показать всё";
      dBtn.addEventListener("click", function () {
        state.day = "";
        state.year = "";
        state.month = "";
        refreshAll();
      });
      el.crumbs.appendChild(dBtn);
    }
  }

  // «Избранное» и «Скрытые» — не kind, а отдельные флаги: там и фото, и видео,
  // одной колонкой kind их не выразить.
  function kindQuery() {
    if (state.kind === "fav") { return "fav=1"; }
    if (state.kind === "hidden") { return "hidden=1"; }
    if (state.kind === "notes") { return "notes=1"; }
    if (state.kind === "photo" || state.kind === "video") {
      return "kind=" + encodeURIComponent(state.kind);
    }
    // kind=all — «Всё» с показом спрятанного (сервер отдаёт это только админу);
    // пустой kind — «Фото и видео»: обычная лента без скрытых.
    if (state.kind === "all") { return "scope=all"; }
    return "";
  }

  function fmtNum(n) {
    return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  }

  /* --------------------------------------------------------- «В этот день» */
  // Полка воспоминаний живёт только на «чистой» главной: во время поиска,
  // папки, года или альбома она была бы шумом и вдобавок не соответствовала
  // бы фильтру.
  function memsVisible() {
    if (state.place) { return false; }
    return !state.dir && !state.q && !state.album && !state.year &&
      !state.month && !state.day && !state.kind && !state.similar;
  }

  function loadMemories() {
    if (!viewPrefs().mems || !memsVisible()) { el.mems.hidden = true; return; }
    api("/api/memories?tz=" + tzOffset()).then(function (data) {
      renderMemories(data);
    }).catch(function () { el.mems.hidden = true; });
  }

  /* ------------------------------------------------- «Собрать альбом?» */
  // Чипсы событий живут там же, где полка воспоминаний: только на чистой
  // главной. Во время поиска или в папке предложение «собрать альбом»
  // относится не к тому, что человек видит, — это было бы враньём.
  function loadEvents() {
    if (!viewPrefs().events) {
      el.evstrip.hidden = true;
      el.evstrip.textContent = "";
      return;
    }
    if (!memsVisible()) {
      el.evstrip.hidden = true;
      el.evstrip.textContent = "";
      return;
    }
    // tz: праздник и день рождения — это дата на стене, а не UTC
    // 20, а не 5: полка теперь листается свайпом, и человек сам решает,
    // сколько подборок просмотреть. Сервер считает их всё равно все.
    api("/api/events/suggest?limit=20&tz=" + tzOffset()).then(function (data) {
      renderEvents(data);
    }).catch(function () { el.evstrip.hidden = true; });
  }

  function renderEvents(data) {
    var list = (data && data.events) || [];
    el.evstrip.textContent = "";
    if (!list.length) { el.evstrip.hidden = true; return; }

    var open = evPref();
    el.evstrip.className = "evstrip" + (open ? "" : " evstrip--closed");

    var head = document.createElement("div");
    head.className = "evstrip__head";
    var htitle = document.createElement("div");
    htitle.className = "evstrip__title";
    htitle.textContent = "Собрать альбом?";
    head.appendChild(htitle);

    var ctl = document.createElement("div");
    ctl.className = "bandctl";

    if (!open) {
      // свёрнуто: только счётчик и шеврон, тап по шапке разворачивает
      var chev = document.createElement("span");
      chev.className = "evstrip__chev";
      chev.textContent = "▸ " + fmtNum(list.length);
      ctl.appendChild(chev);
      // Крестик остаётся и в свёрнутом виде: раньше он пропадал вместе с
      // полкой, и убрать блок, не разворачивая его, было нельзя.
      ctl.appendChild(mkClose());
      head.appendChild(ctl);
      head.addEventListener("click", function () {
        saveEvPref(true);
        renderEvents(data);
      });
      el.evstrip.appendChild(head);
      el.evstrip.hidden = false;
      return;
    }

    // Сворачивает не кнопка, а тап по самой шапке: минус рядом с крестиком
    // читался как второй способ убрать блок, и человек путался, что из них
    // «совсем». Один жест — одно место на экране.
    head.addEventListener("click", function () {
      saveEvPref(false);
      renderEvents(data);
    });

    function mkClose() {
      var close = document.createElement("button");
      close.type = "button";
      close.className = "bandbtn";
      close.textContent = "✕";
      close.title = "Скрыть предложения";
      close.setAttribute("aria-label", "Скрыть «Собрать альбом?»");
      close.addEventListener("click", function (e) {
        e.stopPropagation();
        // закрытие = галочка в настройках снимается: иначе блок вернулся бы
        // после перезагрузки, и человек не понял бы, почему
        var p = viewPrefs();
        p.events = false;
        saveViewPrefs(p);
        if (el.prefEvents) { el.prefEvents.checked = false; }
        el.evstrip.hidden = true;
        el.evstrip.textContent = "";
        notice("Вернуть можно в настройках");
      });
      return close;
    }

    ctl.appendChild(mkClose());
    head.appendChild(ctl);
    el.evstrip.appendChild(head);

    var row = document.createElement("div");
    row.className = "evstrip__row";
    for (var i = 0; i < list.length; i++) {
      row.appendChild(evChip(list[i]));
    }
    el.evstrip.appendChild(row);
    el.evstrip.hidden = false;
    // ширины появились только сейчас — меряем после вставки в документ
    setTimeout(function () { startAllMarquees(el.evstrip); }, 30);
  }

  function evChip(ev) {
    var card = document.createElement("div");
    card.className = "evchip";

    var img = document.createElement("img");
    img.className = "evchip__img";
    img.loading = "lazy";
    img.alt = "";
    if (ev.cover) { img.src = ev.cover; }
    card.appendChild(img);

    var body = document.createElement("div");
    body.className = "evchip__body";

    var title = document.createElement("div");
    // Название события — это и есть название будущего альбома: «Санкт-Петербург,
    // 10 августа 2022» в 200 px обрезалось до «Санкт-Петербург, 10 ав…».
    title.className = "evchip__title marquee";
    title.textContent = ev.title;
    body.appendChild(title);

    var sub = document.createElement("div");
    sub.className = "evchip__sub";
    sub.textContent = fmtNum(ev.photos) + " фото" +
      (ev.videos ? " · " + fmtNum(ev.videos) + " видео" : "");
    body.appendChild(sub);

    var act = document.createElement("div");
    act.className = "evchip__act";

    var yes = document.createElement("button");
    yes.type = "button";
    yes.className = "evchip__yes";
    yes.textContent = "Собрать";
    var no = document.createElement("button");
    no.type = "button";
    no.className = "evchip__no";
    no.textContent = "Не надо";
    act.appendChild(yes);
    act.appendChild(no);
    body.appendChild(act);
    card.appendChild(body);

    function busy(on) {
      yes.disabled = on;
      no.disabled = on;
    }

    yes.addEventListener("click", function () {
      busy(true);
      postJson("/api/events/accept", { key: ev.key }).then(function (d) {
        card.parentNode && card.parentNode.removeChild(card);
        flash("Готово: альбом «" + d.title + "» · " + fmtNum(d.added) + " файлов");
        loadAlbums();
        loadEvents();
      }).catch(function (e) {
        busy(false);
        flash("Не получилось: " + e.message);
      });
    });

    // «Не надо» — не удаляет ничего, только просьба больше не предлагать.
    no.addEventListener("click", function () {
      busy(true);
      postJson("/api/events/skip", { key: ev.key }).then(function () {
        card.parentNode && card.parentNode.removeChild(card);
        if (!el.evstrip.querySelector(".evchip")) { el.evstrip.hidden = true; }
      }).catch(function () { busy(false); });
    });

    return card;
  }

  function openMemoryDay(day, year) {
    state.day = day || "";
    state.year = year ? String(year) : "";
    state.month = "";
    refreshAll();
  }

  /**
   * «Сколько лет назад» по-русски: 1 год, 2 года, 3 года, 4 года, 5 лет …
   *
   * Сокращение «г.» экономит два символа, но читается как дата, а не как
   * «столько-то лет назад». Исключение 11–14 — «лет», хотя последняя цифра 1–4.
   */
  function agoLabel(n) {
    var num = Math.abs(parseInt(n, 10) || 0);
    var tail = num % 100;
    var word;
    if (tail >= 11 && tail <= 14) {
      word = "лет";
    } else if (num % 10 === 1) {
      word = "год";
    } else if (num % 10 >= 2 && num % 10 <= 4) {
      word = "года";
    } else {
      word = "лет";
    }
    return num + " " + word + " назад";
  }

  /** Крестик полки «В этот день»: убирает блок и снимает галочку в настройках. */
  function memsCloseBtn() {
    var close = document.createElement("button");
    close.type = "button";
    close.className = "bandbtn";
    close.textContent = "✕";
    close.title = "Скрыть блок";
    close.setAttribute("aria-label", "Скрыть «В этот день»");
    close.addEventListener("click", function (e) {
      e.stopPropagation();
      var p = viewPrefs();
      p.mems = false;
      saveViewPrefs(p);
      if (el.prefMems) { el.prefMems.checked = false; }
      el.mems.hidden = true;
      el.mems.textContent = "";
      notice("Вернуть можно в настройках");
    });
    return close;
  }

  function renderMemories(data) {
    var years = (data && data.years) || [];
    el.mems.textContent = "";
    if (!years.length) { el.mems.hidden = true; return; }

    var closed = !state.memsOpen;
    el.mems.className = "mems" + (closed ? " mems--closed" : "");

    var head = document.createElement("div");
    head.className = "mems__head";
    var title = document.createElement("div");
    title.className = "mems__title";
    title.textContent = "В этот день · " + dayLabel(data.day);
    head.appendChild(title);

    if (closed) {
      // свёрнуто: одна строка, счётчик и шеврон. Клик по всей строке — развернуть
      var ctl0 = document.createElement("div");
      ctl0.className = "bandctl";
      var chev = document.createElement("span");
      chev.className = "mems__chev";
      chev.textContent = "▸ " + fmtNum(data.total);
      ctl0.appendChild(chev);
      ctl0.appendChild(memsCloseBtn());
      head.appendChild(ctl0);
      head.addEventListener("click", function () {
        state.memsOpen = true;
        saveMemsPref(true);
        renderMemories(data);
      });
      el.mems.appendChild(head);
      el.mems.hidden = false;
      return;
    }

    // «Все» — весь день во всех годах: одна крошка, дальше обычная лента
    var all = document.createElement("button");
    all.type = "button";
    all.className = "mems__all";
    all.textContent = "Все " + fmtNum(data.total);
    all.addEventListener("click", function (e) {
      // шапка теперь сворачивает полку: без этого тап по «Все» делал бы два дела
      e.stopPropagation();
      openMemoryDay(data.day, null);
    });
    head.appendChild(all);

    // Сворачивает тап по шапке, убирает крестик — как у «Собрать альбом?».
    // «Все N» и «✕» внутри шапки гасят всплытие, иначе тап по ним ещё и
    // сворачивал бы полку.
    head.addEventListener("click", function () {
      state.memsOpen = false;
      saveMemsPref(false);
      renderMemories(data);
    });
    var ctl = document.createElement("div");
    ctl.className = "bandctl";
    ctl.appendChild(memsCloseBtn());
    head.appendChild(ctl);
    el.mems.appendChild(head);

    var row = document.createElement("div");
    row.className = "mems__row";
    years.forEach(function (g) {
      var card = document.createElement("div");
      card.className = "mem";

      var pics = document.createElement("div");
      pics.className = "mem__pics";
      (g.photos || []).forEach(function (p) {
        var im = document.createElement("img");
        im.loading = "lazy";
        im.alt = p.name || "";
        im.src = "/img/thumb/?p=" + encodeURIComponent(p.path);
        im.addEventListener("error", function () { im.remove(); });
        pics.appendChild(im);
      });
      card.appendChild(pics);

      var cap = document.createElement("button");
      cap.type = "button";
      cap.className = "mem__cap";
      cap.textContent = agoLabel(g.ago) + " · " + fmtNum(g.count);
      cap.title = "Показать " + dayLabel(data.day) + " " + g.year;
      card.appendChild(cap);

      // и по снимку, и по подписи — один и тот же день того же года
      pics.addEventListener("click", function () {
        openMemoryDay(data.day, g.year);
      });
      cap.addEventListener("click", function () {
        openMemoryDay(data.day, g.year);
      });
      row.appendChild(card);
    });
    el.mems.appendChild(row);
    el.mems.hidden = false;
  }

  /* -------------------------------------------------------------- timeline */
  function loadTimeline() {
    var url = "/api/timeline";
    var qs = [];
    // Текст запроса сюда НЕ передаём. Дерево дат — это навигатор по времени,
    // и оно должно оставаться на месте, пока человек ищет: иначе выбранный
    // год пропадает из списка вместе с подсветкой и с списком месяцев.
    // К тому же счётчики по названию файла врáли бы при смысловом поиске.
    if (state.dir) { qs.push("dir=" + encodeURIComponent(state.dir)); }
    if (state.place) { qs.push("place=" + encodeURIComponent(state.place)); }
    if (state.album) { qs.push("valbum=" + state.album); }
    var kq = kindQuery();
    if (kq) { qs.push(kq); }
    // Дерево дат должно считаться в том же поясе, что и подписи под фото,
    // иначе на границе месяца счётчики разъезжаются с содержимым.
    qs.push("tz=" + tzOffset());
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

  // Смещение пояса в минутах, как его понимает SQLite: к UTC надо
  // ПРИБАВИТЬ это число. У getTimezoneOffset() знак обратный.
  // Без этого контейнер в UTC и браузер в +06 расходятся на границе года:
  // снимок 31.12.2019 22:16 UTC показывается как 01.01.2020, но лежит в «2019».
  function tzOffset() {
    return -new Date().getTimezoneOffset();
  }

  function loadPhotos(reset) {
    // «Последний тап побеждает». Смену фильтра не ставим в очередь: раньше тап
    // во время загрузки молча откладывался, и экран выглядел мёртвым — человек
    // видел старую подборку, пока не перезагрузит страницу. Теперь новый запрос
    // стартует сразу, а ответ устаревшего отбрасываем по номеру поколения.
    // В очередь — только «показать ещё» (reset = false): для него важен offset.
    if (state.loading && !reset) {
      state.pendingReset = reset;
      return;
    }
    var gen = ++state.gen;
    if (reset) {
      state.offset = 0;
      state.items = [];
      el.grid.textContent = "";
      tileNodes = {};
      // цифры воронки меняются вместе с фильтрами, а не с подгрузкой страниц
      loadKindCounts();
    }
    state.loading = true;
    el.status.textContent = "Загрузка…";

    // Один поиск на всё: /api/search сам определяет, имя это или описание.
    // Сортировку показываем всегда; «по умолчанию» не шлём — в поиске
    // порядок задаёт релевантность, остальные порядки сервер применяет.
    // Смена любого фильтра выключает «похожие»: соседи считаются по всей
    // библиотеке, и папка с годом лишь делали бы вид, что фильтруют выдачу.
    if (state.similar && (state.dir || state.album || state.q || state.kind ||
        state.year || state.month || state.day || state.place)) {
      state.similar = "";
      state.similarName = "";
    }
    var sim = state.similar;
    var useSem = !sim && !!state.q;
    var url;
    if (sim) {
      url = "/api/similar?id=" + encodeURIComponent(sim) +
        "&limit=" + state.limit + "&offset=" + state.offset;
    } else if (useSem) {
      url = "/api/search?limit=" + state.limit +
        "&offset=" + state.offset +
        "&q=" + encodeURIComponent(state.q);
      if (state.sort && state.sort !== "taken_desc") {
        url += "&sort=" + encodeURIComponent(state.sort);
      }
    } else {
      url = "/api/photos?limit=" + state.limit +
        "&offset=" + state.offset +
        "&sort=" + encodeURIComponent(state.sort);
      if (state.q) { url += "&q=" + encodeURIComponent(state.q); }
    }
    if (state.dir) { url += "&dir=" + encodeURIComponent(state.dir); }
    if (state.album) { url += "&valbum=" + encodeURIComponent(state.album); }
    if (state.place) { url += "&place=" + encodeURIComponent(state.place); }
    // Тип из воронки уважаем и в поиске: выбрано «Видео» — фото не подмешиваем.
    // «Избранное» и «Скрытые» — отдельные подборки, они тоже в kindQuery.
    var kq = kindQuery();
    if (kq) { url += "&" + kq; }
    if (state.year) {
      url += "&year=" + encodeURIComponent(state.year) +
             "&tz=" + tzOffset();
    }
    if (state.month) { url += "&month=" + encodeURIComponent(state.month); }
    if (state.day) {
      url += "&day=" + encodeURIComponent(state.day) + "&tz=" + tzOffset();
    }

    // иконку порядка больше не прячем: сортировка работает и в поиске
    api(url).then(function (data) {
      // ответ устаревшего запроса: его фильтры уже не те, что на экране
      if (gen !== state.gen) { return; }
      state.total = data.total;
      syncMkAlbum();
      // пришли по ссылке #sim=… — имя исходного кадра берём из ответа
      if (sim && !state.similarName && data.source) {
        state.similarName = data.source.name || "фото";
      }
      var added = data.photos || [];
      var base = state.items.length;
      state.items = state.items.concat(added);
      state.offset = state.items.length;
      added.forEach(function (p, i) { appendTile(p, base + i); });
      renderCrumbs();
      renderAsk(useSem ? (data.ask || null) : null);
      if (useSem) {
        // Сервер сам сказал, что понял: человек, человек + описание или кадр.
        var mode = data.mode || "semantic";
        var who = data.person || "";
        var rest = data.rest || "";
        var many = (data.clusters || []).length > 1
          ? " · имён совпало: " + data.clusters.length : "";
        if (mode === "birthday_noface" || mode === "birthday_unbound" ||
            mode === "kin_unbound") {
          // Такого человека в «Людях» нет — говорим прямо, без советов.
          var term = data.not_found || data.kin_term || "";
          el.status.textContent = "Не нашёл такого человека" +
            (term ? (": «" + term + "»") : "");
          el.more.hidden = true;
          if (reset) { el.grid.scrollIntoView({ block: "nearest" }); }
          return;
        }
        if (mode === "birthday" || mode === "birthday_semantic" ||
            mode === "birthday_loose" || mode === "birthday_person") {
          // Никаких пояснений про алгоритм — только сколько нашлось.
          el.status.textContent = state.items.length
            ? ("Найдено: " + state.total)
            : "Ничего не найдено";
        } else if (mode === "person" || mode === "person_semantic") {
          var label = who ? ("Человек: " + who) : "Человек";
          label += many;
          if (mode === "person_semantic") {
            label += " · «" + rest + "»";
          }
          if (data.birth_missed) {
            // ни даты, ни смысла — отдаём все фото человека; текст как везде
            el.status.textContent = label + " · " + state.total;
          } else if (data.narrow_missed) {
            el.status.textContent = label + " · по «" + data.narrow_missed +
              "» не нашлось, показываю все фото";
          } else if (!state.items.length) {
            el.status.textContent = "Такого человека пока нет";
          } else {
            el.status.textContent = label + " · " + state.total;
          }
        } else if (!state.items.length) {
          el.status.textContent = "По описанию ничего не нашлось";
        } else {
          var n = state.total;
          var shown = state.items.length;
          el.status.textContent = n
            ? (shown >= n ? "По описанию · найдено " + n
                          : "По описанию · найдено " + n + " · показано " + shown)
            : "По описанию · " + (shown ? "показано " + shown : "ничего не нашлось");
        }
      } else if (sim) {
        el.status.textContent = state.total
          ? "Похожие на «" + state.similarName + "» · " + state.total
          : "Похожего не нашлось";
      } else if (state.q) {
        el.status.textContent = state.total
          ? "По названию · найдено " + state.total + " · показано " + state.items.length
          : "По названию ничего не нашлось";
      } else if (state.place) {
        el.status.textContent = state.total
          ? "📍 " + state.place + " · " + state.total + " · показано " + state.items.length
          : "В этом месте ничего не нашлось: 📍 " + state.place;
      } else {
        el.status.textContent = state.total
          ? "Найдено: " + state.total + " · показано " + state.items.length
          : "Ничего не найдено";
      }
      el.more.hidden = state.items.length >= state.total;
      if (reset) { el.grid.scrollIntoView({ block: "nearest" }); }
    }).catch(function (err) {
      if (gen !== state.gen) { return; }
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
      // чужой ответ не имеет права снимать флаг загрузки у нового запроса
      if (gen !== state.gen) { return; }
      state.loading = false;
      if (state.pendingReset !== null) {
        var again = state.pendingReset;
        state.pendingReset = null;
        loadPhotos(again);
      }
    });
  }

  function appendTile(p, index) {
    var isVid = p.kind === "video";
    var tile = document.createElement("div");
    tile.className = "tile" + (isVid ? " tile--video" : "") +
      (p.hidden ? " tile--hidden" : "");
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

    // Видео: треугольник по центру и длительность в углу. Кадр-обложку
    // рисует сервер (ffmpeg), так что это обычный <img>.
    if (isVid) {
      var play = document.createElement("div");
      play.className = "tile__play";
      play.textContent = "▶";
      tile.appendChild(play);
      var dur = fmtDur(p.duration);
      if (dur) {
        var db = document.createElement("div");
        db.className = "tile__dur";
        db.textContent = dur;
        tile.appendChild(db);
      }
    }

    // в режиме поиска по смыслу показываем относительную похожесть:
    // сырой косинус SigLIP (0.12–0.17) человеку ничего не говорит
    if (p.score) {
      var badge = document.createElement("div");
      badge.className = "tile__score";
      badge.textContent = Math.round(p.score) + "%";
      tile.appendChild(badge);
    }

    // сердечко избранного — без плашки, только тень: на светлом кадре
    // серая подложка выглядела бы заплаткой
    if (p.fav) {
      var hb = document.createElement("div");
      hb.className = "tile__fav";
      hb.textContent = "\u2665";
      tile.appendChild(hb);
    }
    // скрытое от всех: перечёркнутый глазик, плитка приглушена
    if (p.hidden) {
      var eb = document.createElement("div");
      eb.className = "tile__hidden";
      eb.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor"' +
        ' stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">' +
        '<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6-10-6-10-6z"/>' +
        '<circle cx="12" cy="12" r="2.6"/><path d="m4 20 16-16"/></svg>';
      tile.appendChild(eb);
    }

    var nm = document.createElement("div");
    nm.className = "tile__name";
    nm.textContent = p.name;
    tile.appendChild(nm);

    // кружок выделения: в обычном режиме виден только при наведении,
    // в режиме выделения — на всех плитках сразу
    var sel = document.createElement("div");
    sel.className = "tile__sel";
    sel.title = "Выделить";
    sel.addEventListener("click", function (e) {
      e.stopPropagation();
      enterSelect();
      toggleSel(p.id);
    });
    tile.appendChild(sel);

    tile.dataset.id = String(p.id);
    tileNodes[p.id] = tile;
    if (state.selected[p.id]) { tile.classList.add("tile--checked"); }

    tile.addEventListener("click", function () {
      if (state.selecting) { toggleSel(p.id); return; }
      openLightbox(index);
    });

    el.grid.appendChild(tile);
  }

  /* ------------------------------------------------------------ lightbox */
  /* -------------------------------------------------- каталог файла в просмотре */
  // Путь фото → «корень/подпапка» без самого имени файла. Так же считает мобилка
  // (Photo.album): первый сегмент после /photos/ — корень, его в подписи не надо.
  function folderOf(item) {
    if (!item || !item.path) { return null; }
    var path = String(item.path);
    var cut = path.lastIndexOf("/");
    if (cut <= 0) { return null; }
    var dir = path.substring(0, cut);
    var parts = dir.split("/").filter(Boolean);
    var label = parts.length > 1 ? parts.slice(1).join("/") : parts.join("/");
    return { path: dir, label: label || dir };
  }

  // Тап по строке каталога: закрываем просмотр и показываем ленту этой папки.
  // Поиск, тип, альбом и годы сбрасываем — иначе в папке можно оказаться в пустоте
  // (например, воронка осталась на «Видео», а в папке одни снимки).
  // Год и месяц файла в том же поясе, что и подпись под ним
  function yearMonthOf(item) {
    if (!item || item.ts == null) { return null; }
    var d = new Date(item.ts * 1000);
    if (isNaN(d.getTime())) { return null; }
    return { year: d.getFullYear(), month: d.getMonth() + 1 };
  }

  /* Unix-время -> значение для <input type="datetime-local"> (по местным часам). */
  function toLocalInput(ts) {
    var d = new Date(ts * 1000);
    function p(n) { return (n < 10 ? "0" : "") + n; }
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) +
      "T" + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  /* Правка даты съёмки вручную (только админ): EXIF у пересланных файлов
     врёт, и снимок уезжает в чужой месяц. Правим только запись в базе. */
  function openDateEditor() {
    var item = currentItem();
    if (!item || !state.isAdmin || item.ts == null) { return; }
    el.lbDate.hidden = true;
    el.lbDateEdit.hidden = true;
    el.lbDateForm.hidden = false;
    el.lbDateInput.value = toLocalInput(item.ts);
    el.lbDateInput.focus();
  }

  function closeDateEditor() {
    el.lbDateForm.hidden = true;
    el.lbDate.hidden = false;
    fillLbMeta(currentItem());
  }

  function sendDate(payload) {
    var item = currentItem();
    if (!item) { return; }
    payload.id = item.id;
    payload.tz = -new Date().getTimezoneOffset();
    fetch("/api/admin/photo/date", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (!r.ok) { throw new Error(d.error || ("HTTP " + r.status)); }
        return d;
      });
    }).then(function (d) {
      if (d.ts != null) { item.ts = d.ts; }
      item.date = d.ts != null ? new Date(d.ts * 1000).toISOString() : null;
      el.lbDateForm.hidden = true;
      el.lbDate.hidden = false;
      fillLbMeta(item);
      redrawGrid();
      flash(d.fixed ? "Дата сохранена" : "Дата взята из файла");
    }).catch(function (e) {
      el.lbDateForm.hidden = true;
      el.lbDate.hidden = false;
      fillLbMeta(item);
      flash("Не сохранилось: " + e.message);
    });
  }

  function saveDateEditor() {
    var v = el.lbDateInput.value;
    if (!v || v.length < 16) { flash("Нужны дата и время"); return; }
    sendDate({ date: v });
  }

  // «Покажи этот месяц»: тап по дате в просмотре переносит ленту на него.
  // Остальные фильтры сбрасываем — в месяце могло не оказаться ни роликов,
  // ни папки, и человек упёрся бы в пустоту с включённой воронкой.
  function openDateFromLightbox() {
    var item = currentItem();
    var ym = yearMonthOf(item);
    if (!ym) { return; }
    closeLightbox();
    state.dir = "";
    state.album = null;
    state.albumTitle = "";
    state.q = "";
    state.kind = "";
    el.search.value = "";
    state.year = String(ym.year);
    state.month = String(ym.month);
    syncKindSeg();
    exitSelect();
    refreshAll();
    window.scrollTo(0, 0);
  }

  function openFolderFromLightbox() {
    var item = currentItem();
    var folder = folderOf(item);
    if (!folder) { return; }
    closeLightbox();
    state.dir = folder.path;
    state.album = null;
    state.albumTitle = "";
    state.q = "";
    state.kind = "";
    state.year = "";
    state.month = "";
    el.search.value = "";
    syncKindSeg();
    exitSelect();
    refreshAll();
    window.scrollTo(0, 0);
  }

  /**
   * «Похожие»: соседи текущего кадра по смыслу.
   *
   * Фильтры сбрасываем — иначе папка или год молча вырежут половину соседей,
   * а человек будет думать, что похожего нет. Возврат — по крестику в крошках.
   */
  function openSimilarFromLightbox() {
    var item = currentItem();
    if (!item) { return; }
    var wasVideo = item.kind === "video";
    closeLightbox();
    state.dir = "";
    state.album = null;
    state.albumTitle = "";
    state.q = "";
    state.kind = "";
    state.year = "";
    state.month = "";
    state.day = "";
    state.similar = "";
    state.similarName = "";
    el.search.value = "";
    syncKindSeg();
    exitSelect();
    state.similar = String(item.id);
    state.similarName = item.name || (wasVideo ? "видео" : "фото");
    refreshAll();
    window.scrollTo(0, 0);
  }

  function exitSimilar() {
    state.similar = "";
    state.similarName = "";
    refreshAll();
  }

  function openLightbox(index) {
    el.lightbox.hidden = false;
    el.lightbox.dataset.index = String(index);
    showLightbox(index);
  }

  function showLightbox(index) {
    var item = state.items[index];
    if (!item) { return; }
    el.lightbox.dataset.index = String(index);
    var isVid = item.kind === "video";
    if (isVid) {
      el.lbImg.hidden = true;
      el.lbImg.removeAttribute("src");
      el.lbVideo.hidden = false;
      // src не переставляем, если это то же видео: иначе перезапуск при
      // переключении туда-обратно сбрасывал бы позицию воспроизведения.
      if (el.lbVideo.dataset.pid !== String(item.id)) {
        el.lbVideo.dataset.pid = String(item.id);
        el.lbVideo.poster = "/img/thumb/?p=" + encodeURIComponent(item.path);
        el.lbVideo.src = "/img/full/?p=" + encodeURIComponent(item.path);
        el.lbVideo.load();
      }
    } else {
      stopVideo();
      el.lbImg.hidden = false;
      el.lbImg.src = "/img/preview/?p=" + encodeURIComponent(item.path);
    }
    el.lbName.textContent = item.name;
    el.lbName.title = item.name;
    // имя пустое — плашка под фото не нужна вовсе
    if (el.lbNamePill) { el.lbNamePill.hidden = !item.name; }
    fillLbMeta(item);
    // Заметки грузим на каждое открытое фото: отдельный счётчик в ленте стоил
    // бы лишнего запроса на каждую плитку, а тут их всего один.
    loadNotes(item.id);
    // каталог файла — отдельной кликабельной строкой (как в мобилке)
    var folder = folderOf(item);
    // «только альбомы»: перехода в каталог у человека нет — строка вела бы в пустоту
    el.lbFolder.hidden = !folder || hideFolders();
    el.lbFolder.textContent = folder ? "📁 " + folder.label + "  ›" : "";
    el.lbFolder.title = folder ? "Показать папку: " + folder.path : "";
    // Место съёмки: город из справочника (может быть пусто) и координаты.
    // Города нет — показываем только координаты, они всё равно полезны.
    if (el.lbPlace) {
      var where = item.place || "";
      var coords = (item.lat != null && item.lon != null)
        ? Number(item.lat).toFixed(4) + ", " + Number(item.lon).toFixed(4) : "";
      el.lbPlace.hidden = !where && !coords;
      el.lbPlace.textContent = where
        ? "📍 " + where + "  ›"
        : "📍 " + coords;
      el.lbPlace.title = where
        ? "Показать всё из этого места: " + where
        : "Координаты съёмки: " + coords;
      el.lbPlace.dataset.place = where;
    }
    syncLbActions(item);
    el.lbPrev.style.visibility = index > 0 ? "visible" : "hidden";
    el.lbNext.style.visibility = index < state.items.length - 1 ? "visible" : "hidden";
  }

  function currentItem() {
    var idx = parseInt(el.lightbox.dataset.index || "0", 10);
    return state.items[idx] || null;
  }

  /* Подпись под фото: дата-ссылка (+ карандаш админу), размер, длительность, счётчик. */
  function fillLbMeta(item) {
    if (!item) { return; }
    el.lbDateForm.hidden = true;
    var index = parseInt(el.lightbox.dataset.index || "0", 10);
    var isVid = item.kind === "video";
    // длительность в подписи не нужна: у ролика она есть в органах плеера
    // Дата — ссылка на свой месяц (как строка каталога ниже): тап переносит ленту.
    var when = item.ts != null ? fmtWhen(item.ts) : "";
    var ym = yearMonthOf(item);
    el.lbDate.textContent = when + (ym ? "  ›" : "");
    el.lbDate.hidden = !when;
    el.lbDate.title = ym ? "Показать этот месяц: " + when : "";
    if (el.lbDateEdit) {
      el.lbDateEdit.hidden = !state.isAdmin || !when;
      el.lbDateEdit.title = "Изменить дату съёмки (только админ)";
    }
    if (el.lbMetaRest) {
      el.lbMetaRest.textContent = (when ? " · " : "") + fmtSize(item.size) +
        " · " + (index + 1) + "/" + state.items.length;
    } else {
      el.lbMeta.textContent = when + " · " + fmtSize(item.size) +
        " · " + (index + 1) + "/" + state.items.length;
    }
  }

  // Сердечко и глазик живут в просмотре, но состояние у них общее с плиткой,
  // поэтому после переключения лента перерисовывается из state.items.
  function redrawGrid() {
    el.grid.textContent = "";
    tileNodes = {};
    state.items.forEach(function (p, i) { appendTile(p, i); });
    redrawSelection();
  }

  function syncLbActions(item) {
    if (!item) { return; }
    if (el.lbFav) {
      el.lbFav.classList.toggle("lb__icon--fav-on", !!item.fav);
      el.lbFav.title = item.fav ? "Убрать из избранного (F)" : "В избранное (F)";
    }
    if (el.lbHide) {
      // своё фото из личного каталога можно скрыть без галочки в учётке
      el.lbHide.hidden = !(state.canHide || !!item.can_hide);
      // у SVG нет атрибута hidden — прячем перечёркивание через style
      if (el.lbHideSlash) {
        el.lbHideSlash.style.display = item.hidden ? "" : "none";
      }
      el.lbHide.classList.toggle("lb__icon--warn", !!item.hidden);
      el.lbHide.title = item.hidden ? "Вернуть всем" : "Скрыть от всех";
    }
  }

  // Короткое сообщение в строке статуса: своё действие человек должен увидеть
  // там же, где обычно читает «найдено N».
  var flashTimer = null;

  /** Обычная строка «найдено N» — с учётом места и запроса: после вспышки
      статус возвращался к голому «Найдено», и фильтр места пропадал с глаз. */
  function idleStatus() {
    if (state.place) {
      return state.total
        ? "📍 " + state.place + " · " + state.total + " · показано " + state.items.length
        : "В этом месте ничего не нашлось: 📍 " + state.place;
    }
    if (state.q) {
      return state.total
        ? "По названию · найдено " + state.total + " · показано " + state.items.length
        : "По названию ничего не нашлось";
    }
    return state.total
      ? "Найдено: " + state.total + " · показано " + state.items.length
      : "Ничего не найдено";
  }

  /* Сообщение по центру: статус-строку внизу в этот момент занимают фильтры,
     и «вернуть можно в настройках» там не прочитать. */
  var noticeTimer = null;
  function notice(text) {
    var box = document.getElementById("noticebox");
    if (!box) {
      box = document.createElement("div");
      box.id = "noticebox";
      document.body.appendChild(box);
    }
    box.className = "noticebox";
    box.textContent = text;
    // класс ставим следующим кадром, иначе transition не сработает
    window.setTimeout(function () { box.classList.add("noticebox--on"); }, 10);
    if (noticeTimer) { clearTimeout(noticeTimer); }
    // Две с половиной секунды: сообщение короткое, но и его за полторы
    // секунды не прочитать, если в этот момент смотришь на фото.
    noticeTimer = setTimeout(function () {
      box.classList.remove("noticebox--on");
    }, 2600);
  }

  function flash(text) {
    el.status.textContent = text;
    if (flashTimer) { clearTimeout(flashTimer); }
    flashTimer = setTimeout(function () {
      flashTimer = null;
      el.status.textContent = idleStatus();
    }, 4000);
  }

  function toggleFav() {
    var item = currentItem();
    if (!item) { return; }
    var want = !item.fav;
    item.fav = want;
    syncLbActions(item);
    redrawGrid();
    postJson("/api/favorite", { id: item.id, on: want }).then(function (d) {
      item.fav = d.fav;
      syncLbActions(item);
      redrawGrid();
      flash(d.fav ? "Добавлено в избранное" : "Убрано из избранного");
      // в «Избранном» убранный файл должен уйти из ленты
      if (state.kind === "fav" && !d.fav) { removeItemLocally(item.id); }
    }).catch(function () {
      item.fav = !want;
      syncLbActions(item);
      redrawGrid();
      flash("Не удалось изменить избранное");
    });
  }

  function toggleHide() {
    var item = currentItem();
    if (!item || !(state.canHide || item.can_hide)) { return; }
    var want = !item.hidden;
    item.hidden = want;
    syncLbActions(item);
    redrawGrid();
    postJson("/api/admin/photo/hide", { id: item.id, on: want }).then(function (d) {
      item.hidden = d.hidden;
      syncLbActions(item);
      redrawGrid();
      flash(d.hidden ? "Файл скрыт — виден только вам" : "Файл снова виден всем");
      if (state.kind === "hidden" && !d.hidden) { removeItemLocally(item.id); }
    }).catch(function () {
      item.hidden = !want;
      syncLbActions(item);
      redrawGrid();
      flash("Не удалось скрыть файл");
    });
  }

  // Остановить и отпустить видеофайл: иначе браузер продолжает тянуть поток
  // из сети и держать декодер, пока лайтбокс закрыт.
  // Ролик не открылся: кодек не тот (MJPEG, DivX) или битрейт неподъёмный
  // (4K на 50 Мбит/с не тянет ни телефон, ни слабый ноутбук). Просим сервер
  // перекодировать файл — на тот же адрес он потом отдаст совместимую копию,
  // и достаточно нажать play ещё раз.
  if (el.lbVideo) {
    // двойной клик по половине ролика — перемотка, как в YouTube: шаг 10 с,
    // а частые клики подряд прибавляют по 5 с (10, 15, 20…)
    var seekChain = 0, seekChainAt = 0, seekTimer = 0;
    el.lbVideo.addEventListener("dblclick", function (e) {
      e.preventDefault();
      var r = el.lbVideo.getBoundingClientRect();
      var back = (e.clientX - r.left) < r.width / 2;
      var now = Date.now();
      seekChain = (now - seekChainAt < 1500) ? seekChain + 1 : 0;
      seekChainAt = now;
      var step = 10 + 5 * seekChain;
      var t = el.lbVideo.currentTime + (back ? -step : step);
      if (t < 0) { t = 0; }
      if (el.lbVideo.duration && t > el.lbVideo.duration) { t = el.lbVideo.duration; }
      try { el.lbVideo.currentTime = t; } catch (err) {}
      // подсказка — только шевроны у края, без цифр и плашки
      var hint = back ? el.lbSeekLeft : el.lbSeekRight;
      if (hint) {
        el.lbSeekLeft.classList.remove("lb__seek--on");
        el.lbSeekRight.classList.remove("lb__seek--on");
        hint.classList.add("lb__seek--on");
        clearTimeout(seekTimer);
        seekTimer = setTimeout(function () { hint.classList.remove("lb__seek--on"); }, 700);
      }
    });
    el.lbVideo.addEventListener("error", function () {
      var pid = parseInt(el.lbVideo.dataset.pid || "0", 10);
      if (!pid) { return; }
      fetch("/api/video/fix?id=" + pid, {
        method: "POST",
        credentials: "same-origin"
      }).catch(function () {});
    });
  }

  function stopVideo() {
    if (!el.lbVideo) { return; }
    try { el.lbVideo.pause(); } catch (e) {}
    el.lbVideo.hidden = true;
    el.lbVideo.removeAttribute("src");
    el.lbVideo.dataset.pid = "";
    try { el.lbVideo.load(); } catch (e) {}
  }

  function closeLightbox() {
    el.lightbox.hidden = true;
    el.lbImg.removeAttribute("src");
    stopVideo();
    closeShare();
  }

  /* ------------------------------------------ удаление фото (только админ) */
  var delTarget = null;
  // Диалог подтверждения один на всё: удаление фото, пачки, альбома.
  // Что делать по «Да» — задаёт тот, кто его открыл.
  var confirmOnYes = null;

  function askConfirm(opt) {
    el.confirmTitle.textContent = opt.title || "Удалить фотографию?";
    el.confirmText.textContent = opt.text || "";
    el.confirmHint.className = "confirm__hint";
    el.confirmHint.textContent = "";
    el.confirmYes.disabled = false;
    el.confirmYes.textContent = opt.yes || "Да";
    el.confirmYes.className = "btn " + (opt.danger === false ? "" : "btn--danger");
    confirmOnYes = opt.onYes || null;
    el.confirm.hidden = false;
    el.confirmYes.focus();
  }

  function openConfirmDelete() {
    var idx = parseInt(el.lightbox.dataset.index || "0", 10);
    var item = state.items[idx];
    if (!item) { return; }
    if (!(state.canDelete || item.can_delete)) { return; }
    delTarget = item;
    askConfirm({
      title: "Удалить фотографию?",
      text: item.name,
      yes: "Да",
      onYes: deleteConfirmed
    });
  }

  function closeConfirm() {
    el.confirm.hidden = true;
    delTarget = null;
    confirmOnYes = null;
  }

  function removeItemLocally(id, silent) {
    var idx = -1;
    for (var i = 0; i < state.items.length; i++) {
      if (state.items[i].id === id) { idx = i; break; }
    }
    if (idx < 0) { return -1; }
    state.items.splice(idx, 1);
    state.total = Math.max(0, state.total - 1);
    delete state.selected[id];
    if (silent) { return idx; }
    el.grid.textContent = "";
    tileNodes = {};
    state.items.forEach(function (p, i) { appendTile(p, i); });
    redrawSelection();
    el.more.hidden = state.items.length >= state.total;
    if (!state.q && !state.place) {
      el.status.textContent = idleStatus();
    }
    return idx;
  }

  function deleteConfirmed() {
    var item = delTarget;
    if (!item) { closeConfirm(); return; }
    el.confirmYes.disabled = true;
    el.confirmHint.className = "confirm__hint";
    el.confirmHint.textContent = "Удаляю…";
    fetch("/api/admin/photo/delete", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: item.id })
    }).then(function (r) {
      return r.json().then(function (d) {
        if (!r.ok) { throw new Error((d && d.error) || ("HTTP " + r.status)); }
        return d;
      });
    }).then(function () {
      var idx = removeItemLocally(item.id);
      closeConfirm();
      if (state.items.length) {
        showLightbox(Math.min(idx < 0 ? 0 : idx, state.items.length - 1));
      } else {
        closeLightbox();
      }
      loadFolders();
      loadTimeline();
    }).catch(function (e) {
      el.confirmYes.disabled = false;
      el.confirmHint.className = "confirm__hint confirm__hint--err";
      el.confirmHint.textContent = "Не удалось удалить: " + e.message;
    });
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

  // Официальные логотипы мессенджеров. Пути взяты из брендбуков:
  // VK — vk.com/brand, Одноклассники — insideok.ru/brandbook (через Simple
  // Icons, CC0), MAX — favicon/логотип с самого max.ru. Эмодзи не используем:
  // они выглядят по-разному в каждой ОС и не совпадают с фирменным знаком.
  var VK_LOGO = '<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true" focusable="false">' +
    '<path fill="currentColor" d="m9.489.004.729-.003h3.564l.73.003.914.01.433.007.418.011.403.014.388.016.374.021.36.025.345.03.333.033c1.74.196 2.933.616 3.833 1.516.9.9 1.32 2.092 1.516 3.833l.034.333.029.346.025.36.02.373.025.588.012.41.013.644.009.915.004.98-.001 3.313-.003.73-.01.914-.007.433-.011.418-.014.403-.016.388-.021.374-.025.36-.03.345-.033.333c-.196 1.74-.616 2.933-1.516 3.833-.9.9-2.092 1.32-3.833 1.516l-.333.034-.346.029-.36.025-.373.02-.588.025-.41.012-.644.013-.915.009-.98.004-3.313-.001-.73-.003-.914-.01-.433-.007-.418-.011-.403-.014-.388-.016-.374-.021-.36-.025-.345-.03-.333-.033c-1.74-.196-2.933-.616-3.833-1.516-.9-.9-1.32-2.092-1.516-3.833l-.034-.333-.029-.346-.025-.36-.02-.373-.025-.588-.012-.41-.013-.644-.009-.915-.004-.98.001-3.313.003-.73.01-.914.007-.433.011-.418.014-.403.016-.388.021-.374.025-.36.03-.345.033-.333c.196-1.74.616-2.933 1.516-3.833.9-.9 2.092-1.32 3.833-1.516l.333-.034.346-.029.36-.025.373-.02.588-.025.41-.012.644-.013.915-.009ZM6.79 7.3H4.05c.13 6.24 3.25 9.99 8.72 9.99h.31v-3.57c2.01.2 3.53 1.67 4.14 3.57h2.84c-.78-2.84-2.83-4.41-4.11-5.01 1.28-.74 3.08-2.54 3.51-4.98h-2.58c-.56 1.98-2.22 3.78-3.8 3.95V7.3H10.5v6.92c-1.6-.4-3.62-2.34-3.71-6.92Z"/>' +
    '</svg>';

  var OK_LOGO = '<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true" focusable="false">' +
    '<path fill="currentColor" d="M12 0a6.2 6.2 0 0 0-6.194 6.195 6.2 6.2 0 0 0 6.195 6.192 6.2 6.2 0 0 0 6.193-6.192A6.2 6.2 0 0 0 12.001 0zm0 3.63a2.567 2.567 0 0 1 2.565 2.565 2.568 2.568 0 0 1-2.564 2.564 2.568 2.568 0 0 1-2.565-2.564 2.567 2.567 0 0 1 2.565-2.564zM6.807 12.6a1.814 1.814 0 0 0-.91 3.35 11.611 11.611 0 0 0 3.597 1.49l-3.462 3.463a1.815 1.815 0 0 0 2.567 2.566L12 20.066l3.405 3.403a1.813 1.813 0 0 0 2.564 0c.71-.709.71-1.858 0-2.566l-3.462-3.462a11.593 11.593 0 0 0 3.596-1.49 1.814 1.814 0 1 0-1.932-3.073 7.867 7.867 0 0 1-8.34 0c-.318-.2-.674-.29-1.024-.278z"/>' +
    '</svg>';

  // MAX: фирменный градиент синий → фиолетовый, как в иконке приложения.
  var MAX_LOGO = '<svg viewBox="0 0 810 720" width="19" height="19" aria-hidden="true" focusable="false">' +
    '<defs><linearGradient id="maxg" x1="0" y1="0" x2="1" y2="1">' +
    '<stop offset="0" stop-color="#00C4FF"/><stop offset="1" stop-color="#8114FF"/>' +
    '</linearGradient></defs>' +
    '<path fill="url(#maxg)" d="M350.4,9.6C141.8,20.5,4.1,184.1,12.8,390.4c3.8,90.3,40.1,168,48.7,253.7,2.2,22.2-4.2,49.6,21.4,59.3,31.5,11.9,79.8-8.1,106.2-26.4,9-6.1,17.6-13.2,24.2-22,27.3,18.1,53.2,35.6,85.7,43.4,143.1,34.3,299.9-44.2,369.6-170.3C799.6,291.2,622.5-4.6,350.4,9.6h0ZM269.4,504c-11.3,8.8-22.2,20.8-34.7,27.7-18.1,9.7-23.7-.4-30.5-16.4-21.4-50.9-24-137.6-11.5-190.9,16.8-72.5,72.9-136.3,150-143.1,78-6.9,150.4,32.7,183.1,104.2,72.4,159.1-112.9,316.2-256.4,218.6h0Z"/>' +
    '</svg>';

  var MAIL_LOGO = '<svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true" focusable="false">' +
    '<path fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" d="M3 6.5h18v11H3zM3 6.5l9 6.5 9-6.5"/>' +
    '</svg>';

  function shareTargets(link, title) {
    var u = encodeURIComponent(link);
    var t = encodeURIComponent(title);
    var both = encodeURIComponent(title + " " + link);
    return [
      // Telegram: не через t.me/share/url (на десктопе это JS-обёртка, которая
      // уводит в tg:// и оставляет пустую белую вкладку), а прямым протоколом.
      { label: "Telegram", svg: TG_PLANE, color: "#29a9eb",
        scheme: "tg://msg_url?url=" + u + "&text=" + t },
      // MAX: официальный диплинк "Отправить в MAX" — открывает экран выбора чата
      // и подставляет текст. Это обычный https, поэтому идёт в новой вкладке.
      { label: "MAX", svg: MAX_LOGO, color: "",
        href: "https://max.ru/:share?text=" + both },
      { label: "ВКонтакте", svg: VK_LOGO, color: "#0077FF",
        href: "https://vk.com/share.php?url=" + u + "&title=" + t },
      { label: "Одноклассники", svg: OK_LOGO, color: "#EE8208",
        href: "https://connect.ok.ru/offer?url=" + u + "&title=" + t },
      { label: "E-mail", svg: MAIL_LOGO, color: "#9aa7bd",
        href: "mailto:?subject=" + t + "&body=" + both }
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
        // у каждого бренда свой цвет; у MAX он зашит в градиент SVG
        if (t.color) { g.style.color = t.color; }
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
    // Задержка настраивается админом глобально, поэтому секунды в подсказке
    // нельзя зашивать числом — иначе диалог обещает не то, что происходит.
    if (el.prefsAutoHint) {
      el.prefsAutoHint.textContent = "пауза " +
        (SEARCH_DELAY / 1000).toFixed(1).replace(".", ",") + " с";
    }
  }

  function runSearch() {
    if (searchTimer) { clearTimeout(searchTimer); searchTimer = null; }
    var text = el.search.value.trim();
    if (text === state.q) { return; }
    // Новый запрос — это про всю библиотеку, а не «место И текст»: оставленный
    // фильтр места молча сузил бы выдачу до одного города.
    state.place = "";
    state.q = text;
    // Выбранный год/месяц сохраняем: поиск идёт внутри выбранного периода,
    // а не по всей фототеке. Сбрасывают его только «Все» и хлебные крошки.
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

  /* ------------------------------------------------------- меню сортировки */
  // Выпадающий список заменён пиктограммой: длинное поле съедало место в
  // верхней панели, из-за чего строка переносилась. Подписи остались в меню —
  // так выбор понятен, а места в шапке больше нет.
  var SORT_LABELS = {
    taken_desc: "сначала новые",
    taken_asc: "сначала старые",
    name_asc: "по имени",
    size_desc: "по размеру"
  };

  function syncSort() {
    var label = SORT_LABELS[state.sort] || "";
    el.sortBtn.title = "Сортировка: " + label;
    var items = el.sortMenu.querySelectorAll(".menu__item");
    for (var i = 0; i < items.length; i++) {
      var on = items[i].getAttribute("data-sort") === state.sort;
      items[i].classList.toggle("menu__item--on", on);
    }
  }

  function closeSort() {
    el.sortMenu.hidden = true;
    el.sortBtn.setAttribute("aria-expanded", "false");
  }

  el.sortBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    var open = el.sortMenu.hidden;
    el.sortMenu.hidden = !open;
    el.sortBtn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      syncSort();
      closeKind();
    }
  });

  el.sortMenu.addEventListener("click", function (e) {
    var item = e.target.closest ? e.target.closest(".menu__item") : null;
    if (!item) { return; }
    var val = item.getAttribute("data-sort");
    closeSort();
    // в «похожих» порядок задаёт сервер — значит сортировка это выход в ленту
    var wasSimilar = !!state.similar;
    state.similar = "";
    state.similarName = "";
    if (val === state.sort && !wasSimilar) { return; }
    state.sort = val;
    syncSort();
    loadPhotos(true);
    if (wasSimilar) { renderCrumbs(); loadMemories(); loadEvents(); }
  });

  document.addEventListener("click", function (e) {
    if (el.sortMenu.hidden) { return; }
    if (el.sortWrap.contains(e.target)) { return; }
    closeSort();
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && !el.sortMenu.hidden) { closeSort(); }
  });

  /* ---------------------------------------------------------- строка поиска */
  // Переключателя режимов больше нет: сервер сам различает имя человека из
  // настроек и словесное описание кадра. Иконки-тыкалки тоже нет — незачем
  // предлагать выбор, которого не существует.
  function syncMode() {
    // В режиме «только по кнопке» лупа — единственный способ запуска.
    var needGo = state.searchMode === "button";
    if (el.searchGo) {
      el.searchGo.hidden = !needGo;
      el.searchGo.disabled = false;
      el.searchGo.classList.toggle("search__go--main", needGo);
    }
    var field = el.search.parentNode;
    if (field && field.classList) {
      field.classList.toggle("search__field--sem", !needGo);
    }
    el.search.placeholder = state.searchReady
      ? "Имя человека или описание фото…"
      : "Имя файла или имя человека";
  }

  el.more.addEventListener("click", function () { loadPhotos(false); });

  el.rescan.addEventListener("click", function () {
    el.rescan.disabled = true;
    fetch("/api/scan", { method: "POST" }).then(function () {
      el.rescan.disabled = false;
      closePrefs();
      el.scanbar.hidden = false;
      el.scanText.textContent = "Запущено сканирование…";
      pollScan();
    }).catch(function () {
      el.rescan.disabled = false;
    });
  });

  /* -------------------------------------------- альбомы и выделение: события */
  if (el.albumNew) { el.albumNew.addEventListener("click", openAlbumPicker); }
  if (el.albumDlgClose) { el.albumDlgClose.addEventListener("click", closeAlbumDlg); }
  if (el.albumCreate) { el.albumCreate.addEventListener("click", createAlbum); }
  if (el.albumTitle) {
    el.albumTitle.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); createAlbum(); }
    });
  }
  if (el.albumDlg) {
    el.albumDlg.addEventListener("click", function (e) {
      if (e.target === el.albumDlg) { closeAlbumDlg(); }
    });
  }
  if (el.albumSetClose) { el.albumSetClose.addEventListener("click", closeAlbumSet); }
  if (el.albumSetAll) {
    // Галочка — само действие, без кнопки «Сохранить»: отметил и всё.
    el.albumSetAll.addEventListener("change", function () {
      saveAlbumShare(el.albumSetAll.checked);
    });
  }
  if (el.albumSetDlg) {
    el.albumSetDlg.addEventListener("click", function (e) {
      if (e.target === el.albumSetDlg) { closeAlbumSet(); }
    });
  }
  if (el.accessClose) { el.accessClose.addEventListener("click", closeAccess); }
  if (el.accessDlg) {
    el.accessDlg.addEventListener("click", function (e) {
      if (e.target === el.accessDlg) { closeAccess(); }
    });
  }
  if (el.selClear) { el.selClear.addEventListener("click", exitSelect); }
  if (el.selAll) {
    el.selAll.addEventListener("click", function () {
      var n = selectedIds().length;
      if (n > 0 && n >= state.items.length) {
        state.selected = {};
        redrawSelection();
        syncSelBar();
      } else {
        selectAllItems();
      }
    });
  }
  /* «＋ Альбом» — из всего, что сейчас на экране: место или запрос уже
     отобрали, и выделять сотни плиток руками человек не должен. */
  function mkDefaultName() {
    var n = state.place || state.q || "";
    if (!n && state.dir) { n = state.dir.split("/").pop(); }
    if (!n) { n = "Подборка"; }
    return n;
  }

  function syncMkAlbum() {
    if (!el.mkAlbum) { return; }
    var on = !!(state.place || state.q) && !state.album && !state.similar;
    el.mkAlbum.hidden = !on || !state.total;
    if (on) { el.mkAlbum.title = "Собрать альбом: " + mkDefaultName(); }
  }

  function openMkDlg() {
    el.mkName.value = mkDefaultName();
    el.mkHint.textContent = "";
    el.mkHint.className = "share__hint";
    el.mkDlg.hidden = false;
    el.mkName.focus();
    el.mkName.select();
  }

  function closeMkDlg() { el.mkDlg.hidden = true; }

  function runMkAlbum() {
    var title = (el.mkName.value || "").trim();
    if (!title) {
      el.mkHint.className = "share__hint share__hint--err";
      el.mkHint.textContent = "Нужно название";
      return;
    }
    el.mkOk.disabled = true;
    el.mkHint.className = "share__hint";
    el.mkHint.textContent = "Собираю…";
    var qs = [];
    if (state.dir) { qs.push("dir=" + encodeURIComponent(state.dir)); }
    if (state.place) { qs.push("place=" + encodeURIComponent(state.place)); }
    if (state.q) { qs.push("q=" + encodeURIComponent(state.q)); }
    if (state.kind) { qs.push(kindQuery()); }
    if (state.year) { qs.push("year=" + encodeURIComponent(state.year) + "&tz=" + tzOffset()); }
    if (state.month) { qs.push("month=" + encodeURIComponent(state.month)); }
    api("/api/ids" + (qs.length ? "?" + qs.join("&") : "")).then(function (d) {
      var ids = (d && d.ids) || [];
      if (!ids.length) {
        el.mkHint.className = "share__hint share__hint--err";
        el.mkHint.textContent = "Пусто — нечего собирать";
        el.mkOk.disabled = false;
        return null;
      }
      return postJson("/api/valbums/create", { title: title, shared: false })
        .then(function (r) {
          var aid = r && (r.id || (r.album && r.album.id));
          if (!aid) { throw new Error("альбом не создан"); }
          // Сервер принимает не больше 500 id за раз — идём пачками.
          var done = 0;
          function step(i) {
            if (i >= ids.length) { return Promise.resolve(); }
            return postJson("/api/valbums/add", { id: aid, ids: ids.slice(i, i + 500) })
              .then(function (res) {
                done += (res && res.added) || 0;
                el.mkHint.textContent = "Добавлено " + done + " из " + ids.length;
                return step(i + 500);
              });
          }
          return step(0).then(function () {
            closeMkDlg();
            flash("Альбом «" + title + "»: " + done + " фото");
            loadAlbums();
            if (d.truncated) {
              el.mkHint.className = "share__hint share__hint--err";
              el.mkHint.textContent = "Взял первые 5000 — больше в альбом не кладу";
            }
            el.mkOk.disabled = false;
          });
        });
    }).catch(function (e) {
      el.mkHint.className = "share__hint share__hint--err";
      el.mkHint.textContent = "Не вышло: " + (e && e.message ? e.message : e);
      el.mkOk.disabled = false;
    });
  }

  if (el.mkAlbum) { el.mkAlbum.addEventListener("click", openMkDlg); }
  if (el.mkClose) { el.mkClose.addEventListener("click", closeMkDlg); }
  if (el.mkDlg) {
    el.mkDlg.addEventListener("click", function (e) {
      if (e.target === el.mkDlg) { closeMkDlg(); }
    });
  }
  if (el.mkName) {
    el.mkName.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); runMkAlbum(); }
      if (e.key === "Escape") { closeMkDlg(); }
    });
  }
  if (el.mkOk) { el.mkOk.addEventListener("click", runMkAlbum); }

  if (el.selAdd) { el.selAdd.addEventListener("click", openAlbumPicker); }
  if (el.selRemove) { el.selRemove.addEventListener("click", runSelRemove); }
  if (el.selHide) { el.selHide.addEventListener("click", runSelHide); }
  if (el.selDelete) { el.selDelete.addEventListener("click", runSelDelete); }

  el.lbClose.addEventListener("click", closeLightbox);
  el.lbFolder.addEventListener("click", openFolderFromLightbox);

  /* Место в подписи работает как ссылка: тап ищет все снимки оттуда.
     Координаты без города не кликаем — искать «54.98, 73.37» бессмысленно. */
  el.lbPlace.addEventListener("click", function () {
    var where = el.lbPlace.dataset.place || "";
    if (!where) { return; }
    closeLightbox();
    state.dir = "";
    state.album = null;
    state.albumTitle = "";
    state.kind = "";
    state.year = "";
    state.month = "";
    // Место — отдельный фильтр, а не поисковая строка: текстовый поиск
    // подмешивал смысловые совпадения из других городов, а нужно «всё
    // из этого места». Строку поиска чистим, иначе она врёт о причине.
    el.search.value = "";
    state.q = "";
    state.place = where;
    state.items = [];
    state.offset = 0;
    syncKindSeg();
    exitSelect();
    refreshAll();
    window.scrollTo(0, 0);
  });
  if (el.lbDate) { el.lbDate.addEventListener("click", openDateFromLightbox); }
  if (el.lbDateEdit) { el.lbDateEdit.addEventListener("click", openDateEditor); }
  if (el.lbDateSave) { el.lbDateSave.addEventListener("click", saveDateEditor); }
  if (el.lbDateCancel) { el.lbDateCancel.addEventListener("click", closeDateEditor); }
  if (el.lbDateReset) { el.lbDateReset.addEventListener("click", function () { sendDate({ reset: true }); }); }
  if (el.lbDateInput) {
    el.lbDateInput.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); saveDateEditor(); }
      if (e.key === "Escape") { e.preventDefault(); closeDateEditor(); }
    });
  }
  el.lbPrev.addEventListener("click", function () { step(-1); });
  el.lbNext.addEventListener("click", function () { step(1); });
  /* ---------------------- заметки к фото и видео ---------------------- */
  // Заметка — общая подпись к снимку или ролику: «дачные каникулы, 2019».
  // Видят все, кому видно само фото; свою правит автор, чужую — админ.
  // Хранится отдельно от строки photos, потому что скан перезаписывает её.
  var notesFor = null;   // id фото, к которому относятся последние данные

  function setNoteBadge(n) {
    if (!el.lbNoteCount) { return; }
    el.lbNoteCount.textContent = n > 99 ? "99+" : String(n);
    el.lbNoteCount.hidden = !n;
  }

  function renderNotes(d) {
    var list = (d && d.notes) || [];
    setNoteBadge(list.length);
    el.notesList.textContent = "";
    if (!list.length) {
      var empty = document.createElement("div");
      empty.className = "notes__empty";
      empty.textContent = "Пока пусто. Напишите первую заметку.";
      el.notesList.appendChild(empty);
      return;
    }
    list.forEach(function (n) {
      var item = document.createElement("div");
      item.className = "notes__item";
      var who = document.createElement("div");
      who.className = "notes__who";
      var meta = document.createElement("span");
      meta.textContent = (n.author || "") + " · " + fmtWhen(n.created);
      who.appendChild(meta);
      if (n.can_delete) {
        var del = document.createElement("button");
        del.type = "button";
        del.className = "notes__del";
        del.textContent = "✕";
        del.title = "Удалить заметку";
        del.addEventListener("click", function () { removeNote(n.id); });
        who.appendChild(del);
      }
      var txt = document.createElement("div");
      txt.textContent = n.text;
      item.appendChild(who);
      item.appendChild(txt);
      el.notesList.appendChild(item);
    });
  }

  function loadNotes(pid) {
    notesFor = pid;
    api("/api/notes?id=" + encodeURIComponent(pid)).then(function (d) {
      // Пока грузили, человек мог уйти на соседнее фото — чужие данные не рисуем.
      if (notesFor !== pid) { return; }
      renderNotes(d);
    }).catch(function () { setNoteBadge(0); });
  }

  function openNotes() {
    var item = currentItem();
    if (!item) { return; }
    el.notes.hidden = false;
    el.notesHint.textContent = "";
    el.noteInput.value = "";
    loadNotes(item.id);
    if (el.noteInput && el.noteInput.focus) { el.noteInput.focus(); }
  }

  function closeNotes() {
    el.notes.hidden = true;
    el.noteInput.value = "";
  }

  function addNote() {
    var item = currentItem();
    var text = (el.noteInput.value || "").trim();
    if (!item) { return; }
    if (!text) { el.noteInput.focus(); return; }
    el.noteAdd.disabled = true;
    el.notesHint.textContent = "Сохраняю…";
    postJson("/api/notes", { id: item.id, text: text }).then(function (d) {
      el.notesHint.textContent = "";
      el.noteInput.value = "";
      renderNotes(d);
    }).catch(function (e) {
      el.notesHint.textContent = "Не сохранилось: " + (e && e.message ? e.message : "ошибка");
    }).then(function () { el.noteAdd.disabled = false; });
  }

  function removeNote(noteId) {
    var item = currentItem();
    if (!item) { return; }
    postJson("/api/notes", { id: item.id, note: noteId, delete: true }).then(function (d) {
      renderNotes(d);
    }).catch(function () { el.notesHint.textContent = "Не удалилось"; });
  }

  if (el.lbNote) { el.lbNote.addEventListener("click", openNotes); }
  if (el.notesClose) { el.notesClose.addEventListener("click", closeNotes); }
  if (el.noteAdd) { el.noteAdd.addEventListener("click", addNote); }
  if (el.notes) {
    el.notes.addEventListener("click", function (e) {
      if (e.target === el.notes) { closeNotes(); }
    });
  }
  if (el.noteInput) {
    el.noteInput.addEventListener("keydown", function (e) {
      // Enter отправляет, Shift+Enter — перенос строки: как в мессенджерах.
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); addNote(); }
    });
  }

  el.lbSimilar.addEventListener("click", openSimilarFromLightbox);
  el.lbShare.addEventListener("click", openShare);
  if (el.lbFav) { el.lbFav.addEventListener("click", toggleFav); }
  if (el.lbHide) { el.lbHide.addEventListener("click", toggleHide); }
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

  el.lbDelete.addEventListener("click", openConfirmDelete);
  el.confirmNo.addEventListener("click", closeConfirm);
  el.confirmYes.addEventListener("click", function () {
    if (confirmOnYes) { confirmOnYes(); }
  });
  el.confirm.addEventListener("click", function (e) {
    if (e.target === el.confirm) { closeConfirm(); }
  });

  document.addEventListener("keydown", function (e) {
    // Правка даты в просмотре: пока открыт редактор, клавиши принадлежат полю,
    // иначе Esc закрыл бы весь просмотр, а буквы включали бы фильтры.
    if (el.lbDateForm && !el.lbDateForm.hidden) {
      return;
    }
    if (!el.confirm.hidden) {
      if (e.key === "Escape") { closeConfirm(); }
      return;
    }
    if (el.notes && !el.notes.hidden) {
      // Пока открыта карточка заметок, клавиши ленты не работают: Enter и
      // стрелки нужны полю ввода, иначе набор текста листал бы фотографии.
      if (e.key === "Escape") { closeNotes(); }
      return;
    }
    if (!el.share.hidden) {
      if (e.key === "Escape") { closeShare(); }
      return;
    }
    if (el.albumDlg && !el.albumDlg.hidden) {
      if (e.key === "Escape") { closeAlbumDlg(); }
      return;
    }
    if (el.accessDlg && !el.accessDlg.hidden) {
      if (e.key === "Escape") { closeAccess(); }
      return;
    }
    if (state.selecting) {
      if (e.key === "Escape") { exitSelect(); return; }
      if ((e.ctrlKey || e.metaKey) &&
          (e.key === "a" || e.key === "A" || e.key === "ф" || e.key === "Ф")) {
        e.preventDefault();
        selectAllItems();
        return;
      }
    }
    if (el.lightbox.hidden) { return; }
    // В видео стрелки заняты перемоткой: иначе смотр записи прыгал бы на соседнюю.
    var vidActive = el.lbVideo && !el.lbVideo.hidden;
    if (e.key === "Escape") { closeLightbox(); return; }
    if (vidActive && (e.key === "ArrowLeft" || e.key === "ArrowRight")) { return; }
    if (e.key === "ArrowLeft") { step(-1); }
    if (e.key === "ArrowRight") { step(1); }
    if (e.key === "s" || e.key === "S" || e.key === "ы" || e.key === "Ы") { openShare(); }
    if (e.key === "f" || e.key === "F" || e.key === "а" || e.key === "А") { toggleFav(); }
    if (e.key === "n" || e.key === "N" || e.key === "т" || e.key === "Т") { openNotes(); }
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
    if (state.album) { parts.push("album=" + state.album); }
    if (state.q) { parts.push("q=" + encodeURIComponent(state.q)); }
    if (state.kind) { parts.push("kind=" + state.kind); }
    if (state.place) { parts.push("place=" + encodeURIComponent(state.place)); }
    if (state.year) { parts.push("year=" + state.year); }
    if (state.month) { parts.push("month=" + state.month); }
    if (state.day) { parts.push("day=" + encodeURIComponent(state.day)); }
    if (state.similar) { parts.push("sim=" + encodeURIComponent(state.similar)); }
    var next = parts.length ? "#" + parts.join("&") : "";
    if (location.hash !== next) {
      history.replaceState(null, "", location.pathname + location.search + next);
    }
  }

  function applyHash() {
    var h = readHash();
    state.dir = h.dir || "";
    state.album = h.album ? (parseInt(h.album, 10) || null) : null;
    state.albumTitle = "";
    state.q = h.q || "";
    state.kind = (h.kind === "video" || h.kind === "photo" ||
      h.kind === "fav" || h.kind === "hidden" ||
      h.kind === "notes") ? h.kind : "";
    syncKindSeg();
    state.year = h.year || "";
    state.month = h.month || "";
    state.day = h.day || "";
    state.place = h.place || "";
    // имя исходного кадра живёт в ленте: в адресе хватает id, а подпись
    // подтянется, когда сервер ответит (source.name)
    state.similar = h.sim || "";
    state.similarName = "";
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
    loadMemories();
    loadEvents();
    loadPhotos(true);
  }

  /**
   * Цифры у пунктов воронки при текущих фильтрах.
   *
   * Смысл — проверяемость: «Фото и видео» должно быть ровно «Фото» + «Видео»
   * без скрытых, а «Скрытые» — отдельная подборка. Раньше приходилось верить
   * на слово, и любой спрятанный файл выглядел пропажей.
   */
  function loadKindCounts() {
    var items0 = el.kindMenu ? el.kindMenu.querySelectorAll(".menu__item") : [];
    // Во время поиска цифры воронки к результату не относятся: «Фото 26 958»
    // рядом с «найдено 4» читалось бы как ошибка. Убираем, а не врём.
    if (state.q) {
      for (var z = 0; z < items0.length; z++) {
        var sp0 = items0[z].querySelector(".menu__item__n");
        if (sp0) { sp0.textContent = ""; }
      }
      return;
    }
    var qs = [];
    if (state.dir) { qs.push("dir=" + encodeURIComponent(state.dir)); }
    if (state.place) { qs.push("place=" + encodeURIComponent(state.place)); }
    if (state.album) { qs.push("valbum=" + state.album); }
    if (state.year) { qs.push("year=" + encodeURIComponent(state.year)); }
    if (state.month) { qs.push("month=" + encodeURIComponent(state.month)); }
    qs.push("tz=" + tzOffset());
    api("/api/kind_counts?" + qs.join("&")).then(function (d) {
      var c = (d && d.counts) || {};
      var items = el.kindMenu ? el.kindMenu.querySelectorAll(".menu__item") : [];
      for (var i = 0; i < items.length; i++) {
        // ключ счётчика: у «Фото и видео» это visible, у «Всё» — all
        var key = items[i].getAttribute("data-count") || funnelCode(items[i]);
        var span = items[i].querySelector(".menu__item__n");
        if (!span) { continue; }
        var n = c[key];
        span.textContent = (n == null) ? "" : fmtNum(n);
      }
    }).catch(function () {});
  }

  // Домик в шапке — как кнопка Home в мобильном приложении: сбрасывает всё
  // к состоянию «свежая лента» (папка, период, поиск, тип, сортировка).
  function goHome() {
    var dirty = state.dir || state.album || state.q || state.kind || state.year ||
      state.month || state.place || state.sort !== "taken_desc";
    if (!dirty) { return; }
    if (searchTimer) { clearTimeout(searchTimer); searchTimer = null; }
    state.dir = "";
    state.album = null;
    state.albumTitle = "";
    state.q = "";
    state.place = "";
    state.kind = "";
    state.year = "";
    state.month = "";
    state.sort = "taken_desc";
    el.search.value = "";
    exitSelect();
    syncKindSeg();
    syncSort();
    refreshAll();
  }

  if (el.homeBtn) { el.homeBtn.addEventListener("click", goHome); }

  el.logout.addEventListener("click", function () {
    fetch("/api/logout", { method: "POST", credentials: "same-origin" })
      .then(function () { location.href = "/login"; });
  });

  /* ------------------------------------------------------- настройки поиска */
  // ------------------------------------------------------------- дубликаты
  // Группы почти одинаковых фото считает сервис поиска на PC (косинус SigLIP
  // выше порога). Здесь только показ и удаление: файл уезжает в корзину NAS,
  // поэтому экран админский.
  // sizes — размеры файлов из «отметить все группы»: их id приходят с сервера,
  // а в загруженных страницах таких картинок ещё нет, и без карты
  // «освободится» показывало бы заниженное число.
  var dupsState = { groups: [], sel: {}, sizes: {}, totalGroups: 0, offset: 0,
                    loading: false, threshold: 0.999, autoBusy: false };

  function openDups() {
    if (!el.dupsDlg) { return; }
    closePrefs();
    el.dupsDlg.hidden = false;
    loadDups(true);
  }

  function closeDups() {
    if (el.dupsDlg) { el.dupsDlg.hidden = true; }
  }

  function loadDups(reset) {
    if (dupsState.loading) { return; }
    if (reset) {
      dupsState.groups = [];
      dupsState.sel = {};
      dupsState.sizes = {};
      dupsState.offset = 0;
      dupsState.totalGroups = 0;
      el.dupsList.textContent = "";
      el.dupsSub.textContent = "Ищу дубликаты… это занимает несколько секунд";
    }
    dupsState.loading = true;
    el.dupsMore.disabled = true;
    api("/api/duplicates?t=" + dupsState.threshold + "&limit=60&offset=" + dupsState.offset)
      .then(function (d) {
        dupsState.loading = false;
        el.dupsMore.disabled = false;
        if (d.error) {
          el.dupsSub.textContent = d.error;
          renderDups();
          return;
        }
        var got = d.groups || [];
        dupsState.groups = dupsState.groups.concat(got);
        dupsState.offset += got.length;
        dupsState.totalGroups = d.total_groups || 0;
        if (!d.total_groups) {
          el.dupsSub.textContent = "Дубликатов не нашлось";
        } else {
          el.dupsSub.textContent = "Групп: " + fmtNum(d.total_groups) +
            " · фото: " + fmtNum(d.total_photos) +
            " · лишнего: " + fmtNum(d.extra) + " (" + fmtSize(d.extra_bytes) + ")";
        }
        renderDups();
      })
      .catch(function (e) {
        dupsState.loading = false;
        el.dupsMore.disabled = false;
        el.dupsSub.textContent = "Не получилось: " + e.message;
      });
  }

  function renderDups() {
    el.dupsList.textContent = "";
    if (!dupsState.groups.length) {
      el.dupsMore.hidden = true;
      updateDupsPicked();
      return;
    }
    dupsState.groups.forEach(function (g) {
      el.dupsList.appendChild(dupsGroupNode(g));
    });
    el.dupsMore.hidden = dupsState.offset >= dupsState.totalGroups;
    updateDupsPicked();
  }

  // «Лучший» в группе — самый тяжёлый файл: у серии кадров это обычно тот,
  // что не пересжат мессенджером. При равенстве остаётся первый.
  function dupsBestIndex(items) {
    var best = 0;
    for (var i = 1; i < items.length; i++) {
      if (items[i].size > items[best].size) { best = i; }
    }
    return best;
  }

  function dupsGroupNode(g) {
    var box = document.createElement("div");
    box.className = "dupgrp";
    var head = document.createElement("div");
    head.className = "dupgrp__head";
    var info = document.createElement("span");
    info.className = "dupgrp__info";
    info.textContent = g.n + " фото · лишнего " + fmtSize(g.extra_bytes);
    head.appendChild(info);
    var keep = document.createElement("button");
    keep.className = "dupgrp__btn";
    keep.type = "button";
    keep.textContent = "Оставить по одному";
    keep.addEventListener("click", function () {
      var best = dupsBestIndex(g.items);
      g.items.forEach(function (it, i) {
        if (i === best) { delete dupsState.sel[it.id]; }
        else { dupsState.sel[it.id] = true; }
      });
      paintDupSel();
      updateDupsPicked();
    });
    head.appendChild(keep);
    box.appendChild(head);
    var row = document.createElement("div");
    row.className = "dupgrp__row";
    g.items.forEach(function (it) { row.appendChild(dupsItemNode(it)); });
    box.appendChild(row);
    return box;
  }

  function dupsItemNode(it) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "dupitem" + (dupsState.sel[it.id] ? " dupitem--sel" : "");
    b.setAttribute("data-id", String(it.id));
    var im = document.createElement("img");
    im.src = it.thumb;
    im.alt = "";
    im.loading = "lazy";
    b.appendChild(im);
    var tag = document.createElement("span");
    tag.className = "dupitem__tag";
    tag.textContent = fmtSize(it.size);
    b.appendChild(tag);
    if (it.hidden) {
      // уже спрятано раньше: файл на месте, из галереи пропал
      b.className += " dupitem--off";
      var off = document.createElement("span");
      off.className = "dupitem__off";
      off.textContent = "скрыто";
      b.appendChild(off);
    }
    b.addEventListener("click", function () {
      if (dupsState.sel[it.id]) { delete dupsState.sel[it.id]; }
      else { dupsState.sel[it.id] = true; }
      b.classList.toggle("dupitem--sel", !!dupsState.sel[it.id]);
      updateDupsPicked();
    });
    return b;
  }

  // Перекрасить отметки после «оставить по одному»: узлы уже нарисованы
  function paintDupSel() {
    var nodes = el.dupsList.querySelectorAll(".dupitem");
    for (var i = 0; i < nodes.length; i++) {
      var id = nodes[i].getAttribute("data-id");
      nodes[i].classList.toggle("dupitem--sel", !!dupsState.sel[id]);
    }
  }

  function dupsById() {
    var map = {};
    dupsState.groups.forEach(function (g) {
      g.items.forEach(function (it) { map[it.id] = it; });
    });
    return map;
  }

  function updateDupsPicked() {
    var map = dupsById();
    var n = 0;
    var bytes = 0;
    for (var k in dupsState.sel) {
      if (!dupsState.sel.hasOwnProperty(k)) { continue; }
      n++;
      if (map[k]) { bytes += map[k].size; }
      else if (dupsState.sizes[k]) { bytes += dupsState.sizes[k]; }
    }
    el.dupsPicked.textContent = n
      ? ("Отмечено: " + n + " · освободится " + fmtSize(bytes))
      : "Ничего не отмечено";
    el.dupsDel.disabled = n === 0;
    el.dupsDel.textContent = n ? ("Удалить отмеченные (" + n + ")") : "Удалить отмеченные";
    if (el.dupsHide) {
      el.dupsHide.disabled = n === 0;
      el.dupsHide.textContent = n ? ("Скрыть отмеченные (" + n + ")") : "Скрыть отмеченные";
    }
  }

  // Групп тысячи, а на экране — 40: набор для уборки считает сервер по всему
  // кэшу (auto=1), иначе «оставить по одному» чистило бы только видимое.
  function dupsAutoPick() {
    if (dupsState.autoBusy) { return; }
    dupsState.autoBusy = true;
    el.dupsPicked.textContent = "Считаю лишние файлы по всем группам…";
    api("/api/duplicates?t=" + dupsState.threshold + "&limit=0&auto=1")
      .then(function (d) {
        dupsState.autoBusy = false;
        var a = d && d.auto;
        if (!a || !(a.ids || []).length) {
          el.dupsPicked.textContent = "Лишних файлов не нашлось";
          return;
        }
        var sel = {};
        var sizes = {};
        var ids = a.ids || [];
        var szs = a.sizes || [];
        for (var i = 0; i < ids.length; i++) {
          sel[ids[i]] = true;
          sizes[ids[i]] = szs[i] || 0;
        }
        dupsState.sel = sel;
        dupsState.sizes = sizes;
        paintDupSel();
        updateDupsPicked();
      })
      .catch(function (e) {
        dupsState.autoBusy = false;
        el.dupsPicked.textContent = "Не получилось: " + e.message;
      });
  }

  function dupsDelete() {
    var ids = [];
    for (var k in dupsState.sel) {
      if (dupsState.sel.hasOwnProperty(k)) { ids.push(Number(k)); }
    }
    if (!ids.length) { return; }
    askConfirm({
      title: "Удалить фото с сервера?",
      text: "Выбрано " + ids.length + " шт. Файлы уедут в корзину на NAS — вернуть можно оттуда.",
      yes: "Удалить",
      onYes: function () {
        el.dupsDel.disabled = true;
        // Пачками по 200: один запрос на 3,5 тысячи файлов идёт минуту,
        // а браузер всё это время не показывает, живой ли экран.
        var CHUNK = 200;
        var done = 0;
        var bad = 0;
        var at = 0;
        function step() {
          var part = ids.slice(at, at + CHUNK);
          if (!part.length) {
            el.dupsSub.textContent = "Удалено " + done + (bad ? (", ошибок " + bad) : "") +
              " · пересчитываю группы";
            loadDups(true);
            return;
          }
          el.dupsSub.textContent = "Удаляю… " + at + " из " + ids.length;
          postJson("/api/admin/photos/delete", { ids: part }).then(function (d) {
            done += (d.ids || []).length;
            bad += (d.errors || []).length;
            at += part.length;
            step();
          }).catch(function (e) {
            el.dupsSub.textContent = "Не получилось удалить: " + e.message +
              " (успело " + done + ")";
            el.dupsDel.disabled = false;
            loadDups(true);
          });
        }
        step();
      }
    });
  }

  // Скрыть вместо удаления: файл остаётся на NAS, но пропадает из галереи.
  // Для дублей это безопаснее — ошибочный клик лечится галочкой «скрытые».
  function dupsHide() {
    var ids = [];
    for (var k in dupsState.sel) {
      if (dupsState.sel.hasOwnProperty(k)) { ids.push(Number(k)); }
    }
    if (!ids.length) { return; }
    askConfirm({
      title: "Скрыть отмеченные фото?",
      text: "Выбрано " + ids.length + " шт. Файлы останутся на NAS и в корзину не поедут — просто пропадут из галереи.",
      yes: "Скрыть",
      danger: false,
      onYes: function () {
        el.dupsHide.disabled = true;
        var CHUNK = 200;
        var done = 0;
        var bad = 0;
        var at = 0;
        function step() {
          var part = ids.slice(at, at + CHUNK);
          if (!part.length) {
            el.dupsSub.textContent = "Скрыто " + done + (bad ? (", ошибок " + bad) : "") +
              " · обновляю группы";
            dupsState.sel = {};
            dupsState.sizes = {};
            loadDups(true);
            return;
          }
          el.dupsSub.textContent = "Скрываю… " + at + " из " + ids.length;
          postJson("/api/admin/photos/hide", { ids: part, on: true }).then(function (d) {
            done += (d.ids || []).length;
            bad += (d.errors || []).length;
            at += part.length;
            step();
          }).catch(function (e) {
            el.dupsSub.textContent = "Не получилось скрыть: " + e.message +
              " (успело " + done + ")";
            el.dupsHide.disabled = false;
          });
        }
        step();
      }
    });
  }

  var PREFS_TAB_KEY = "gallery.prefsTab";

  /** Какая вкладка настроек открыта: «view» (что показывать) или «search». */
  function setPrefsTab(name) {
    var view = name !== "search";
    if (el.prefsTabView) {
      el.prefsTabView.classList.toggle("prefs__tab--on", view);
      el.prefsTabView.setAttribute("aria-selected", view ? "true" : "false");
    }
    if (el.prefsTabSearch) {
      el.prefsTabSearch.classList.toggle("prefs__tab--on", !view);
      el.prefsTabSearch.setAttribute("aria-selected", view ? "false" : "true");
    }
    if (el.prefsPaneView) { el.prefsPaneView.hidden = !view; }
    if (el.prefsPaneSearch) { el.prefsPaneSearch.hidden = view; }
    try { localStorage.setItem(PREFS_TAB_KEY, view ? "view" : "search"); } catch (e) {}
  }

  /**
   * Список спрятанных у себя чужих альбомов с кнопкой «Вернуть».
   * Пусто — так и пишем: пустая рамка выглядела бы поломкой.
   */
  function renderHiddenAlbums() {
    if (!el.prefsHidden) { return; }
    el.prefsHidden.textContent = "";
    var list = state.hiddenAlbums || [];
    if (!list.length) {
      var em = document.createElement("div");
      em.className = "prefs__hiddenempty";
      em.textContent = "Нет скрытых альбомов.";
      el.prefsHidden.appendChild(em);
      return;
    }
    list.forEach(function (a) {
      var row = document.createElement("div");
      row.className = "prefs__hiddenrow";
      var nm = document.createElement("span");
      nm.className = "prefs__hiddenrow__name";
      nm.textContent = a.title;
      nm.title = a.title;
      var back = document.createElement("button");
      back.type = "button";
      back.className = "prefs__hiddenrow__back";
      back.textContent = "Вернуть";
      back.addEventListener("click", function () {
        back.disabled = true;
        hideAlbum(a, false, function (ok) {
          if (!ok) { back.disabled = false; }
        });
      });
      row.appendChild(nm);
      row.appendChild(back);
      el.prefsHidden.appendChild(row);
    });
  }

  function openPrefs() {
    if (!el.prefsDlg) { return; }
    fillPrefsForm();
    // Скрытые альбомы спрашиваем свежими: их могли спрятать в другой вкладке.
    loadAlbums();
    renderHiddenAlbums();
    var tab = "view";
    try { tab = localStorage.getItem(PREFS_TAB_KEY) || "view"; } catch (e) {}
    setPrefsTab(tab);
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
  // Галочки полок применяются сразу, как только их поставили: человек,
  // вернувший блок, уходит на главную ожидая увидеть его там, а не ищет
  // потом, почему он появится только после «Сохранить».
  function applyViewNow() {
    saveViewPrefs(readPrefsForm());
    applyViewPrefs();
  }
  if (el.prefEvents) { el.prefEvents.addEventListener("change", applyViewNow); }
  if (el.prefMems) { el.prefMems.addEventListener("change", applyViewNow); }
  if (el.dupsOpen) { el.dupsOpen.addEventListener("click", openDups); }
  if (el.dupsClose) { el.dupsClose.addEventListener("click", closeDups); }
  if (el.dupsMore) {
    el.dupsMore.addEventListener("click", function () { loadDups(false); });
  }
  if (el.dupsAuto) { el.dupsAuto.addEventListener("click", dupsAutoPick); }
  if (el.dupsHide) { el.dupsHide.addEventListener("click", dupsHide); }
  if (el.dupsDel) { el.dupsDel.addEventListener("click", dupsDelete); }
  if (el.dupsDlg) {
    el.dupsDlg.addEventListener("click", function (e) {
      if (e.target === el.dupsDlg) { closeDups(); }
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !el.dupsDlg.hidden) { closeDups(); }
    });
  }
  if (el.prefsInfo) {
    el.prefsInfo.addEventListener("click", function () {
      notice("Просмотр — что видно на главной: полка «В этот день», " +
             "предложения «Собрать альбом?» и возврат скрытых подборок. " +
             "Скрыть альбом можно в его настройках ⚙");
    });
  }
  if (el.prefsTabView) {
    el.prefsTabView.addEventListener("click", function () { setPrefsTab("view"); });
  }
  if (el.prefsTabSearch) {
    el.prefsTabSearch.addEventListener("click", function () { setPrefsTab("search"); });
  }
  if (el.albumSetHideBtn) {
    el.albumSetHideBtn.addEventListener("click", function () {
      var a = state.albumSet;
      if (!a) { return; }
      el.albumSetHideBtn.disabled = true;
      hideAlbum(a, true, function (ok) {
        el.albumSetHideBtn.disabled = false;
        if (ok) { closeAlbumSet(); }
      });
    });
  }
  if (el.prefsClose) { el.prefsClose.addEventListener("click", closePrefs); }
  if (el.prefsDlg) {
    el.prefsDlg.addEventListener("click", function (e) {
      if (e.target === el.prefsDlg) { closePrefs(); }
    });
  }
  if (el.prefsSave) {
    el.prefsSave.addEventListener("click", function () {
      saveViewPrefs(readPrefsForm());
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
        applyViewPrefs();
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
  // Фильтр «что показывать» — воронка в шапке. Раньше это была группа
  // подписанных кнопок, но три слова в узкой шапке теснили поиск.
  var KIND_LABELS = {
    photo: "только фото", video: "только видео",
    fav: "избранное", notes: "с заметками", hidden: "скрытые"
  };

  function syncKindSeg() {
    if (!el.kindMenu) { return; }
    // Подсказка повторяет название пункта: у админа «фото и видео», у
    // обычного человека — «всё».
    var label = state.kind
      ? (KIND_LABELS[state.kind] || "галерея")
      : (state.isAdmin ? "фото и видео" : "всё");
    el.kindBtn.title = "Что показывать: " + label;
    // Воронка подсвечена, когда включён не «всё»: видно, что лента отфильтрована.
    el.kindBtn.classList.toggle("is-filtered", !!state.kind);
    var items = el.kindMenu.querySelectorAll(".menu__item");
    for (var i = 0; i < items.length; i++) {
      var on = (items[i].getAttribute("data-kind") || "") === state.kind;
      items[i].classList.toggle("menu__item--on", on);
    }
    syncFoldersBtn();
  }

  // Кнопка 📁 синяя не только когда панель раскрыта, но и когда включён фильтр
  // папки или альбома: иначе не видно, что смотришь не всё.
  function syncFoldersBtn() {
    document.body.classList.toggle("folders-filtered",
      !!state.dir || state.album != null);
  }

  // ---------------------------------------------------------- пункты воронки
  // Что показывать обычному пользователю, по-прежнему решает настройка
  // funnel_kinds на сервере: список пунктов просто фильтруется. Галочек
  // в самом меню больше нет — Вова отказался от этой идеи.
  function funnelCode(item) {
    return item.getAttribute("data-kind") || "all";
  }

  function funnelAllOn() {
    return state.funnelKinds.indexOf("all") >= 0;
  }

  /** Разрешён ли пункт обычному пользователю. */
  function funnelEnabled(code) {
    if (code === "all") { return true; }
    if (code === "hidden") { return state.funnelKinds.indexOf("hidden") >= 0; }
    return funnelAllOn() || state.funnelKinds.indexOf(code) >= 0;
  }

  function applyFunnelKinds() {
    if (!el.kindMenu) { return; }
    var items = el.kindMenu.querySelectorAll(".menu__item");
    for (var i = 0; i < items.length; i++) {
      var item = items[i];
      var code = funnelCode(item);
      var on = funnelEnabled(code);
      // «Скрытые» — отдельная галочка, а не запрещённый пункт: серым не рисуем
      // «Всё» с показом спрятанного — пункт только для админа
      if (item.getAttribute("data-adminonly") === "1") {
        item.hidden = !state.isAdmin;
        continue;
      }
      // Первый пункт: у админа «Фото и видео» (всё, кроме спрятанного),
      // у обычного человека — «Всё»: спрятанного ему не показывают вовсе,
      // и лишнее уточнение в названии только сбивало.
      var labelEl = item.querySelector(".menu__item__label");
      if (labelEl && item.getAttribute("data-label-admin")) {
        labelEl.textContent = state.isAdmin
          ? item.getAttribute("data-label-admin")
          : (item.getAttribute("data-label-user") || "Все");
        item.classList.toggle("menu__item--grid", !state.isAdmin);
      }
      item.classList.toggle("menu__item--off", state.isAdmin && !on && code !== "hidden");
      if (!state.isAdmin) { item.hidden = !on; }
    }
    // Обычному пользователю выключили то, что у него сейчас выбрано —
    // возвращаем «всё», иначе он смотрит фильтр, которого у него нет в меню.
    if (!state.isAdmin && state.kind && !funnelEnabled(state.kind)) {
      state.kind = "";
      syncKindSeg();
      writeHash();
      if (state.photos.length) { loadPhotos(true); loadTimeline(); }
    }
  }

  function closeKind() {
    if (!el.kindMenu) { return; }
    el.kindMenu.hidden = true;
    el.kindBtn.setAttribute("aria-expanded", "false");
  }

  if (el.kindBtn) {
    el.kindBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      var open = el.kindMenu.hidden;
      el.kindMenu.hidden = !open;
      el.kindBtn.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        syncKindSeg();
        // Открыли воронку — соседнее меню сортировки закрываем: два
        // выпадающих списка сразу в шапке выглядят как глюк.
        if (typeof closeSort === "function") { closeSort(); }
      }
    });

    el.kindMenu.addEventListener("click", function (e) {
      // Галочек больше нет — от идеи раздавать пункты воронки отказались,
      // меню стало обычным выбором: клик по пункту и есть выбор.
      var item = e.target.closest ? e.target.closest(".menu__item") : null;
      if (!item) { return; }
      var next = item.getAttribute("data-kind") || "";
      closeKind();
      // Любой пункт воронки — это про всю библиотеку, а не про соседей.
      // Гасим режим «похожих» безусловно: «Фото и видео» не меняет kind,
      // и раньше ранний выход оставлял на экране подборку — приходилось
      // перезагружать страницу вручную. Повторный тап по выбранному пункту
      // теперь просто перечитывает ленту, это дешевле, чем застрявший экран.
      state.similar = "";
      state.similarName = "";
      state.kind = next;
      syncKindSeg();
      refreshAll();
    });

    document.addEventListener("click", function (e) {
      if (el.kindMenu.hidden) { return; }
      if (el.kindWrap.contains(e.target)) { return; }
      closeKind();
    });

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && !el.kindMenu.hidden) { closeKind(); }
    });
  }

  /* Первый вход с временным паролем: сервер не отдаёт ничего, пока свой не задан,
     поэтому показываем непроходимый экран поверх галереи. */
  function showPwdGate() {
    var gate = document.getElementById("pwdGate");
    if (!gate) { return; }
    gate.hidden = false;
    document.body.classList.add("no-scroll");
    var form = document.getElementById("pwdForm");
    var err = document.getElementById("pwdErr");
    var btn = document.getElementById("pwdSend");

    function fail(text) {
      err.textContent = text;
      err.hidden = false;
      btn.disabled = false;
    }

    document.getElementById("pwdQuit").addEventListener("click", function () {
      fetch("/api/logout", { method: "POST", credentials: "same-origin" })
        .catch(function () { /* всё равно уходим на вход */ })
        .then(function () { location.href = "/login"; });
    });

    form.addEventListener("submit", function (e) {
      e.preventDefault();
      err.hidden = true;
      var oldPwd = document.getElementById("pwdOld").value;
      var one = document.getElementById("pwdNew").value;
      var two = document.getElementById("pwdNew2").value;
      if (one.length < 6) { fail("Новый пароль: минимум 6 символов"); return; }
      if (one !== two) { fail("Пароли не совпадают"); return; }
      if (one === oldPwd) { fail("Новый пароль должен отличаться от временного"); return; }
      btn.disabled = true;
      fetch("/api/password", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "Accept": "application/json" },
        body: JSON.stringify({ old: oldPwd, new: one })
      }).then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (d) {
          if (!r.ok || !d.ok) {
            fail(d.error || ("Не получилось: HTTP " + r.status));
            return;
          }
          // Новая сессия уже в куке — просто перечитываем страницу.
          location.reload();
        });
      }).catch(function () { fail("Нет связи с сервером"); });
    });

    setTimeout(function () { document.getElementById("pwdOld").focus(); }, 50);
  }

  /**
   * Свои права. Читаем не только при загрузке: админ может поменять учётку,
   * пока вкладка открыта, и тогда кнопки должны появиться без перезагрузки.
   */
  function loadMe() {
  api("/api/me").then(function (d) {
    if (d.must_change) { showPwdGate(); }
    if (d.user) {
      el.whoami.textContent = d.user.username;
      // Права на медиа приходят с сервера готовыми: админ — всегда да,
      // обычный человек — если ему поставили галочку в карточке.
      state.canHide = !!d.can_hide;
      state.canDelete = !!d.can_delete;
      if (el.lbHide) { el.lbHide.hidden = !state.canHide; }
      el.lbDelete.hidden = !state.canDelete;
      // «Только альбомы»: ленты по папкам у человека нет вовсе, значит и
      // кнопки 📁 быть не должно. Админ всегда видит папки.
      state.albumsOnly = !!d.user.albums_only && !d.user.is_admin;
      state.phoneUpload = !!d.user.phone_upload;
      applyAlbumsOnly();
      if (d.user.is_admin) {
        state.isAdmin = true;
        if (el.adminBox) { el.adminBox.hidden = false; }
        if (el.dupsOpen) { el.dupsOpen.hidden = false; }
        el.adminlink.hidden = false;
        el.rescan.hidden = false;
        if (el.kindHiddenItem) { el.kindHiddenItem.hidden = false; }
        // ключик «кому виден альбом» рисуется только админу —
        // список уже мог отрисоваться до ответа /api/me
        renderAlbums();
      }
      syncSelBar();
    }
    if (d.funnel_kinds && d.funnel_kinds.length) { state.funnelKinds = d.funnel_kinds; }
    applyFunnelKinds();
    state.searchReady = !!d.search;
    state.searchMode = d.search_mode === "button" ? "button" : "auto";
    if (d.search_delay_ms != null) { setSearchDelay(d.search_delay_ms); }
    syncMode();
  }).catch(function () {
    state.searchReady = false;
    state.searchMode = "auto";
    syncMode();
  });
  }

  loadMe();
  // вернулись во вкладку — перечитываем права (админ мог всё поменять)
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") { loadMe(); }
  });

  applyHash();
  syncSort();
  syncKindSeg();
  initFoldersBar();
  loadFolders();
  loadAlbums();
  loadTimeline();
  renderCrumbs();
  // Блоки на главной включаются настройками вида (⚙), поэтому не зовём
  // loadMemories()/loadEvents() напрямую — иначе выключенный блок вернётся.
  applyViewPrefs();
  loadPhotos(true);
  pollScan();
})();
