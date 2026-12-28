"""Runs INSIDE the sandbox: a smolagents CodeAgent answers 8 data questions about a generated shop dataset.

Usage: python agent_task.py <base_url> <model> <out.json> [--code-only]

The dataset is deterministic (2 million orders, DuckDB hash functions), and the reference answers are computed
directly in SQL. --code-only appends one sentence to every question: write only the code that is needed,
no comments, no print() calls, pass the result straight to final_answer.
"""
import json, sys, time, duckdb
from smolagents import CodeAgent, OpenAIServerModel

base_url, model_id, out = sys.argv[1], sys.argv[2], sys.argv[3]
code_only = "--code-only" in sys.argv[4:]

con = duckdb.connect("/tmp/shop.duckdb")
con.execute("""create or replace table orders as
select i as order_id,
       date '2026-01-01' + cast(hash(i, 1) % 365 as int) as day,
       (['CH','DE','AT','FR','IT'])[1 + cast(hash(i, 2) % 5 as int)] as country,
       (['books','games','garden','kitchen','toys','sports'])[1 + cast(hash(i, 3) % 6 as int)] as category,
       round(5 + (hash(i, 4) % 19500) / 100.0, 2) as amount,
       (hash(i, 5) % 100) < 4 as returned
from range(2000000) t(i)""")
con.close()

Q = [
 ("Which country has the highest total amount of non-returned orders? Answer with the country code only.",
  "select country from orders where not returned group by 1 order by sum(amount) desc limit 1"),
 ("How many orders were returned in total? Answer with an integer.",
  "select count(*) from orders where returned"),
 ("In which month (1-12) was the total amount of all orders highest? Answer with the month number.",
  "select month(day) from orders group by 1 order by sum(amount) desc limit 1"),
 ("What is the average order amount in the category 'garden', rounded to 2 decimals?",
  "select round(avg(amount), 2) from orders where category = 'garden'"),
 ("Which category has the highest return rate? Answer with the category name.",
  "select category from orders group by 1 order by avg(returned::int) desc limit 1"),
 ("How many distinct days have more than 5,500 orders? Answer with an integer.",
  "select count(*) from (select day from orders group by 1 having count(*) > 5500)"),
 ("What share of the total amount comes from CH, in percent, rounded to 1 decimal?",
  "select round(100 * sum(amount) filter (where country = 'CH') / sum(amount), 1) from orders"),
 ("What is the total amount of returned 'toys' orders in DE, rounded to 2 decimals?",
  "select round(sum(amount), 2) from orders where returned and category = 'toys' and country = 'DE'"),
]
ref = [duckdb.connect("/tmp/shop.duckdb", read_only=True).execute(sql).fetchone()[0] for _, sql in Q]


def correct(ans, r):
    a = str(ans).strip().strip(".").replace(",", "")
    if isinstance(r, (int, float)):
        try:
            return abs(float(a.split()[0].rstrip("%")) - float(r)) <= (0.011 if isinstance(r, float) else 0)
        except Exception:
            return False
    return a.lower() == str(r).lower()


RULE = " Write only the code that is needed: no comments, no print() calls; pass the result directly to final_answer."
model = OpenAIServerModel(model_id=model_id, api_base=base_url, api_key="none",
                          extra_body={"chat_template_kwargs": {"enable_thinking": False}}, temperature=0)
res = []
for i, (q, _) in enumerate(Q):
    agent = CodeAgent(tools=[], model=model, additional_authorized_imports=["duckdb", "pandas"], max_steps=8)
    prompt = ("The DuckDB file /tmp/shop.duckdb has a table orders(order_id, day, country, category, amount, returned). "
              + q + " Use duckdb.connect('/tmp/shop.duckdb', read_only=True)." + (RULE if code_only else ""))
    t = time.time()
    try:
        ans, err = agent.run(prompt), None
    except Exception as e:
        ans, err = None, type(e).__name__
    dt = time.time() - t
    steps = len([s for s in agent.memory.steps if type(s).__name__ == "ActionStep"])
    tin = sum(getattr(getattr(s, "token_usage", None), "input_tokens", 0) or 0 for s in agent.memory.steps)
    tout = sum(getattr(getattr(s, "token_usage", None), "output_tokens", 0) or 0 for s in agent.memory.steps)
    ok = correct(ans, ref[i]) if err is None else False
    res.append({"q": i + 1, "ok": ok, "answer": str(ans)[:80], "ref": str(ref[i]), "s": round(dt, 1), "steps": steps,
                "in_tok": tin, "out_tok": tout, "err": err})
    print(json.dumps(res[-1]), flush=True)
json.dump(res, open(out, "w"))
