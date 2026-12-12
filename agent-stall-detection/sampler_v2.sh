#!/bin/bash
# Run 2 sampler, every 5 s, started with nice -n -19, writes to RAM (/dev/shm):
# unix_time  mem_available_mb  cpu_user  cpu_system  cpu_iowait  cpu_idle  pgmajfault  build_log_bytes  [psi]
# cpu_* are cumulative jiffies from /proc/stat (100 per second per core), pgmajfault is cumulative.
while true; do
  read -r _ u n s i w _ < /proc/stat
  ma=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  mf=$(awk '/^pgmajfault/{print $2}' /proc/vmstat)
  bl=$(stat -c %s /home/user/build.log 2>/dev/null || echo 0)
  ps=$(cat /proc/pressure/memory 2>/dev/null | head -1 | tr ' ' ',')
  echo "$(date +%s) $ma $u $s $w $i $mf $bl $ps" >> /dev/shm/mon.txt
  sleep 5
done
