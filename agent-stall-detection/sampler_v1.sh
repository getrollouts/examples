#!/bin/bash
# Run 1 sampler, every 5 s, inside the sandbox:
# unix_time  mem_available_mb  swap_used_mb  psi_memory_some_avg10  running_compilers
# (psi stays empty when the guest kernel has no /proc/pressure)
while true; do
  ma=$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)
  sw=$(awk '/SwapTotal/{t=$2}/SwapFree/{f=$2}END{print int((t-f)/1024)}' /proc/meminfo)
  psi=$(awk '/^some/{print $2}' /proc/pressure/memory 2>/dev/null | cut -d= -f2)
  cc=$(pgrep -c -f 'cc1plus|clang' || true)
  echo "$(date +%s) $ma $sw $psi $cc" >> /home/user/mon.txt
  sleep 5
done
