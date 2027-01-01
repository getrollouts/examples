# Eval loop with a local judge: 500 rollouts, no API key

A policy model answers the first 500 questions of the GSM8K test split, a judge model (the same model) grades each
answer against the reference, and exact match on the `#### <number>` line is the ground truth. Both models are
Qwen3.6 35B-A3B, reached through the OpenAI-compatible endpoint built into the sandbox (`GETROLLOUTS_LLM_URL`).
The loop itself is an asyncio script with a semaphore; the sandbox has 2 vCPU and 8 GiB and stays mostly idle.

## Results (01.01.2027, 500 rollouts per run)

Speed, policy limit 600 tokens, plain judge:

| Parallel rollouts | Wall time | Rollouts per minute | p50 per rollout | p95 per rollout |
|---|---|---|---|---|
| 1 | 284.2 s | 105.6 | 0.53 s | 1.00 s |
| 8 | 83.6 s | 358.8 | 1.23 s | 2.32 s |
| 32 | 45.6 s | 658.3 | 2.68 s | 4.95 s |
| 64 | 33.5 s | 896.4 | 3.84 s | 6.71 s |

Judge errors, 8 parallel rollouts:

| Variant | Truncated answers | Judge CORRECT, EM wrong | Judge WRONG, EM correct | Agreement |
|---|---|---|---|---|
| 600 tokens, plain judge | 25 | 16 | 1 | 96.6 % |
| 600 tokens, judge rule | 22 | 8 | 3 | 97.8 % |
| 1500 tokens, plain judge | 4 | 3 | 0 | 99.4 % |
| 1500 tokens, judge rule | 8 | 4 | 0 | 99.2 % |
| 1500 tokens, judge rule, truncated = WRONG in code | 5 | 0 | 1 | 99.8 % |

Every disagreement between judge and exact match was an answer with `finish_reason == "length"`.
All runs with their disagreements: [results/runs.jsonl](results/runs.jsonl).

## Run it

```bash
pip install e2b
export E2B_API_KEY=e2b_...
export E2B_DOMAIN=getrollouts.dev
python run.py code-interpreter-8g 500 1,8,32,64                          # speed
EVAL_MAXTOK=1500 EVAL_STRICT=1 EVAL_LENWRONG=1 python run.py code-interpreter-8g 500 8
```

`EVAL_MAXTOK` is the policy's output limit, `EVAL_STRICT=1` adds the rule for the judge ("Grade only the student's
final answer line. If there is no such line, reply WRONG."), `EVAL_LENWRONG=1` grades truncated answers as WRONG
without calling the judge. To use another OpenAI-compatible endpoint, change `URL`, `MODEL` and the `api_key` of
the client in [eval_loop.py](eval_loop.py).
