/* Гостевая страница общей ссылки.
   Лежит отдельным файлом: CSP пускает только свои скрипты (script-src 'self'),
   а инлайновый <script> браузер молча не выполняет — страница оставалась пустой. */
(function () {
  // Значения приходят из data-атрибутов <body>: инлайновый script запрещён
  // политикой CSP (`script-src 'self'`), а подстановка в текст скрипта меняла
  // бы его хеш на каждый токен. Так файл статический и кешируется.
  var ds = (document.body && document.body.dataset) || {};
  var TOKEN = ds.token || "";
  var CAN_UPLOAD = ds.upload === "1";
  var LOCKED = ds.lock === "1";
  var base = "/g/" + TOKEN;
  var grid = document.getElementById("grid");
  var cnt = document.getElementById("cnt");
  var empty = document.getElementById("empty");
  var prog = document.getElementById("prog");
  var bar = document.getElementById("bar");
  var log = document.getElementById("log");
  var addBtn = document.getElementById("add");
  var fileInput = document.getElementById("file");
  var view = document.getElementById("view");

  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function say(text, bad) {
    var d = el("div", bad ? "bad" : "", text);
    log.appendChild(d);
    log.scrollTop = log.scrollHeight;
  }

  function tile(p) {
    var cell = el("div", "cell");
    var img = el("img");
    img.loading = "lazy";
    img.src = p.kind === "video" ? (p.poster || p.thumb) : p.thumb;
    img.alt = p.name || "";
    cell.appendChild(img);
    if (p.kind === "video") cell.appendChild(el("div", "play", "▶"));
    cell.addEventListener("click", function () { open(p); });
    return cell;
  }

  function open(p) {
    var inner = document.getElementById("vinner");
    inner.textContent = "";
    if (p.kind === "video") {
      var v = document.createElement("video");
      v.src = p.full; v.controls = true; v.autoplay = true;
      v.setAttribute("playsinline", "");
      if (p.poster) v.poster = p.poster;
      inner.appendChild(v);
    } else {
      var i = el("img");
      i.src = p.full;
      inner.appendChild(i);
    }
    view.className = "on";
  }
  document.getElementById("vclose").addEventListener("click", function () {
    view.className = "";
    document.getElementById("vinner").textContent = "";
  });

  function render(items) {
    grid.textContent = "";
    for (var i = 0; i < items.length; i++) grid.appendChild(tile(items[i]));
    empty.style.display = items.length ? "none" : "";
  }

  function patchCount(n) {
    cnt.textContent = n ? String(n) : "";
  }

  function load() {
    return fetch("/api/guest/" + encodeURIComponent(TOKEN) + "/list?limit=200", { credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (d) { return { s: r.status, d: d }; }); })
      .then(function (o) {
        if (o.s === 401 && o.d && o.d.lock) { showLock(); return; }
        if (o.s !== 200) { say(o.d && o.d.error ? o.d.error : ("ошибка " + o.s), true); return; }
        patchCount(o.d.total);
        render(o.d.items || []);
        if (o.d.upload && CAN_UPLOAD) addBtn.style.display = "";
      })
      .catch(function () { say("нет связи с сервером", true); });
  }

  function showLock() {
    document.getElementById("lock").style.display = "";
  }

  document.getElementById("unlock").addEventListener("click", function () {
    var pwd = document.getElementById("pwd").value;
    var err = document.getElementById("lockerr");
    err.textContent = "";
    fetch("/api/guest/" + encodeURIComponent(TOKEN) + "/unlock", {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: pwd })
    }).then(function (r) { return r.json().then(function (d) { return { s: r.status, d: d }; }); })
      .then(function (o) {
        if (o.s === 200) { document.getElementById("lock").style.display = "none"; load(); }
        else err.textContent = (o.d && o.d.error) || "не пустило";
      })
      .catch(function () { err.textContent = "нет связи"; });
  });

  addBtn.addEventListener("click", function () { fileInput.click(); });
  fileInput.addEventListener("change", function () {
    var files = Array.prototype.slice.call(fileInput.files || []);
    fileInput.value = "";
    if (files.length) run(files);
  });

  function send(file) {
    return new Promise(function (res, rej) {
      var x = new XMLHttpRequest();
      x.open("POST", "/api/guest/" + encodeURIComponent(TOKEN) + "/upload");
      x.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
      x.setRequestHeader("Content-Type", "application/octet-stream");
      x.upload.onprogress = function (e) {
        if (e.lengthComputable) bar.firstChild.style.width = (e.loaded / e.total * 100) + "%";
      };
      x.onload = function () {
        var d = null;
        try { d = JSON.parse(x.responseText); } catch (e) {}
        if (x.status >= 200 && x.status < 300) res(d || {});
        else rej(new Error((d && d.error) || ("HTTP " + x.status)));
      };
      x.onerror = function () { rej(new Error("нет связи")); };
      x.send(file);
    });
  }

  function run(files) {
    addBtn.disabled = true;
    bar.style.display = "";
    var i = 0, ok = 0, bad = 0;
    function next() {
      if (i >= files.length) {
        bar.style.display = "none";
        prog.textContent = "Готово: " + ok + (bad ? ", с ошибкой " + bad : "");
        addBtn.disabled = false;
        load();
        return;
      }
      var f = files[i++];
      prog.textContent = "Загружаю " + i + " из " + files.length + ": " + f.name;
      bar.firstChild.style.width = "0";
      send(f).then(function () {
        ok++; say("✓ " + f.name);
        next();
      }).catch(function (e) {
        bad++; say("✕ " + f.name + " — " + e.message, true);
        next();
      });
    }
    next();
  }

  if (LOCKED) showLock(); else load();
})();
