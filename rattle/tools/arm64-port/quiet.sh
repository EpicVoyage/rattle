#!/bin/bash
# Keeps the port's builds quiet. Every 2 s, every process that works on the Rattle clone (antt,
# stage0, clang, python, cargo, the agents' shells) goes in the background QoS tier, which macOS
# runs on the efficiency cores at a low clock: little heat, little fan. FAST of them (default 1),
# the busiest antt (or stage-1 compiler) process, may run on a performance core instead (about 4-5 W each), so the long
# build that everything waits for goes about 6x faster. If the CPU draws more than MAX_MW (default
# 7000 mW, sampled with powermetrics when sudo allows it), the fast ones go back to the background.
# Stop it with: touch /Volumes/StorSSD/rattle/.quiet-stop
FAST=${FAST:-1}
# PRIO: an extended regex on the command line; matching processes get the fast cores first.
PRIO=${PRIO:-}
MAX_MW=${MAX_MW:-7000}
stop=/Volumes/StorSSD/rattle/.quiet-stop
rm -f "$stop"
bg=" " fast=" " tick=0 hot=0
power() { sudo -n /usr/bin/powermetrics --samplers cpu_power -i 500 -n 1 2>/dev/null | awk '/^CPU Power/{print $3}'; }
while [ ! -e "$stop" ]; do
  procs=$(ps -Ao pid=,pcpu=,command= | grep -E '/Volumes/StorSSD/rattle|/Volumes/StorSSD/rretl-lean|/Volumes/StorSSD/mpedb|cargo-mac/release/antt|stage0|\.elan/toolchains|/bin/rustc |/bin/cargo |rustup/toolchains' | grep -v -E 'grep|quiet.sh')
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
  # the wanted fast set: PRIO processes first (the critical path, e.g. the self-hosting build), then
  # the busiest; the ones already fast get a small bonus, so the set does not churn every 2 s
  wanted=" "
  if [ "$want" -gt 0 ]; then
    wanted=" $(echo "$procs" | awk -v prio="$PRIO" -v cur="$fast" '
      ($3 ~ /(antt|lean|cadical|stage1\/bootstrap|stage1b?\/rattle)$/ || (prio != "" && $0 ~ prio)) && $2 > 15 {
        s = $2; if (prio != "" && $0 ~ prio) s += 10000; if (index(cur, " " $1 " ")) s += 20; print s, $1 }' |
      sort -rn | head -n "$want" | awk '{print $2}' | tr '\n' ' ')"
  fi
  keep=" "
  for pid in $fast; do
    case "$wanted" in
      *" $pid "*) keep="$keep$pid " ;;
      *) taskpolicy -b -p "$pid" 2>/dev/null; bg="$bg$pid " ;;
    esac
  done
  fast=$keep
  for pid in $wanted; do
    case "$fast" in *" $pid "*) continue ;; esac
    taskpolicy -B -p "$pid" 2>/dev/null && fast="$fast$pid "
  done
  # everything else in the background
  for pid in $(echo "$procs" | awk '{print $1}'); do
    case "$fast$bg" in *" $pid "*) continue ;; esac
    taskpolicy -b -p "$pid" 2>/dev/null && bg="$bg$pid "
  done
  [ ${#bg} -gt 20000 ] && bg=" "
  sleep 2
done
