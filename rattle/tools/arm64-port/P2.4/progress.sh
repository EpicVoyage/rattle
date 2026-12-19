#!/opt/homebrew/bin/bash
# Every 180 s, one line: step counts in the stage-1 WORK, the running antt steps, their RSS, free memory.
W=/Volumes/StorSSD/rattle/scratch/stage1-work
while pgrep -f w3-P2.4/run.sh > /dev/null; do
  cd $W 2>/dev/null || { sleep 30; continue; }
  syn_l=$(ls Syntax*.list 2>/dev/null | wc -l); syn=$(ls 2>/dev/null | grep -cE '^Syntax[0-9]+_[A-Za-z0-9_]+$')
  crates=$(ls 2>/dev/null | grep -cE '^Crate_[A-Za-z0-9_]+$'); parts=$(ls 2>/dev/null | grep -cE '^Part[0-9]+_[A-Za-z0-9_]+$')
  mir=$(ls 2>/dev/null | grep -cE '^Mir[0-9]+$'); cuts=$( [ -e Ends ] && grep -oE '[0-9]+' Ends | wc -l || echo '?')
  last_crate=$(ls -t 2>/dev/null | grep -E '^Crate_[A-Za-z0-9_]+$' | head -1)
  running=$(ps -axo command= | grep -E '[a]ntt (nf|check)' | grep -oE 'src/[A-Za-z0-9_]+\.antt' | sed 's|src/||; s|\.antt||' | tr '\n' ' ')
  mem=$(ps -axo rss=,comm= | awk '/antt$/ { s += $1; if ($1 > m) m = $1; n++ } END { printf "antt=%d rss_sum=%.1fG max=%.1fG", n, s / 1048576, m / 1048576 }')
  free=$(vm_stat | awk '/^Pages (free|inactive|speculative|purgeable):/ { p += $NF } END { printf "%.1fG", p * 16384 / 1073741824 }')
  echo "$(date '+%F %T') syntax $syn/$syn_l parts $parts crates $crates/76 (last $last_crate) mir $mir/$cuts | $running| $mem avail=$free"
  sleep 180
done
