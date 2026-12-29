# Paused sandbox vs. fresh reload, 9.5 to 80 million rows

A LangGraph thread keeps a DuckDB table in memory inside a sandbox. Between turns the sandbox is
paused and its id is stored in the LangGraph checkpoint. After a break, `pause_vs_reload.py` compares

- **paused:** resume the sandbox from the checkpoint, run the query (twice)
- **fresh:** new sandbox, download and load the same data, run the query

```bash
pip install e2b-code-interpreter langgraph langgraph-checkpoint-sqlite
export E2B_API_KEY=...             # your sandbox provider key
export E2B_DOMAIN=getrollouts.dev  # leave unset for E2B itself
python pause_vs_reload.py --years 2024 --template code-interpreter-32g 600 3600
python pause_vs_reload.py --years 2023,2024 --template code-interpreter-64g 600 3600
```

Breaks are counted from the start of turn 1. Results go to `results.jsonl`.

## Results (Dec 29, 2026)

`results.csv` has every run. Times in seconds, sandbox work only (no model calls).

| rows | RAM | break | paused: resume + first query | fresh: create + download + load + query |
|---|---|---|---|---|
| 9.5 M | 1.9 GiB | 10 min | 1.58 to 1.64 (3 runs) | 7.75 (1 run) |
| 9.5 M | 1.9 GiB | 1 h | 4.19 to 4.20 (3 runs) | 7.58 to 8.25 |
| 41.2 M | 6.2 GiB | 10 min | 5.91 to 6.23 (3 runs) | 18.35 to 19.33 |
| 41.2 M | 6.2 GiB | 1 h | 6.53 (1 run) | 17.93 |
| 79.5 M | 12.4 GiB | 10 min | 6.85, 12.70, 20.77 (3 runs) | 31.56 to 32.43 |
| 79.5 M | 12.4 GiB | 1 h | 6.55 (1 run) | 37.06 |

Notes:

- Resume itself took 0.4 to 1.0 s (one run 1.9 s). The first query after resuming is slower because
  memory comes back when it is first touched. The second query was warm again in every run.
- The 9.5 M row runs read the Parquet files directly over DuckDB httpfs (as in part one of the
  article). The 41 M and 80 M row runs download each file with one request and load from local disk,
  which is what `pause_vs_reload.py` does.
- Two 9.5 M row reloads after 10 minutes failed because the data CDN rate-limited us (HTTP 403)
  after too many parallel downloads. Keep parallel runs low.
