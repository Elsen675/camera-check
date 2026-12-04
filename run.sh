#!/usr/bin/env bash
# Kamera Nəzarət Sistemi — Linux/macOS başlatma skripti
set -euo pipefail
cd "$(dirname "$0")"

PY=""
for cand in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    PY="$cand"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3.11+ tapılmadı. Quraşdırın: https://www.python.org/downloads/" >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  echo "Virtual mühit yaradılır (.venv)..."
  "$PY" -m venv .venv
fi

if ! cmp -s requirements.txt .venv/requirements.installed; then
  echo "Paketlər quraşdırılır (ilk dəfə bir neçə dəqiqə çəkə bilər)..."
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
  cp requirements.txt .venv/requirements.installed
fi

[ -f .env ] || cp .env.example .env

echo "Proqram başladılır: http://localhost:8000  (dayandırmaq: Ctrl+C)"
exec .venv/bin/python -m app "$@"
