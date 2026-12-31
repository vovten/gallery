/* Новогоднее настроение: снегопад и гирлянда.
 *
 * Снег рисуется на canvas поверх интерфейса, но с pointer-events: none и
 * маленькой прозрачностью — читать под ним можно. Частиц немного (60 на
 * 1280 px), они не перерисовываются, когда вкладка скрыта: анимация на
 * фоне — это батарея, а не праздник.
 *
 * Уважаем prefers-reduced-motion: тогда просто нет снега.
 */
(function () {
  "use strict";

  var reduce = window.matchMedia &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) { return; }

  // Гирлянда вверху: три десятка лампочек, цвет и фаза чередуются в CSS.
  // Тонкая полоса, не перехватывает касания и не сдвигает вёрстку.
  var garland = document.createElement("div");
  garland.className = "garland";
  garland.setAttribute("aria-hidden", "true");
  for (var g = 0; g < 48; g++) {
    var lamp = document.createElement("span");
    lamp.className = "garland__lamp";
    garland.appendChild(lamp);
  }
  document.body.appendChild(garland);

  var canvas = document.createElement("canvas");
  canvas.id = "snow";
  canvas.setAttribute("aria-hidden", "true");
  document.body.appendChild(canvas);

  var ctx = canvas.getContext("2d");
  var flakes = [];
  var W = 0, H = 0, DPR = 1;

  function resize() {
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    W = window.innerWidth;
    H = window.innerHeight;
    canvas.width = Math.floor(W * DPR);
    canvas.height = Math.floor(H * DPR);
    canvas.style.width = W + "px";
    canvas.style.height = H + "px";
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    // Снежинок тем больше, чем шире окно, но не бесконечно: на 4K это не
    // метель, а завеса.
    var want = Math.min(90, Math.round(W / 22));
    flakes = [];
    for (var i = 0; i < want; i++) {
      flakes.push(makeFlake(true));
    }
  }

  function makeFlake(anywhere) {
    var r = Math.random();
    var size = r < 0.6 ? 1 + Math.random() : (r < 0.9 ? 2 + Math.random() : 3 + Math.random());
    return {
      x: Math.random() * W,
      y: anywhere ? Math.random() * H : -10 - Math.random() * 40,
      r: size,
      // крупные падают быстрее — так снег читается как объёмный
      vy: 14 + size * 9 + Math.random() * 12,
      // боковое качание: своя фаза и амплитуда у каждой
      amp: 6 + Math.random() * 18,
      phase: Math.random() * Math.PI * 2,
      speed: 0.35 + Math.random() * 0.5,
      alpha: 0.25 + Math.random() * 0.45
    };
  }

  var last = 0;
  var running = true;

  function frame(ts) {
    if (!running) { return; }
    if (!last) { last = ts; }
    var dt = Math.min((ts - last) / 1000, 0.05);
    last = ts;

    ctx.clearRect(0, 0, W, H);
    for (var i = 0; i < flakes.length; i++) {
      var f = flakes[i];
      f.y += f.vy * dt;
      f.phase += f.speed * dt;
      if (f.y - f.r > H + 4) {
        // ушла за низ — рождается заново сверху, чтобы поток не кончался
        flakes[i] = makeFlake(false);
        continue;
      }
      var x = f.x + Math.sin(f.phase) * f.amp;
      ctx.beginPath();
      ctx.fillStyle = "rgba(214,231,255," + f.alpha.toFixed(2) + ")";
      ctx.arc(x, f.y, f.r, 0, Math.PI * 2);
      ctx.fill();
    }
    window.requestAnimationFrame(frame);
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) {
      running = false;
    } else if (!running) {
      running = true;
      last = 0;
      window.requestAnimationFrame(frame);
    }
  });

  var rt = null;
  window.addEventListener("resize", function () {
    if (rt) { window.clearTimeout(rt); }
    rt = window.setTimeout(resize, 250);
  });

  resize();
  window.requestAnimationFrame(frame);
})();
