#!/usr/bin/env bash
# Abre a interface grafica no Linux. Torne executavel uma vez: chmod +x iniciar_monitor_precos.sh
cd "$(dirname "$0")" || exit 1

if [ ! -x ".venv/bin/python" ] || ! .venv/bin/python -c "import customtkinter, PIL, playwright, src.service" >/dev/null 2>&1; then
    echo "Preparando o ambiente (primeira execucao ou reparo)..."
    PY="$(command -v python3 || command -v python)"
    [ -z "$PY" ] && { echo "Python 3 nao encontrado."; exit 1; }
    "$PY" setup_env.py || { echo "Falha no setup."; exit 1; }
fi

if ! .venv/bin/python -c "import tkinter" >/dev/null 2>&1; then
    echo "tkinter ausente. Instale: sudo apt install python3-tk  (Debian/Ubuntu)"
    exit 1
fi

exec .venv/bin/python gui.py
