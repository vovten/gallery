"""HTML-страницы, которые отдаются как есть.

Шаблон один: гостевая страница общей ссылки. Он лежит отдельно от
обработчика, потому что это вёрстка, а не логика — и потому что иначе он
раздувает модуль с маршрутами на три сотни строк.
"""


GUEST_PAGE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<title>{{TITLE}} — общий альбом</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: #0b0d12; color: #e7ecf5;
    font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    -webkit-font-smoothing: antialiased; padding-bottom: env(safe-area-inset-bottom);
  }
  header {
    position: sticky; top: 0; z-index: 5; display: flex; align-items: center;
    gap: 10px; padding: 12px 14px calc(12px + env(safe-area-inset-top));
    background: rgba(11,13,18,.92); backdrop-filter: blur(8px);
    border-bottom: 1px solid #1d2230;
  }
  h1 { font-size: 16px; font-weight: 600; margin: 0; flex: 1; min-width: 0;
       overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cnt { color: #8a93a6; font-size: 13px; white-space: nowrap; }
  .btn {
    display: inline-flex; align-items: center; gap: 7px; border: 0;
    background: #2c6ef2; color: #fff; font: inherit; font-weight: 600;
    padding: 9px 14px; border-radius: 10px; cursor: pointer;
  }
  .btn:active { transform: scale(.98); }
  .btn:disabled { opacity: .55; }
  .btn--ghost { background: #1a1f2b; color: #cfd6e6; font-weight: 500; }
  main { padding: 10px 12px 40px; }
  .grid {
    display: grid; gap: 4px; grid-template-columns: repeat(auto-fill, minmax(108px, 1fr));
  }
  .cell {
    position: relative; padding-top: 100%; border-radius: 8px; overflow: hidden;
    background: #141924; cursor: pointer;
  }
  .cell img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
  .cell .play {
    position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    font-size: 26px; color: #fff; text-shadow: 0 1px 6px rgba(0,0,0,.7); pointer-events: none;
  }
  .hint { color: #8a93a6; text-align: center; padding: 30px 10px; }
  .lock { max-width: 340px; margin: 60px auto; padding: 0 16px; text-align: center; }
  .lock h2 { font-size: 17px; margin: 0 0 8px; }
  .lock p { color: #8a93a6; margin: 0 0 16px; }
  input[type=password] {
    width: 100%; padding: 11px 13px; border-radius: 10px; border: 1px solid #2a3244;
    background: #11151f; color: inherit; font: inherit; margin-bottom: 10px;
  }
  .err { color: #ff8d8d; font-size: 13px; min-height: 18px; margin-top: 8px; }
  #prog { margin: 0 0 10px; font-size: 13px; color: #9fb0cc; min-height: 18px; }
  .bar { height: 4px; background: #1b2130; border-radius: 3px; overflow: hidden; margin-top: 6px; }
  .bar > i { display: block; height: 100%; width: 0; background: #2c6ef2; transition: width .15s; }
  #log { font-size: 12.5px; color: #8a93a6; margin-top: 6px; }
  #log div { padding: 2px 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #log .bad { color: #ff8d8d; }
  #view {
    position: fixed; inset: 0; z-index: 20; display: none; background: #05070b;
    align-items: center; justify-content: center;
  }
  #view.on { display: flex; }
  #view img, #view video { max-width: 100%; max-height: 100%; }
  #view .close {
    position: absolute; top: calc(10px + env(safe-area-inset-top)); right: 12px;
    width: 40px; height: 40px; border-radius: 50%; border: 0; background: rgba(255,255,255,.14);
    color: #fff; font-size: 20px; line-height: 1; cursor: pointer;
  }
  .foot { color: #5f687a; font-size: 12px; text-align: center; margin-top: 22px; }
</style>
</head>
<body>
<header>
  <h1>{{TITLE}}</h1>
  <span class="cnt" id="cnt">{{COUNT}}</span>
  <button class="btn" id="add" style="display:none">Загрузить</button>
</header>
<main>
  <div id="lock" class="lock" style="display:none">
    <h2>Альбом под паролем</h2>
    <p>Введите пароль, который прислали вместе со ссылкой.</p>
    <input type="password" id="pwd" autocomplete="current-password" placeholder="Пароль">
    <button class="btn" id="unlock" style="width:100%">Открыть</button>
    <div class="err" id="lockerr"></div>
  </div>
  <div id="prog"></div>
  <div class="bar" id="bar" style="display:none"><i></i></div>
  <div id="log"></div>
  <div class="grid" id="grid"></div>
  <div class="hint" id="empty" style="display:none">Пока пусто</div>
  <div class="foot">Общий альбом галереи</div>
</main>
<div id="view"><button class="close" id="vclose">✕</button><div id="vinner"></div></div>
<input type="file" id="file" accept="image/*,video/*" multiple style="display:none">
<script>
(function () {
  var TOKEN = "{{TOKEN}}";
  var CAN_UPLOAD = "{{UPLOAD}}" === "1";
  var LOCKED = "{{LOCK}}" === "1";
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
</script>
</body>
</html>
"""

