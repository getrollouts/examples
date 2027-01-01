"""node1, venv getrollouts-inttest, Testteam-Key aus Umgebung.
driver.py <template> <n> <conc,...>"""
import json, os, sys, time
os.environ.setdefault("E2B_DOMAIN", "getrollouts.dev")
from e2b import Sandbox
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results.jsonl")
BENCH = open(os.path.join(HERE, "eval_loop.py")).read()
TPL, N, CONCS = sys.argv[1], sys.argv[2], sys.argv[3].split(",")


def log(o):
    o["t"] = time.strftime("%Y-%m-%d %H:%M:%S"); o["template"] = TPL
    line = json.dumps(o); print(line, flush=True); open(OUT, "a").write(line + "\n")


def sh(sb, args, timeout):
    env = "EVAL_MAXTOK=%s EVAL_STRICT=%s EVAL_LENWRONG=%s " % (os.environ.get("EVAL_MAXTOK", "600"), os.environ.get("EVAL_STRICT", "0"),
                                                             os.environ.get("EVAL_LENWRONG", "0"))
    r = sb.commands.run("cd /home/user && " + env + "python3 bench.py " + args, timeout=timeout)
    return json.loads([l for l in r.stdout.strip().splitlines() if l.startswith("{")][-1])


t0 = time.time()
sb = Sandbox.create(template=TPL, timeout=4 * 3600)
sb_start = time.time()
try:
    sb.files.write("/home/user/bench.py", BENCH)  # runs as bench.py inside the sandbox
    ds = os.path.join(HERE, "gsm8k.parquet")
    if not os.path.exists(ds):
        import urllib.request
        urllib.request.urlretrieve("https://huggingface.co/datasets/openai/gsm8k/resolve/main/main/test-00000-of-00001.parquet", ds)
    sb.files.write("/home/user/gsm8k.parquet", open(ds, "rb").read())
    i = sh(sb, "info", 120); i["event"] = "info"; log(i)
    for c in CONCS:
        try:
            s = time.time()
            r = sh(sb, "run %s %s" % (N, c), 3 * 3600); r["event"] = "run"; r["sandbox_s"] = round(time.time() - s, 1); log(r)
        except Exception as e:
            log({"event": "run-fail", "concurrency": c, "err": str(e)[:300]})
finally:
    sb.kill(); log({"event": "done", "sandbox_total_s": round(time.time() - sb_start, 1)})
