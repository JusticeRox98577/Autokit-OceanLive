#!/bin/bash
set -e
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3.9 or newer is required. Install Python, then run this launcher again.'
  read -r -p 'Press Enter to close.'
  exit 1
fi
python3 install_apk.py --nova --mode proxy
read -r -p 'Press Enter to close.'
