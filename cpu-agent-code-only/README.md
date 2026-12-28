# CPU agent: one line in the prompt cut the output by 47%

A smolagents CodeAgent answers 8 data questions about a 2-million-row DuckDB table. The model, Qwen3.6 35B-A3B
(Q4_K_M), runs with llama.cpp on the CPU of the same 64 GiB sandbox. On a CPU the run is bound by output tokens
(about 8 tokens per second), so what the model writes matters more than the system prompt.

`--code-only` appends one sentence to every question:

> Write only the code that is needed: no comments, no print() calls; pass the result directly to final_answer.

## Results (one run each, 28.12.2026)

| | baseline | code only |
|---|---|---|
| correct | 8 of 8 | 8 of 8 |
| output tokens, all 8 questions | 1,251 | 665 (-47%) |
| time for the questions | 217.3 s | 150.9 s (-31%) |
| question 1 (cold prompt cache) | 64.6 s | 58.8 s |
| questions 2 to 8 | 152.7 s | 92.1 s (-40%) |
| agent steps | 9 | 8 |

Raw results per question: [results/baseline.json](results/baseline.json), [results/code-only.json](results/code-only.json).

## Run it

```bash
pip install e2b-code-interpreter
export E2B_API_KEY=e2b_...
export E2B_DOMAIN=getrollouts.dev
python run.py              # baseline
python run.py --code-only  # with the extra sentence
```

`run.py` needs a sandbox with 64 GiB (template `code-interpreter-64g`, set another one with `TEMPLATE=...`). It builds
llama.cpp, downloads the model (about 20 GB), starts llama-server and runs [agent_task.py](agent_task.py) inside the
sandbox. Building and downloading take a few minutes; the questions themselves take 2.5 to 4 minutes.

Background in the post on dev.to: the original comparison and the follow-up with the code-only rule.
