#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
umask 077
cd -P -- "$(dirname -- "$0")"
: "${PREFIX:?Запусти в Termux}"
export PATH="$PREFIX/bin:$PATH"
arch=$(uname -m); sdk=$(getprop ro.build.version.sdk)
echo "Termux: $arch, Android SDK $sdk"
[[ $arch == aarch64 && $sdk =~ ^[0-9]+$ && $sdk -ge 24 ]] || { echo 'Нужен Android ARM64, API 24+' >&2; exit 1; }
missing=()
for p in git gh tmux python python-pip clang make libffi openssl python-cryptography python-pillow python-rpds-py; do
  [[ $(dpkg-query -W -f='${db:Status-Status}' "$p" 2>/dev/null || :) == installed ]] || missing+=("$p")
done
if ((${#missing[@]})); then pkg install "${missing[@]}"; fi
python -I -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "Нужен Python 3.11+")'
exec python -E -s bootstrap.py
