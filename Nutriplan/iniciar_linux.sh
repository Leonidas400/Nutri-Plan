#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS_DIR="$APP_DIR/.local-tools"
UV="$TOOLS_DIR/bin/uv"
VENV="$APP_DIR/venv"
PYTHON="$VENV/bin/python"
CONFIG_FILE="$APP_DIR/nutriplan.config.json"

# Caminho do RuFaS: primeiro argumento > RUFAS_PATH > nutriplan.config.json.
RUFAS_PATH="${RUFAS_PATH:-}"
if [[ -z "$RUFAS_PATH" && -n "${1:-}" && "${1:-}" != --* ]]; then
  RUFAS_PATH="$1"
fi
if [[ -z "$RUFAS_PATH" && -f "$CONFIG_FILE" ]]; then
  RUFAS_PATH="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("rufas_path", ""))' "$CONFIG_FILE" 2>/dev/null || true)"
fi
if [[ -z "$RUFAS_PATH" ]]; then
  echo 'Informe o caminho do RuFaS via RUFAS_PATH, primeiro argumento ou nutriplan.config.json.' >&2
  exit 1
fi
RUFAS_PATH="$(cd "$RUFAS_PATH" && pwd)"
if [[ ! -d "$RUFAS_PATH/RUFAS" || ! -f "$RUFAS_PATH/input/data/feed/NASEM_Comp_with_TDN.csv" ]]; then
  echo "Caminho RuFaS inválido: $RUFAS_PATH (esperado RUFAS/ e input/data/feed/NASEM_Comp_with_TDN.csv)." >&2
  exit 1
fi
export RUFAS_PATH

export UV_PYTHON_INSTALL_DIR="$TOOLS_DIR/python"
export UV_CACHE_DIR="$TOOLS_DIR/cache"
export UV_PYTHON_BIN_DIR="$TOOLS_DIR/bin"
export PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}"

if [[ ! -x "$UV" ]]; then
  command -v curl >/dev/null 2>&1 || { echo 'curl é necessário para baixar o gerenciador uv.' >&2; exit 1; }
  mkdir -p "$TOOLS_DIR/bin"
  INSTALLER="$(mktemp)"
  trap 'rm -f "$INSTALLER"' EXIT
  curl -LsSf https://astral.sh/uv/install.sh -o "$INSTALLER"
  UV_UNMANAGED_INSTALL="$TOOLS_DIR/bin" sh "$INSTALLER"
  rm -f "$INSTALLER"
  trap - EXIT
fi

# O projeto exige Python >=3.12,<3.14; o Python gerenciado fica somente nesta pasta.
if [[ ! -x "$PYTHON" ]] || ! "$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 13)' 2>/dev/null; then
  echo 'Criando ambiente virtual com Python 3.13...'
  "$UV" venv --python 3.13 --clear "$VENV"
fi

echo "Instalando ou atualizando o RuFaS de $RUFAS_PATH e as dependências do NutriPlan..."
"$UV" pip install --python "$PYTHON" -e "$RUFAS_PATH"
"$UV" pip install --python "$PYTHON" -e "$APP_DIR"
"$PYTHON" -c 'import scipy; from RUFAS.biophysical.animal.ration.ration_optimizer import RationOptimizer' \
  || { echo 'Não foi possível carregar o otimizador RuFaS.' >&2; exit 1; }

echo "NutriPlan: http://127.0.0.1:${PORT:-8765}"
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:${PORT:-8765}" >/dev/null 2>&1 || true
fi
cd "$APP_DIR"
exec "$PYTHON" server.py --rufas-path "$RUFAS_PATH"
