"""Laeuft IN der Sandbox. Eval-Loop mit lokalem Judge: GSM8K (Testsplit), Policy beantwortet, Judge bewertet.
    python3 bench.py info
    python3 bench.py run <n> <concurrency>
"""
import asyncio, json, os, re, sys, time, urllib.request

URL = os.environ.get("GETROLLOUTS_LLM_URL", "http://llm.getrollouts.dev:4180/v1")
MODEL = "qwen3.6-35b-a3b"
MAXTOK = int(os.environ.get("EVAL_MAXTOK", "600"))
STRICT = os.environ.get("EVAL_STRICT", "0") == "1"
LENWRONG = os.environ.get("EVAL_LENWRONG", "0") == "1"
DS = "https://huggingface.co/datasets/openai/gsm8k/resolve/main/main/test-00000-of-00001.parquet"
PRICE_IN, PRICE_OUT = 0.06, 0.75   # USD pro 1M Token, getrollouts-Listenpreis


def info():
    from openai import OpenAI
    c = OpenAI(base_url=URL, api_key="none")
    models = [m.id for m in c.models.list().data]
    t0 = time.time()
    r = c.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": "Say OK."}], max_tokens=5,
                                  extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    print(json.dumps({"url": URL, "models": models, "first_call_s": round(time.time() - t0, 3), "reply": r.choices[0].message.content}))


def load(n):
    p = "/home/user/gsm8k.parquet"
    if not os.path.exists(p):
        urllib.request.urlretrieve(DS, p)
    import pandas as pd
    df = pd.read_parquet(p).head(n)
    return [(q, a.split("####")[-1].strip().replace(",", "")) for q, a in zip(df["question"], df["answer"])]


def num(s):
    m = re.findall(r"####\s*(-?[\d,\.]+)", s or "") or re.findall(r"-?\d[\d,]*\.?\d*", s or "")
    return m[-1].replace(",", "").rstrip(".") if m else None


async def one(c, model, q, ref, sem, stats):
    async with sem:
        t0 = time.time()
        p = await c.chat.completions.create(model=model, temperature=0, max_tokens=MAXTOK,
            messages=[{"role": "system", "content": "Solve the problem. Think step by step briefly, then give the final answer on the last line as '#### <number>'."},
                      {"role": "user", "content": q}],
            extra_body={"chat_template_kwargs": {"enable_thinking": False}})
        ans = p.choices[0].message.content
        t1 = time.time()
        if LENWRONG and p.choices[0].finish_reason == "length":
            class _U: prompt_tokens = 0; completion_tokens = 0
            class _M: content = "WRONG"
            class _C: message = _M()
            class _J: choices = [_C()]; usage = _U()
            j = _J()
        else:
          j = await c.chat.completions.create(model=model, temperature=0, max_tokens=5,
              messages=[{"role": "system", "content": "You are a strict grader. Reply with exactly one word: CORRECT or WRONG."
                         + (" Grade only the student's final answer line ('#### <number>'). If there is no such line, reply WRONG." if STRICT else "")},
                        {"role": "user", "content": "Question:\n%s\n\nReference final answer: %s\n\nStudent answer:\n%s\n\nIs the student's final answer correct?" % (q, ref, ans)}],
              extra_body={"chat_template_kwargs": {"enable_thinking": False}})
        t2 = time.time()
        verdict = "CORRECT" in (j.choices[0].message.content or "").upper()
        em = False
        try:
            em = abs(float(num(ans)) - float(ref)) < 1e-6
        except Exception:
            pass
        for k, u in (("policy", p.usage), ("judge", j.usage)):
            stats[k + "_in"] += u.prompt_tokens; stats[k + "_out"] += u.completion_tokens
        stats["rows"].append({"policy_s": t1 - t0, "judge_s": t2 - t1, "total_s": t2 - t0, "judge": verdict, "em": em,
                              "ref": ref, "num": num(ans), "tail": (ans or "")[-220:], "finish": p.choices[0].finish_reason,
                              "q": q[:160]})


async def run_async(n, conc):
    from openai import AsyncOpenAI
    c = AsyncOpenAI(base_url=URL, api_key="none", timeout=300)
    model = MODEL
    items = load(n)
    stats = {"policy_in": 0, "policy_out": 0, "judge_in": 0, "judge_out": 0, "rows": []}
    sem = asyncio.Semaphore(conc)
    t0 = time.time()
    res = await asyncio.gather(*[one(c, model, q, r, sem, stats) for q, r in items], return_exceptions=True)
    wall = time.time() - t0
    errs = [str(x)[:120] for x in res if isinstance(x, Exception)]
    rows = stats.pop("rows")
    tot = sorted(r["total_s"] for r in rows); pol = sorted(r["policy_s"] for r in rows); jud = sorted(r["judge_s"] for r in rows)
    q = lambda a, p: round(a[min(len(a) - 1, int(p * len(a)))], 2) if a else None
    tin = stats["policy_in"] + stats["judge_in"]; tout = stats["policy_out"] + stats["judge_out"]
    out = {"model": model, "n": n, "concurrency": conc, "maxtok": MAXTOK, "strict": STRICT, "lenwrong": LENWRONG, "done": len(rows), "errors": len(errs), "err_sample": errs[:3],
           "wall_s": round(wall, 1), "rollouts_per_min": round(60 * len(rows) / wall, 1),
           "rollout_p50_s": q(tot, .5), "rollout_p95_s": q(tot, .95), "policy_p50_s": q(pol, .5), "judge_p50_s": q(jud, .5),
           "accuracy_em": round(sum(r["em"] for r in rows) / max(1, len(rows)), 3),
           "accuracy_judge": round(sum(r["judge"] for r in rows) / max(1, len(rows)), 3),
           "judge_agrees_em": round(sum(r["judge"] == r["em"] for r in rows) / max(1, len(rows)), 3),
           "judge_false_pos": sum(1 for r in rows if r["judge"] and not r["em"]),
           "judge_false_neg": sum(1 for r in rows if not r["judge"] and r["em"]),
           "disagree": [{k: r[k] for k in ("q", "ref", "num", "judge", "em", "finish", "tail")} for r in rows if r["judge"] != r["em"]][:40],
           "truncated": sum(1 for r in rows if r["finish"] == "length"),
           **stats, "tokens_in": tin, "tokens_out": tout,
           "llm_cost_usd": round(tin / 1e6 * PRICE_IN + tout / 1e6 * PRICE_OUT, 4)}
    print(json.dumps(out))


if __name__ == "__main__":
    if sys.argv[1] == "info":
        info()
    else:
        asyncio.run(run_async(int(sys.argv[2]), int(sys.argv[3])))
