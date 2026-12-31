# Развёртывание на NAS

## Что это

Приложение на Python (stdlib + Pillow), которое сканирует фотографии на NAS,
строит индекс в SQLite и отдаёт веб-галерею с папками, поиском и лайтбоксом.

- **URL:** http://<NAS-IP>:8091
- **Контейнер:** `gallery`, `--restart unless-stopped`, healthcheck `healthy`
- **Порт:** 8091 → 80
- **Исходники на NAS:** `<NAS-PATH>/gallery/`

## Что проиндексировано

24806 файлов, 60.4 GB:

| Корень | Файлов |
|---|---|
| `/photos/user` (`<NAS-PATH>/User`) | 17050 |
| `/photos/public` (`<NAS-PATH>/public_photo_video`) | 7560 |
| `/photos/media` (`<NAS-PATH>/Media/photo`) | 196 |

Сканирование заняло ~7.5 минут (≈55 файлов/с). Повторный запуск инкрементальный:
неизменённые файлы пропускаются, удалённые — вычищаются из базы.

## Архитектура

- **Индекс:** SQLite в `/data/gallery.db` (WAL). Таблица `photos`
  (`id, path UNIQUE, root, rel, name, ext, size, mtime, taken, w, h, err`).
- **EXIF:** `DateTimeOriginal (36867)` → `DateTime (306)` → `mtime`.
- **Миниатюры:** рендерятся по требованию в `/cache/<size>/<sha1[:2]>/<sha1>.jpg`.
  400 px для сетки, 1600 px для лайтбокса, JPEG q82, `exif_transpose`.
  Ключ кэша = путь + mtime_ns + размер → правка файла автоматически инвалидирует кэш.
- **HEIC/HEIF:** через `pillow-heif`, иначе iPhone-фото не открывались бы.
- **Сканер:** фоновый поток, прогресс в `/api/scan`.
- **Безопасность путей:** `safe_path()` — realpath обязан лежать под одним из корней.
  Проверено: `/img/full/?p=/etc/passwd` → 404.

## API

- `GET /health` — состояние + наличие PIL/HEIF
- `GET /api/scan` — прогресс сканирования
- `POST /api/scan` — запустить пересканирование
- `GET /api/stats` — количество, объём, разбивка по корням
- `GET /api/timeline?dir&q` — дерево год → 12 месяцев со счётчиками
- `GET /api/folders?parent=<path>` — подпапки с числом фото
- `GET /api/photos?offset&limit&dir&q&sort&year&month` — список (сортировки: `taken_desc`,
  `taken_asc`, `name_asc`, `size_desc`)
- `GET /img/thumb/?p=<path>` — миниатюра 400 px
- `GET /img/preview/?p=<path>` — превью 1600 px
- `GET /img/full/?p=<path>` — оригинал (с поддержкой `Range`)

## Хронология (год → месяц)

Фото группируются по дате съёмки: `COALESCE(taken, mtime)` — EXIF `DateTimeOriginal`,
а если его нет — mtime файла. Всё в локальном времени (`'localtime'` в `strftime`).

- `GET /api/timeline?dir&q` → `{total, years:[{year, count, months:[{month, count} ×12]}]}`.
  Месяцы всегда 12, нулевые тоже — UI рисует их неактивными, сетка не «прыгает».
  Учитывает фильтры папки и поиска, но не фильтр года/месяца (иначе дерево схлопнулось бы).
- `GET /api/photos?...&year&month` — фильтр через `strftime('%Y'/'%m', …)`.
  `month` работает только вместе с `year`; невалидные значения игнорируются молча.

**UI:** горизонтальная полоса годов («Все» + каждый год со счётчиком), под ней сетка
12 месяцев выбранного года + «Весь <год>». Клик по активному году/месяцу снимает выбор.
Состояние живёт в `location.hash` (`#year=2022&month=6`) — ссылкой можно поделиться,
«Назад» в браузере работает. Смена папки или поиска сбрасывает год/месяц.

Счётчики с неразрывными пробелами (`24 806`). Запросы по индексу — ~0,1 с на 24 806 фото.

## Что было сломано и починено

1. **Индексировался мусор из корзины.** Файлы `.trashed-*` (296 штук) попадали
   в галерею. Добавлены `SKIP_FILE_PREFIXES = (".trashed-", ".@__thumb", "@eaDir", "._")`
   и `SKIP_FILE_NAMES`. Повторное сканирование вычистило их из базы (`removed=296`).
2. **Большие панорамы не читались.** 18 файлов падали на лимите Pillow
   (178 956 970 пикселей). Поднял `Image.MAX_IMAGE_PIXELS = 400_000_000` —
   ошибок стало 14 вместо 32.
3. **Файлы с ошибкой кэшировались как «обработанные».** Инкрементальный скан
   их пропускал. Теперь строки с `err IS NOT NULL` перечитываются всегда.

## Осталось 14 битых файлов

Реально повреждённые JPEG/HEIC (не проблема кода): `public/IMG_20220728_*.jpg`,
2 файла Huawei P30 Lite, 2 HEIC из `ksusha/sync`, 1 из `ura`. В галерее они
показываются заглушкой с именем файла.

## Пересборка

```bash
cd <NAS-PATH>/gallery
D=docker
$D stop gallery && $D rm gallery
$D build -t gallery:latest .
$D run -d --name gallery --restart unless-stopped -p 8091:80 \
  --memory=550m --memory-swap=1400m --cpus=1.2 \
  --log-opt max-size=10m --log-opt max-file=2 \
  -v <NAS-PATH>/User:/photos/user:ro \
  -v <NAS-PATH>/public_photo_video:/photos/public:ro \
  -v <NAS-PATH>/Media/photo:/photos/media:ro \
  -v <NAS-PATH>/gallery/data:/data \
  -v <NAS-PATH>/gallery/cache:/cache \
  -e PHOTO_ROOTS=/photos/user:/photos/public:/photos/media \
  -e THUMB_SIZE=400 -e PREVIEW_SIZE=1600 \
  -e SCAN_ON_START=0 -e RESCAN_SECONDS=0 -e SHARE_TTL_DAYS=30 \
  -e TRUSTED_PROXIES=<proxy-ip> \
  gallery:latest
```

**Обязательно `SCAN_ON_START=0`**: автосканирование 24 806 файлов при старте
дважды уронило NAS по памяти (OOM). Скан — только вручную кнопкой ↻.

## Поделиться фото

В лайтбоксе кнопка **«🔗 Поделиться»** (или клавиша `S`): создаётся публичная
ссылка вида `http://<host>:8091/share/<token>`, которая открывается **без входа**.
Страница отдаёт `og:image`, поэтому мессенджеры показывают превью.
Готовые кнопки: Telegram, WhatsApp, Viber, ВКонтакте, Одноклассники, E-mail +
«Копировать» и системное меню (`navigator.share` на мобильном).

- Срок жизни ссылки — `SHARE_TTL_DAYS` (по умолчанию 30 дней; `0` = бессрочно).
- Повторный шаринг того же файла тем же пользователем возвращает ту же ссылку.
- «Удалить ссылку» отзывает её немедленно (только автор ссылки).
- Просмотры считаются в таблице `shares`.
- `navigator.clipboard` работает только в HTTPS/localhost — на LAN по http
  срабатывает fallback: ссылка выделяется, дальше Ctrl+C.
- Ссылка живёт, пока файл физически на месте; удалённый файл → 404.

## Замечания

- Контейнер работает от **root**: фото на NAS принадлежат uid 0,
  а `public_photo_video` имеет права 770 — не-root их не прочитает.
  Корни смонтированы **read-only**, пишутся только `/data` и `/cache`.
- Авторизация включена: вход по логину/паролю, сессионная кука `gallery_sid`
  (HttpOnly, SameSite=Lax), права — по префиксам путей (`user_roots`).
- `/health` намеренно публичный — его дёргает Docker healthcheck.
- Публичные ссылки `/share/<token>` — единственное, что открыто без входа кроме `/health` и `/login`.
- `/cache` растёт по мере просмотра. При 24806 фото полный кэш миниатюр
  будет ~1–2 GB. 20 MB после первых просмотров.

## Раскладка репозитория и запуск (с 31.12.2026, ветка `refactor/maven-layout`)

Код переехал в `src/gallery/`, статика — в `web/`, запуск через `python -m gallery`
(или консольная команда `gallery` после `pip install .`). Путь к статике берётся из
`STATIC_DIR`, по умолчанию — `<корень репозитория>/web`.

```
src/gallery/app.py      HTTP-сервер и вся доменная логика (пока монолит)
src/gallery/auth.py     пользователи, сессии, права на каталоги
src/gallery/uploads.py  приём файлов с телефона
web/                    index.html, app.js, styles.css, admin.*, login, newyear.js
```

Docker-образ ставит пакет внутрь (`pip install --no-deps .`) и стартует
`python -m gallery`; `web/` копируется в `/app/web`, `STATIC_DIR=/app/web`.

**Важно для деплоя:** прежние скрипты (`deploy_app2.py`, `push_file.py`) копировали
один файл `app.py` в `/app/app.py`. После переезда копировать нужно каталог
`src/gallery/` целиком (и `web/` при правке фронта). Пока ветка не слита в `main`,
процедура на прод не применяется — новый деплой-скрипт появится на этапе P5.
