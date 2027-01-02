#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python -m compileall -q tgai ./*.py
python -m unittest -v \
    test_account test_owner_flow test_config_lock test_config_errors test_permission_save test_permission_hint \
    test_content test_read test_mcp_profile test_status test_start_ready test_stop test_ui003 test_small_screen \
    test_update test_slots test_stage test_migrate test_bootstrap test_diagnostics test_cli_trim test_launcher test_selector \
    test_uninstall
python test_picker.py
python test_bridge_local.py
