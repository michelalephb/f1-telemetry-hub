#!/bin/bash
# comp.sh chrome.png frames_dir out.mp4  |  preview: comp.sh chrome.png frames_dir out.png f1,f2,...
set -e
if [[ "$3" == *.png ]]; then
  args=(); fl=""
  for f in $(echo $4 | tr , ' '); do n=$(printf "%04d" $f); args+=(-i $2/f$n.png); done
  k=0; flt=""; ins=""
  for f in $(echo $4 | tr , ' '); do flt+="[0:v][$((k+1)):v]overlay=0:0,scale=360:-1[o$k];"; ins+="[o$k]"; k=$((k+1)); done
  ffmpeg -v error -y -i $1 "${args[@]}" -filter_complex "${flt}${ins}hstack=$k" $3
else
  ffmpeg -v error -y -loop 1 -i $1 -framerate 30 -i $2/f%04d.png -filter_complex "[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p" -r 30 -c:v libx264 -preset veryfast -crf 20 -movflags +faststart $3
fi
