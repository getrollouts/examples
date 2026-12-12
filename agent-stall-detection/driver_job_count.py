"""Run 1 (2026-12-09): the same DuckDB source build in two 8 GiB / 2 vCPU sandboxes side by side.

  j8: CMAKE_BUILD_PARALLEL_LEVEL=8   (the command a coding agent had used)
  j2: CMAKE_BUILD_PARALLEL_LEVEL=2   (jobs = cores)

Inside each sandbox, sampler_v1.sh logs every 5 s: MemAvailable, swap in use,
memory PSI (if the kernel exposes it) and the number of running compilers.
From outside, the driver asks each sandbox for the build progress once a minute.
Each build has a hard limit of 75 minutes.

Requires: pip install e2b, an E2B-compatible API key in E2B_API_KEY (and E2B_DOMAIN
if you are not on e2b.dev). Template: any Debian-based image with git, cmake,
ninja, g++ and /usr/bin/time; we used an 8 GiB / 2 vCPU template.
"""
import json, os, threading, time
from e2b import Sandbox

TEMPLATE = os.environ.get("TEMPLATE", "code-interpreter-8g")
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "driver-log.jsonl")
LIMIT_MIN = 75
lock = threading.Lock()
MON = open(os.path.join(HERE, "sampler_v1.sh")).read()


def log(obj):
    obj["t"] = time.strftime("%H:%M:%S")
    line = json.dumps(obj)
    with lock:
        print(line, flush=True)
        with open(OUT, "a") as f:
            f.write(line + "\n")


def one(jobs):
    tag = "j%d" % jobs
    t0 = time.time()
    sb = Sandbox.create(template=TEMPLATE, timeout=3 * 3600)
    log({"event": "sandbox", "run": tag, "start_s": round(time.time() - t0, 2)})
    try:
        sb.files.write("/home/user/mon.sh", MON)
        info = sb.commands.run("nproc; free -m | awk '/Mem/{print $2}'; df -h / | tail -1 | awk '{print $4}'; "
                               "which time ninja cmake g++ ccache | tr '\\n' ' '; g++ --version | head -1").stdout
        log({"event": "info", "run": tag, "info": info.strip().replace("\n", " | ")})
        t = time.time()
        sb.commands.run("git clone -q --depth 1 --branch v2.0.1 https://github.com/duckdb/duckdb.git /home/user/duckdb "
                        "|| git clone -q --depth 1 https://github.com/duckdb/duckdb.git /home/user/duckdb; "
                        "cd /home/user/duckdb && git describe --tags --always > /home/user/version.txt", timeout=900)
        log({"event": "version", "run": tag, "v": sb.commands.run("cat /home/user/version.txt").stdout.strip()})
        log({"event": "clone", "run": tag, "s": round(time.time() - t, 1)})
        sb.commands.run("chmod +x /home/user/mon.sh; nohup /home/user/mon.sh >/dev/null 2>&1 &", timeout=30)
        cmd = ("cd /home/user/duckdb && export CCACHE_DISABLE=1 && "
               "timeout %dm /usr/bin/time -v -o /home/user/time.txt "
               "env GEN=ninja CMAKE_BUILD_PARALLEL_LEVEL=%d make release > /home/user/build.log 2>&1; "
               "echo $? > /home/user/rc.txt") % (LIMIT_MIN, jobs)
        sb.commands.run(cmd, background=True, timeout=0)
        t = time.time()
        last = 0
        while True:
            time.sleep(60)
            try:
                rc = sb.commands.run("cat /home/user/rc.txt 2>/dev/null; tail -c 300 /home/user/build.log | tr '\\r' '\\n' "
                                     "| grep -oE '\\[[0-9]+/[0-9]+\\]' | tail -1; tail -1 /home/user/mon.txt", timeout=60).stdout
            except Exception as e:
                rc = "ERR " + str(e)[:200]          # outside progress check: answered or timed out
            el = round((time.time() - t) / 60, 1)
            if el - last >= 5:
                log({"event": "progress", "run": tag, "min": el, "state": rc.strip().replace("\n", " | ")})
                last = el
            lines = rc.strip().splitlines()
            if (lines and lines[0].strip().isdigit()) or el > LIMIT_MIN + 5:
                break
        res = {"event": "done", "run": tag, "jobs": jobs, "wall_min": round((time.time() - t) / 60, 1)}
        try:
            out = sb.commands.run("cat /home/user/rc.txt; grep -E 'Maximum resident|Elapsed|Exit status' /home/user/time.txt; "
                                  "tail -3 /home/user/build.log; "
                                  "awk 'NR==1{t0=$1} {if(min==\"\"||$2<min)min=$2; if($3>sw)sw=$3; if($4>psi)psi=$4; if($5>cc)cc=$5} "
                                  "END{print \"min_avail_mb\",min,\"max_swap_mb\",sw,\"max_psi_avg10\",psi,\"max_compilers\",cc,\"samples\",NR}' "
                                  "/home/user/mon.txt; "
                                  "sudo dmesg 2>/dev/null | grep -ciE 'out of memory|oom-kill|Killed process'; "
                                  "ls -la /home/user/duckdb/build/release/duckdb 2>&1 | tail -1", timeout=120).stdout
            res["detail"] = out.strip().replace("\n", " | ")
        except Exception as e:
            res["detail_error"] = str(e)[:300]
        log(res)
        try:
            open(os.path.join(HERE, "sampler-%s.txt" % tag), "w").write(sb.files.read("/home/user/mon.txt"))
        except Exception:
            pass
    except Exception as e:
        log({"event": "error", "run": tag, "error": str(e)[:500]})
    finally:
        try:
            sb.kill()
        except Exception:
            pass
        log({"event": "killed", "run": tag})


if __name__ == "__main__":
    log({"event": "start"})
    th = [threading.Thread(target=one, args=(j,)) for j in (8, 2)]
    [x.start() for x in th]
    [x.join() for x in th]
    log({"event": "end"})
