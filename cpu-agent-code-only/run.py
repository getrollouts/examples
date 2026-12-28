"""Run the same model on the CPU of one sandbox and let a smolagents CodeAgent answer 8 data questions.

    pip install e2b-code-interpreter
    export E2B_API_KEY=e2b_...  E2B_DOMAIN=getrollouts.dev
    python run.py                # baseline
    python run.py --code-only    # same questions, one extra sentence in the prompt

Inside a 64 GiB sandbox it builds llama.cpp, downloads Qwen3.6 35B-A3B (Q4_K_M, about 20 GB), starts llama-server
and runs agent_task.py against it. Long steps run in the background of the sandbox and are polled, because a silent
connection would otherwise be dropped after a few minutes. Results go to results/<variant>.json.
"""
import json, os, sys, time
from e2b_code_interpreter import Sandbox

D = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(D, "results"); os.makedirs(OUT, exist_ok=True)
CODE_ONLY = "--code-only" in sys.argv[1:]
VARIANT = "code-only" if CODE_ONLY else "baseline"
TEMPLATE = os.environ.get("TEMPLATE", "code-interpreter-64g")
MODEL_URL = "https://huggingface.co/ggml-org/Qwen3.6-35B-A3B-GGUF/resolve/main/Qwen3.6-35B-A3B-Q4_K_M.gguf"


def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)


def sh(sb, cmd, t=120):
    r = sb.commands.run(cmd, timeout=t, user="root")
    return r.stdout[-2000:] + r.stderr[-1000:]


def bg_start(sb, name, cmd):
    sb.files.write(f"/root/{name}.sh", f"#!/bin/bash\n{cmd}\necho $? > /root/{name}.rc\n")
    sb.commands.run(f"nohup bash /root/{name}.sh > /root/{name}.out 2>&1 &", timeout=30, user="root")


def bg_wait(sb, name, maxs):
    t = time.time()
    while True:
        rc = sh(sb, f"cat /root/{name}.rc 2>/dev/null || true", 30).strip()
        if rc:
            return rc
        if time.time() - t > maxs:
            raise SystemExit(f"{name}: no result after {maxs} s: " + sh(sb, f"tail -3 /root/{name}.out; true", 30))
        time.sleep(15)


sb = Sandbox.create(TEMPLATE, timeout=4 * 3600)
try:
    log("vCPU and memory:", sh(sb, "nproc; free -g | head -2").strip().replace("\n", " | "))
    t0 = time.time()
    bg_start(sb, "dl", f"curl -sSL --retry 3 -o /root/m.gguf '{MODEL_URL}'")
    bg_start(sb, "build", "cd /root && git clone -q --depth 1 https://github.com/ggml-org/llama.cpp && cd llama.cpp && "
             "cmake -B build -DGGML_NATIVE=ON -DLLAMA_CURL=OFF -DCMAKE_BUILD_TYPE=Release >/dev/null && "
             "cmake --build build -j$(nproc) --target llama-server >/dev/null")
    log("build rc", bg_wait(sb, "build", 1800), "after", round(time.time() - t0), "s")
    log("model rc", bg_wait(sb, "dl", 3600), "after", round(time.time() - t0), "s")
    bg_start(sb, "srv", "cd /root/llama.cpp && build/bin/llama-server -m /root/m.gguf --host 127.0.0.1 --port 8080 -c 32768 "
             "-t $(nproc) --jinja --alias local > /root/llama-server.log 2>&1")
    t = time.time()
    while "ok" not in sh(sb, "curl -s 127.0.0.1:8080/health || true", 30):
        time.sleep(10)
        if time.time() - t > 900:
            raise SystemExit("llama-server not ready: " + sh(sb, "tail -5 /root/llama-server.log"))
    log("llama-server ready after", round(time.time() - t), "s")
    sb.files.write("/home/user/agent_task.py", open(os.path.join(D, "agent_task.py")).read())
    log("smolagents:", sh(sb, "pip install -q 'smolagents[openai]==1.*' duckdb 2>&1 | tail -1; "
                              "python -c 'import smolagents;print(smolagents.__version__)'", 600).strip()[-40:])
    t = time.time()
    flag = " --code-only" if CODE_ONLY else ""
    bg_start(sb, "agent", f"cd /home/user && python agent_task.py http://127.0.0.1:8080/v1 local /home/user/res.json{flag} > /home/user/agent.log 2>&1")
    log("agent rc", bg_wait(sb, "agent", 7200))
    res = json.loads(sb.files.read("/home/user/res.json"))
    json.dump({"variant": VARIANT, "wall_s": round(time.time() - t, 1), "results": res},
              open(os.path.join(OUT, VARIANT + ".json"), "w"), indent=1)
    log(VARIANT, "correct:", sum(r["ok"] for r in res), "of", len(res),
        "| question time", round(sum(r["s"] for r in res), 1), "s | output tokens", sum(r["out_tok"] for r in res))
finally:
    sb.kill()
