#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python -m compileall -q tgai ./*.py
python -m unittest -v test_account test_content test_read
python test_picker.py
python test_bridge_local.py
