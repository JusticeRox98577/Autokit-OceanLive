#!/bin/bash
set -e
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3.9 or newer is required.'
  read -r -p 'Press Enter to close.'
  exit 1
fi
echo 'Router/hotspot DNS mode: no car proxy settings required.'
echo 'Administrator access is used to listen on DNS port 53 and HTTP port 80.'
sudo "$(command -v python3)" install_apk.py --nova --mode dns
read -r -p 'Press Enter to close.'
