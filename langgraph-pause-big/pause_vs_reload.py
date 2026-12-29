#!/usr/bin/env python3
"""Paused sandbox vs. fresh reload for a LangGraph thread that keeps a big DuckDB table in memory.

Turn 1: create a sandbox, load NYC taxi trips into DuckDB, run one query, pause the sandbox and
store its id in the LangGraph checkpoint. After each break (seconds, given on the command line):

  A) resume the paused sandbox via the id from the checkpoint and run the same query twice
  B) start a fresh sandbox, download and load the same data again, run the query

Results go to results.jsonl, one line per phase.

  export E2B_API_KEY=...             # your sandbox provider key
  export E2B_DOMAIN=getrollouts.dev  # leave unset for E2B itself
  python pause_vs_reload.py --years 2024 --template code-interpreter-32g 600 3600

Data source: NYC TLC trip records (public, about 55 MB per month). Keep parallel runs low:
the CDN rate-limits a single IP after many requests.
"""
import argparse, json, sqlite3, time
from typing import TypedDict
from e2b_code_interpreter import Sandbox
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver

p = argparse.ArgumentParser()
p.add_argument("--years", default="2024", help="comma separated, 12 months each")
p.add_argument("--template", default="code-interpreter-32g")
p.add_argument("--thread", default="taxi-analyst")
p.add_argument("breaks", nargs="*", type=int, default=[600, 3600])
a = p.parse_args()

URLS = [f"https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{y}-{m:02d}.parquet"
        for y in a.years.split(",") for m in range(1, 13)]

# Download each file with one request, then let DuckDB read them from local disk.
LOAD = f"""
import duckdb, os, time, urllib.request
con = duckdb.connect()
os.makedirs('/home/user/data', exist_ok=True)
t = time.time(); files = []
for k, u in enumerate({URLS!r}):
    path = f'/home/user/data/{{k:02d}}.parquet'
    urllib.request.urlretrieve(u, path); files.append(path)
download_s = time.time() - t
con.execute(f"CREATE TABLE trips AS SELECT * FROM read_parquet({{files!r}}, union_by_name=true)")
rss_kb = int([l for l in open('/proc/self/status') if l.startswith('VmRSS')][0].split()[1])
print(con.execute('select count(*) from trips').fetchone()[0], round(time.time() - t, 2),
      round(download_s, 2), round(rss_kb / 2**20, 2))
"""
QUERY = """
import time
t = time.time()
r = con.execute('select passenger_count, count(*), round(avg(total_amount), 2) from trips group by 1 order by 1').fetchall()
print(round(time.time() - t, 3), len(r))
"""


def log(**kw):
    kw["t"] = time.strftime("%Y-%m-%d %H:%M:%S")
    open("results.jsonl", "a").write(json.dumps(kw) + "\n")
    print(kw, flush=True)


def wait_ready(sbx, limit=180):
    """The Jupyter kernel needs a moment after the sandbox starts. Not counted as load time."""
    t = time.time()
    while True:
        try:
            sbx.run_code("1", timeout=30)
            return round(time.time() - t, 2)
        except Exception as ex:
            if "port is not open" not in str(ex) or time.time() - t > limit:
                raise
            time.sleep(0.5)


def run(sbx, code, timeout=1800):
    t = time.time()
    ex = sbx.run_code(code, timeout=timeout)
    if ex.error:
        raise RuntimeError(f"{ex.error.name}: {ex.error.value}")
    return round(time.time() - t, 2), "".join(ex.logs.stdout).strip()


def pause(sbx):
    t = time.time()
    (getattr(sbx, "beta_pause", None) or sbx.pause)()
    return round(time.time() - t, 2)


class State(TypedDict, total=False):
    sandbox_id: str


g = StateGraph(State)
g.add_node("agent", lambda s: s)
g.add_edge(START, "agent"); g.add_edge("agent", END)
app = g.compile(checkpointer=SqliteSaver(sqlite3.connect("threads.db", check_same_thread=False)))
cfg = {"configurable": {"thread_id": a.thread}}

# Turn 1
t0 = time.time()
sbx = Sandbox.create(a.template, timeout=3600, allow_internet_access=True)
wait_ready(sbx)
load_s, load_out = run(sbx, LOAD)
query_s, query_out = run(sbx, QUERY)
app.invoke({"sandbox_id": sbx.sandbox_id}, cfg)          # the id lives next to the conversation
log(phase="turn1", load_call_s=load_s, load_out=load_out, query_call_s=query_s, query_out=query_out,
    pause_s=pause(sbx))

for brk in a.breaks:
    while time.time() < t0 + brk:
        time.sleep(min(30, t0 + brk - time.time()))

    # A) resume the paused sandbox from the id in the checkpoint
    sid = app.get_state(cfg).values["sandbox_id"]
    t = time.time(); s = Sandbox.connect(sid); resume_s = round(time.time() - t, 2)
    s.set_timeout(3600)
    q1_s, q1 = run(s, QUERY)
    q2_s, q2 = run(s, QUERY)
    log(phase="resume", break_s=brk, resume_s=resume_s, first_query_call_s=q1_s, first_query=q1,
        second_query_call_s=q2_s, second_query=q2, pause_s=pause(s))

    # B) fresh sandbox, load everything again
    t = time.time(); b = Sandbox.create(a.template, timeout=3600, allow_internet_access=True)
    create_s = round(time.time() - t, 2)
    wait_ready(b)
    load_s, load_out = run(b, LOAD)
    query_s, query_out = run(b, QUERY)
    b.kill()
    log(phase="reload", break_s=brk, create_s=create_s, load_call_s=load_s, load_out=load_out,
        query_call_s=query_s, query_out=query_out)

log(phase="done")
