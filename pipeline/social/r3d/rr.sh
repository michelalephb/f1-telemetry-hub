#!/bin/bash
# rr.sh <mode> [frames list]  : makes sure the local server runs, renders frames of cfg_x_<mode>.json
cd "$(dirname "$0")"
curl -s -o /dev/null --noproxy '*' http://127.0.0.1:8765/race3d.html || { (setsid python3 -m http.server 8765 --bind 127.0.0.1 > http.log 2>&1 &); sleep 1; }
node render2.js cfg_x_$1.json fx_$1 $2 2>&1 | tail -4
