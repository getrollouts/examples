# Agent stall detection: alive but not making progress

Two measurement runs of the same workload: a coding agent's typical command, building DuckDB (v2.0.1) from source, in a sandbox with 8 GiB RAM, 2 vCPU and no swap. Only the number of parallel build jobs differs.

* `j8`: `CMAKE_BUILD_PARALLEL_LEVEL=8`, the command the agent had used
* `j2`: `CMAKE_BUILD_PARALLEL_LEVEL=2`, jobs equal to cores

The point is not the build. It is a reproducible case where the worker stays alive while its execution is dead, and a healthy but slow case to compare against.

## What was measured

| | j8 | j2 |
|---|---|---|
| Run 1 (2026-12-09), result | no binary, ended by the 75 min hard limit | finished in 41 min 37 s |
| Run 1, lowest MemAvailable | 0 MB | 3,533 MB |
| Run 1, outside progress checks | timed out from minute 5 until the limit | all answered |
| Run 1, in-VM samples | 56 (of about 900 expected) | 496 |
| Run 1, OOM kills in dmesg | 0 | 0 |
| Run 2 (2026-12-12), ninja steps | frozen at 166/718 from minute 3 | 184/718 at minute 5, 238/718 at minute 12 |
| Run 2, MemAvailable | 722 MB at minute 3, 6 MB at minute 4.5 | 4.6 to 7.4 GB |
| Run 2, major page faults | 1,794 to 362,799 within about 85 s | about 0 per minute |
| Run 2, user CPU | about 16 s per minute (around minute 4) | about 114 s per minute |
| Run 2, outside progress checks | timed out from minute 6 | all answered |

`/proc/pressure` (PSI) does not exist in the guest kernel used here (6.1), so the PSI column of run 1 is empty.

## Files

```
driver_job_count.py       run 1 driver: both builds side by side, 75 min limit
sampler_v1.sh             run 1 in-VM sampler
driver_stall_signals.py   run 2 driver: 12 min, CPU split and major faults
sampler_v2.sh             run 2 in-VM sampler
runs/2026-12-09/          run 1 raw logs
runs/2026-12-12/          run 2 raw logs
```

### Log formats

`driver-log.jsonl`: one JSON object per event. `progress` events are the outside checks, once a minute (run 1 logs every 5th minute). A `state` starting with `ERR` means the check timed out: a missing response, not confirmed termination.

`sampler-*.txt`, run 1: `unix_time mem_available_mb swap_used_mb psi_some_avg10 running_compilers`

`sampler-*.txt`, run 2: `unix_time mem_available_mb cpu_user cpu_system cpu_iowait cpu_idle pgmajfault build_log_bytes`. CPU values are cumulative jiffies (100 per second per core), `pgmajfault` is cumulative. Take differences between lines.

For run 2, `sampler-j8.txt` was read back from the VM after the 12 minutes (`mon_lines: 44` in `driver-log.jsonl`). The outside checks timed out from minute 6 on, but the sampler inside kept running at low frequency: after the first minutes the gaps between its 5 s samples grow to roughly two minutes, with MemAvailable near 0 MB and major page faults rising steeply.

## What is not measured here

* Recovery: in these runs the VM and its disk were destroyed together, so a restart would begin from zero. Resuming preserved work was not tested.
* Detection from outside the VM other than the progress check (for example host-side CPU time of the VM process).

## Reproduce

```
pip install e2b
export E2B_API_KEY=...        # any E2B-compatible service
python driver_stall_signals.py
```

Use a template with 8 GiB RAM, 2 vCPU, no swap, and git, cmake, ninja and g++ installed (`TEMPLATE` environment variable).
