#!/bin/bash
# Keeps the port's builds quiet. Every 2 s, every process that works on the Rattle clone (antt,
# stage0, clang, python, cargo, the agents' shells) goes in the background QoS tier, which macOS
# runs on the efficiency cores at a low clock: little heat, little fan. FAST of them (default 1),
# the busiest antt (or stage-1 compiler) process, may run on a performance core instead (about 4-5 W each), so the long
# build that everything waits for goes about 6x faster. If the CPU draws more than MAX_MW (default
# 7000 mW, sampled with powermetrics when sudo allows it), the fast ones go back to the background.
# Stop it with: touch /Volumes/StorSSD/rattle/.quiet-stop
FAST=${FAST:-1}
MAX_MW=${MAX_MW:-7000}
stop=/Volumes/StorSSD/rattle/.quiet-stop
rm -f "$stop"
bg=" " fast=" " tick=0 hot=0
power() { sudo -n /usr/bin/powermetrics --samplers cpu_power -i 500 -n 1 2>/dev/null | awk '/^CPU Power/{print $3}'; }
while [ ! -e "$stop" ]; do
  procs=$(ps -Ao pid=,pcpu=,command= | grep -E '/Volumes/StorSSD/rattle|/Volumes/StorSSD/rretl-lean|cargo-mac/release/antt|stage0|\.elan/toolchains' | grep -v -E 'grep|quiet.sh')
  alive=" $(echo "$procs" | awk '{print $1}' | tr '\n' ' ')"
  # keep the fast ones that still run
  keep=" "
  for pid in $fast; do case "$alive" in *" $pid "*) keep="$keep$pid " ;; esac; done
  fast=$keep
  # every 10 s: too much power? then no fast process until it has cooled for a minute
  tick=$((tick + 1))
  if [ $((tick % 5)) -eq 0 ]; then
    mw=$(power)
    if [ -n "$mw" ] && [ "$mw" -gt "$MAX_MW" ]; then hot=30; fi
  fi
  [ $hot -gt 0 ] && hot=$((hot - 1))
  want=$FAST; [ $hot -gt 0 ] && want=0
  n=$(echo "$fast" | wc -w)
  if [ "$n" -gt "$want" ]; then
    for pid in $fast; do taskpolicy -b -p "$pid" 2>/dev/null; done
    bg="$bg$fast"; fast=" "; n=0
  fi
  # pick the busiest antt processes to be fast
  if [ "$n" -lt "$want" ]; then
    for pid in $(echo "$procs" | awk '$3 ~ /(antt|lean|cadical|stage1\/bootstrap|stage1b?\/rattle)$/ && $2 > 15 {print $2, $1}' | sort -rn | awk '{print $2}'); do
      [ "$n" -ge "$want" ] && break
      case "$fast" in *" $pid "*) continue ;; esac
      taskpolicy -B -p "$pid" 2>/dev/null && fast="$fast$pid " && n=$((n + 1))
    done
  fi
  # everything else in the background
  for pid in $(echo "$procs" | awk '{print $1}'); do
    case "$fast$bg" in *" $pid "*) continue ;; esac
    taskpolicy -b -p "$pid" 2>/dev/null && bg="$bg$pid "
  done
  [ ${#bg} -gt 20000 ] && bg=" "
  sleep 2
done
