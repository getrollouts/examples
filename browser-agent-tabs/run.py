"""Laeuft auf node1 (venv getrollouts-inttest), Testteam-Key aus der Umgebung, wird nie ausgegeben.
driver.py <template> [tabs,...] [modes,...]   eine frische Sandbox pro Aufruf: setup, dann je Modus/Tab-Zahl ein frischer Browser.
"""
import json, os, sys, time
os.environ.setdefault("E2B_DOMAIN", "getrollouts.dev")
from e2b import Sandbox

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results.jsonl")
BENCH = open(os.path.join(HERE, "bench.py")).read()
TPL = sys.argv[1]
TABS = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "1,5,10,20").split(",")]
MODES = (sys.argv[3] if len(sys.argv) > 3 else "full").split(",")


def log(o):
    o["t"] = time.strftime("%H:%M:%S"); o["d"] = time.strftime("%Y-%m-%d"); o["template"] = TPL
    line = json.dumps(o); print(line, flush=True)
    open(OUT, "a").write(line + "\n")


def sh(sb, args, timeout=1200):
    r = sb.commands.run("cd /home/user && python3 bench.py " + args, timeout=timeout)
    lines = [l for l in r.stdout.strip().splitlines() if l.startswith("{")]
    return json.loads(lines[-1])


t0 = time.time()
sb = Sandbox.create(template=TPL, timeout=3600)
log({"event": "created", "create_s": round(time.time() - t0, 2)})
try:
    sb.files.write("/home/user/bench.py", BENCH)
    s = sh(sb, "setup"); s["event"] = "setup"; log(s)
    for m in MODES:
        for n in TABS:
            try:
                r = sh(sb, "run %d %s" % (n, m)); r["event"] = "run"; log(r)
            except Exception as e:
                log({"event": "run-fail", "tabs": n, "mode": m, "err": str(e)[:300]})
finally:
    sb.kill(); log({"event": "done"})
