(function () {
var form = document.getElementById("loginform");
var msg = document.getElementById("msg");
var btn = document.getElementById("submit");

// Глазик: показать/скрыть пароль. Кнопка не должна отправлять форму.
var pwd = document.getElementById("password");
var view = document.getElementById("pwdview");
function setVisible(on) {
  pwd.type = on ? "text" : "password";
  view.setAttribute("aria-pressed", on ? "true" : "false");
  view.setAttribute("aria-label", on ? "Скрыть пароль" : "Показать пароль");
  view.title = on ? "Скрыть пароль" : "Показать пароль";
  view.classList.toggle("pwdview--on", on);
}
view.addEventListener("click", function () {
  setVisible(pwd.type === "password");
  // Возвращаем фокус в поле, чтобы можно было сразу править.
  pwd.focus();
  try {
    var n = pwd.value.length;
    pwd.setSelectionRange(n, n);
  } catch (e) { /* некоторые типы input не поддерживают */ }
});

// Ссылка на APK: спрашиваем версию и показываем, только если файл есть.
fetch("/api/app/version", { credentials: "same-origin" })
  .then(function (r) { return r.json(); })
  .then(function (v) {
    var a = document.getElementById("getApp");
    if (!a || !v || !v.ok || !v.version) { return; }
    var mb = (v.size / 1048576).toFixed(1);
    // «Версия 1.4.0 для Android»: номер относится к приложению, а не к системе —
    // иначе читается как «версия Android 1.4.0». Размер только в подсказке.
    document.getElementById("getAppText").textContent =
      "Скачать версию " + v.version + " для Android";
    a.title = "Android · версия " + v.version + " · " + mb + " МБ";
    a.setAttribute("download", "gallery-mobile-" + v.version + ".apk");
    a.hidden = false;
  })
  .catch(function () { /* нет связи — просто не показываем */ });

function fail(text) {
  msg.textContent = text || "Неверный логин или пароль";
  msg.className = "authmsg authmsg--error";
  btn.disabled = false;
  btn.textContent = "Войти";
}

form.addEventListener("submit", function (e) {
  e.preventDefault();
  btn.disabled = true;
  btn.textContent = "Проверяю…";
  msg.textContent = "";
  msg.className = "authmsg";

  fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({
      username: document.getElementById("username").value.trim(),
      password: document.getElementById("password").value,
      remember: document.getElementById("remember").checked
    })
  }).then(function (r) {
    return r.json().catch(function () { return {}; }).then(function (d) {
      return { ok: r.ok, data: d };
    });
  }).then(function (res) {
    if (res.ok) {
      var next = new URLSearchParams(location.search).get("next");
      location.href = next && next.charAt(0) === "/" ? next : "/";
    } else {
      fail(res.data && res.data.error);
    }
  }).catch(function () {
    fail("Сервер недоступен");
  });
});
})();
