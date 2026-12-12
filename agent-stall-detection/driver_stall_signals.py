"""Run 2 (2026-12-12): same build, same sandbox size, 12 minutes, with signals that separate
"slow but healthy" from "alive but stalled".

  j8: CMAKE_BUILD_PARALLEL_LEVEL=8
  j2: CMAKE_BUILD_PARALLEL_LEVEL=2

Inside each sandbox, sampler_v2.sh (nice -n -19, writing to /dev/shm) logs every 5 s:
MemAvailable, CPU time split (user, system, iowait, idle), major page faults and build log size.
From outside, the driver asks each sandbox once a minute for the last sample and the ninja
step counter. A check that times out is logged as "ERR ..." (missing response, not termination).

Requires: pip install e2b and an E2B-compatible API key (E2B_API_KEY, optionally E2B_DOMAIN).
"""
import json, os, threading, time
from e2b import Sandbox

TEMPLATE = os.environ.get("TEMPLATE", "code-interpreter-8g")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "driver-log.jsonl")
RUN_MIN = 12
lock = threading.Lock()
MON = open(os.path.join(HERE, "sampler_v2.sh")).read()


def log(o):
    o["t"] = time.strftime("%H:%M:%S"); line = json.dumps(o)
    with lock:
        print(line, flush=True); open(OUT, "a").write(line + "\n")


def one(jobs):
    tag = "j%d" % jobs
    sb = Sandbox.create(template=TEMPLATE, timeout=3600)
    log({"event": "sandbox", "run": tag, "id": sb.sandbox_id})
    try:
        sb.files.write("/home/user/mon.sh", MON)
        log({"event": "psi_file", "run": tag, "out": sb.commands.run("ls /proc/pressure 2>&1; uname -r").stdout.strip()})
        sb.commands.run("git clone -q --depth 1 --branch v2.0.1 https://github.com/duckdb/duckdb.git /home/user/duckdb", timeout=900)
        log({"event": "cloned", "run": tag})
        sb.commands.run("chmod +x /home/user/mon.sh; sudo nohup nice -n -19 /home/user/mon.sh >/dev/null 2>&1 &", timeout=30)
        sb.commands.run(("cd /home/user/duckdb && export CCACHE_DISABLE=1 && timeout %dm env GEN=ninja "
                         "CMAKE_BUILD_PARALLEL_LEVEL=%d make release > /home/user/build.log 2>&1; echo $? > /home/user/rc.txt")
                        % (RUN_MIN + 2, jobs), background=True, timeout=0)
        t0 = time.time()
        while time.time() - t0 < RUN_MIN * 60:
            time.sleep(60)
            try:
                st = sb.commands.run("tail -1 /dev/shm/mon.txt; tail -c 300 /home/user/build.log | tr '\\r' '\\n' "
                                     "| grep -oE '\\[[0-9]+/[0-9]+\\]' | tail -1", timeout=30).stdout.strip().replace("\n", " | ")
            except Exception as e:
                st = "ERR " + str(e)[:80]
            log({"event": "progress", "run": tag, "min": round((time.time() - t0) / 60, 1), "state": st})
        mon = None
        for _ in range(8):
            try:
                mon = sb.files.read("/dev/shm/mon.txt", request_timeout=30); break
            except Exception as e:
                log({"event": "read_retry", "run": tag, "err": str(e)[:80]}); time.sleep(15)
        if mon:
            open(os.path.join(HERE, "sampler-%s.txt" % tag), "w").write(mon)
        log({"event": "done", "run": tag, "mon_lines": len(mon.splitlines()) if mon else 0})
    except Exception as e:
        log({"event": "error", "run": tag, "error": str(e)[:300]})
    finally:
        try:
            sb.kill()
        except Exception:
            pass
        log({"event": "killed", "run": tag})


if __name__ == "__main__":
    log({"event": "start"})
    th = [threading.Thread(target=one, args=(j,)) for j in (8, 2)]
    [x.start() for x in th]; [x.join() for x in th]
    log({"event": "end"})
