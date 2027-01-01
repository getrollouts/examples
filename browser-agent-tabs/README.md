# Browser agent: how many tabs fit into a sandbox

Headless Chromium (Debian 13 package) driven by Playwright opens real websites in 1 to 40 tabs, waits 20 s with all
tabs open, then reads the text of every tab. Measured: peak memory, Chromium PSS, CPU busy while opening and while
the tabs sit idle, load time per page, time to read all tabs, errors and crashes.

Modes:

- `full`: all requests
- `noads`: requests to 46 ad, tracking and consent hosts aborted
- `lite`: like `noads`, plus images, media and fonts aborted
- `single`, `single-noads`: the same URLs one tab at a time (open, load, read text, close), the way an agent works
  through a list

## Run it

```bash
pip install e2b
export E2B_API_KEY=e2b_...
export E2B_DOMAIN=getrollouts.dev
python run.py code-interpreter-8g 1,5,10,20,40 full
python run.py code-interpreter-8g 20,40 noads,lite,single,single-noads
```

Each call starts one fresh sandbox, installs Chromium and Playwright (about 45 to 70 s), then runs every mode and tab
count in a fresh browser. Results are appended to `results.jsonl`. Raw results of the runs from 01.01.2027 are in
[results/](results/).
