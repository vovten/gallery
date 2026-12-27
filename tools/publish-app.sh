#!/bin/sh
# Выложить новую сборку мобильного приложения на сервер галереи.
#
#   tools/publish-app.sh путь/к/app-debug.apk 1.2.0 87
#
# После этого APK сразу доступен по /app.apk, а на главной странице
# появляется кнопка «скачать приложение» с этой версией.
#
# Нужен админский cookie сессии:
#   export GALLERY_SID=...        (или положить строку в ~/.config/gallery/sid)
set -eu

APK=${1:?укажите путь к .apk}
VER=${2:?укажите версию, например 1.2.0}
CODE=${3:-0}
BASE=${GALLERY_URL:-http://192.168.1.51:8091}

SID=${GALLERY_SID:-}
if [ -z "$SID" ] && [ -f "$HOME/.config/gallery/sid" ]; then
  SID=$(cat "$HOME/.config/gallery/sid")
fi
if [ -z "$SID" ]; then
  echo "нет cookie: задайте GALLERY_SID или положите его в ~/.config/gallery/sid" >&2
  exit 1
fi

[ -f "$APK" ] || { echo "файл не найден: $APK" >&2; exit 1; }

echo "загружаю $APK ($(wc -c < "$APK") байт) как $VER ($CODE) → $BASE"
curl -sS -X POST "$BASE/api/admin/app" \
  -H "Cookie: gallery_sid=$SID" \
  -H "X-App-Version: $VER" \
  -H "X-App-Code: $CODE" \
  -H "Content-Type: application/octet-stream" \
  --data-binary "@$APK"
echo
curl -sS "$BASE/api/app/version"
echo
