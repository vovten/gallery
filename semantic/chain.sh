#!/bin/bash
# Ждёт завершения fetch, потом лица, потом векторы. Один лог.
cd /home/vovten/projects/gallery-semantic || exit 1
PY=.venv/bin/python

# ждём, пока fetch-процесс жив
while pgrep -f "backfill.py fetch" > /dev/null; do
  sleep 30
done
echo "=== $(date +%H:%M:%S) fetch завершён, старт faces" >> logs_chain.log
$PY backfill.py faces >> logs_chain.log 2>&1
echo "=== $(date +%H:%M:%S) faces готовы, старт vec" >> logs_chain.log
$PY backfill.py vec >> logs_chain.log 2>&1
echo "=== $(date +%H:%M:%S) ВСЁ ГОТОВО" >> logs_chain.log
