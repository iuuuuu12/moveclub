#!/bin/zsh
set -e
cd -- "$(dirname "$0")/.."
python3 scripts/local.py start
open http://127.0.0.1:8790/
