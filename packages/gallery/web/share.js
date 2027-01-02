/* Публичная страница одного фото: кнопка «Открыть галерею».
   Отдельный файл, потому что CSP пускает только свои скрипты
   (script-src 'self') — инлайновый <script> браузер не выполняет. */
// На Android сначала пробуем приложение: intent:// понимает Chrome и
// большинство андроид-браузеров, а browser_fallback_url вернёт на веб,
// если приложения нет. На остальных платформах — обычная ссылка.
document.getElementById('openApp').addEventListener('click', function (e) {
  if (!/android/i.test(navigator.userAgent)) { return; }
  e.preventDefault();
  var fallback = location.origin + '/login';
  var intent = 'intent://open#Intent;scheme=gallerymobile;package=ru.volk.gallerymobile'
    + ';S.browser_fallback_url=' + encodeURIComponent(fallback) + ';end';
  var timer = setTimeout(function () { location.href = fallback; }, 1200);
  document.addEventListener('visibilitychange', function () { clearTimeout(timer); });
  location.href = intent;
});
