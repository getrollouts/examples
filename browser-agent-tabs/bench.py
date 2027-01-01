"""Laeuft IN der Sandbox. Browser-Agent mit N offenen Tabs: Speicher, CPU, Ladezeit.
Chromium aus Debian 13 (apt), gesteuert ueber Playwright (executable_path).

    python3 bench.py setup
    python3 bench.py run <tabs>
"""
import json, os, subprocess, sys, time

CHROME = "/usr/bin/chromium"
URLS = [
    "https://en.wikipedia.org/wiki/Large_language_model",
    "https://github.com/microsoft/playwright",
    "https://developer.mozilla.org/en-US/docs/Web/JavaScript",
    "https://docs.python.org/3/library/asyncio.html",
    "https://www.bbc.com/news",
    "https://news.ycombinator.com/",
    "https://stackoverflow.com/questions/tagged/python",
    "https://www.theverge.com/",
    "https://arxiv.org/list/cs.AI/recent",
    "https://huggingface.co/models",
    "https://www.npmjs.com/package/react",
    "https://pypi.org/project/requests/",
    "https://www.imdb.com/chart/top/",
    "https://www.espn.com/",
    "https://edition.cnn.com/",
    "https://vercel.com/",
    "https://www.figma.com/",
    "https://www.nasa.gov/",
    "https://www.nationalgeographic.com/",
    "https://www.w3.org/",
]


def mem_used_mb():
    info = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":")
        info[k] = int(v.split()[0])
    return (info["MemTotal"] - info["MemAvailable"]) / 1024, info["MemTotal"] / 1024


def chrome_pss_mb():
    tot = 0
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            cmd = open("/proc/%s/cmdline" % pid, "rb").read()
            if b"chrom" not in cmd:
                continue
            for line in open("/proc/%s/smaps_rollup" % pid):
                if line.startswith("Pss:"):
                    tot += int(line.split()[1])
        except OSError:
            pass
    return tot / 1024


def cpu_times():
    v = list(map(int, open("/proc/stat").readline().split()[1:]))
    return sum(v), v[3] + v[4]


def setup():
    t0 = time.time()
    r = subprocess.run("sudo -n apt-get update -qq && sudo -n DEBIAN_FRONTEND=noninteractive apt-get install -y -qq chromium fonts-liberation",
                       shell=True, capture_output=True, text=True)
    t1 = time.time()
    r2 = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], capture_output=True, text=True)
    t2 = time.time()
    ver = subprocess.run([CHROME, "--version"], capture_output=True, text=True).stdout.strip()
    import importlib.metadata as md
    used, total = mem_used_mb()
    print(json.dumps({"apt_s": round(t1 - t0, 1), "apt_rc": r.returncode, "pip_s": round(t2 - t1, 1), "pip_rc": r2.returncode,
                      "chromium": ver, "playwright": md.version("playwright"), "nproc": os.cpu_count(),
                      "mem_total_mb": round(total), "err": (r.stderr + r2.stderr)[-300:]}))


AD_HOSTS = ("doubleclick.net", "googlesyndication.com", "google-analytics.com", "googletagmanager.com",
            "googletagservices.com", "adservice.google", "amazon-adsystem.com", "facebook.net", "facebook.com",
            "scorecardresearch.com", "taboola.com", "outbrain.com", "criteo.com", "criteo.net", "adnxs.com",
            "chartbeat.com", "chartbeat.net", "hotjar.com", "segment.com", "segment.io", "optimizely.com",
            "nr-data.net", "newrelic.com", "pubmatic.com", "rubiconproject.com", "casalemedia.com", "openx.net",
            "moatads.com", "quantserve.com", "permutive.com", "yieldmo.com", "teads.tv", "brightcove.net",
            "krxd.net", "bluekai.com", "demdex.net", "omtrdc.net", "adsrvr.org", "tiktok.com", "twitter.com",
            "linkedin.com", "bing.com", "clarity.ms", "sentry.io", "onetrust.com", "cookielaw.org")


def _route(mode):
    def handler(route):
        req = route.request
        host = req.url.split("/")[2] if "://" in req.url else ""
        if any(host == h or host.endswith("." + h) for h in AD_HOSTS):
            return route.abort()
        if mode == "lite" and req.resource_type in ("image", "media", "font"):
            return route.abort()
        return route.continue_()
    return handler


def run(n, mode="full"):
    if mode.startswith("single"):
        return run_single(n, mode)
    from playwright.sync_api import sync_playwright
    n = int(n)
    base_used, total = mem_used_mb()
    res = {"mode": mode, "tabs": n, "nproc": os.cpu_count(), "mem_total_mb": round(total), "base_used_mb": round(base_used),
           "loads": [], "errors": [], "crashed": False}
    peak_used = peak_pss = 0
    ct0, ci0 = cpu_times()
    t0 = time.time()
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, executable_path=CHROME)
        ctx = b.new_context(viewport={"width": 1366, "height": 900})
        if mode in ("noads", "lite"):
            ctx.route("**/*", _route(mode))
        pages = []
        for i in range(n):
            url = URLS[i % len(URLS)]
            try:
                pg = ctx.new_page()
                pages.append(pg)
                s = time.time()
                pg.goto(url, wait_until="load", timeout=45000)
                res["loads"].append(round(time.time() - s, 2))
            except Exception as e:
                res["errors"].append("%s: %s" % (url, str(e)[:120]))
                if not b.is_connected():
                    res["crashed"] = True
                    break
            u, _ = mem_used_mb(); peak_used = max(peak_used, u); peak_pss = max(peak_pss, chrome_pss_mb())
        res["open_s"] = round(time.time() - t0, 1)
        ct1, ci1 = cpu_times()
        res["cpu_busy_pct_during_open"] = round(100 * (1 - (ci1 - ci0) / max(1, ct1 - ct0)), 1)
        ct2, ci2 = cpu_times()
        for _ in range(10):
            time.sleep(2)
            u, _ = mem_used_mb(); peak_used = max(peak_used, u); peak_pss = max(peak_pss, chrome_pss_mb())
        ct3, ci3 = cpu_times()
        res["cpu_busy_pct_idle_tabs"] = round(100 * (1 - (ci3 - ci2) / max(1, ct3 - ct2)), 1)
        res["settled_used_mb"] = round(mem_used_mb()[0])
        res["settled_pss_mb"] = round(chrome_pss_mb())
        s = time.time(); chars = 0
        for pg in pages:
            try:
                pg.bring_to_front(); chars += len(pg.inner_text("body", timeout=10000))
            except Exception as e:
                res["errors"].append("read: %s" % str(e)[:80])
        res["read_all_s"] = round(time.time() - s, 2); res["chars"] = chars
        u, _ = mem_used_mb(); peak_used = max(peak_used, u); peak_pss = max(peak_pss, chrome_pss_mb())
        b.close()
    res["peak_used_mb"] = round(peak_used); res["peak_chrome_pss_mb"] = round(peak_pss)
    ls = sorted(res["loads"]); res["load_median_s"] = ls[len(ls) // 2] if ls else None
    print(json.dumps(res))


def run_single(n, mode):
    """Gleiche URLs, aber wie ein Agent: Tab oeffnen, laden, Text lesen, Tab schliessen."""
    from playwright.sync_api import sync_playwright
    n = int(n)
    base_used, total = mem_used_mb()
    res = {"mode": mode, "tabs": n, "nproc": os.cpu_count(), "mem_total_mb": round(total), "base_used_mb": round(base_used),
           "loads": [], "errors": [], "crashed": False}
    peak_used = peak_pss = 0
    ct0, ci0 = cpu_times()
    t0 = time.time(); chars = 0
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True, executable_path=CHROME)
        ctx = b.new_context(viewport={"width": 1366, "height": 900})
        if mode == "single-noads":
            ctx.route("**/*", _route("noads"))
        for i in range(n):
            url = URLS[i % len(URLS)]
            try:
                pg = ctx.new_page()
                s = time.time()
                pg.goto(url, wait_until="load", timeout=45000)
                res["loads"].append(round(time.time() - s, 2))
                chars += len(pg.inner_text("body", timeout=10000))
                u, _ = mem_used_mb(); peak_used = max(peak_used, u); peak_pss = max(peak_pss, chrome_pss_mb())
                pg.close()
            except Exception as e:
                res["errors"].append("%s: %s" % (url, str(e)[:120]))
                if not b.is_connected():
                    res["crashed"] = True
                    break
        res["open_s"] = round(time.time() - t0, 1)
        ct1, ci1 = cpu_times()
        res["cpu_busy_pct_during_open"] = round(100 * (1 - (ci1 - ci0) / max(1, ct1 - ct0)), 1)
        res["chars"] = chars
        b.close()
    res["peak_used_mb"] = round(peak_used); res["peak_chrome_pss_mb"] = round(peak_pss)
    ls = sorted(res["loads"]); res["load_median_s"] = ls[len(ls) // 2] if ls else None
    print(json.dumps(res))


if __name__ == "__main__":
    {"setup": setup, "run": run}[sys.argv[1]](*sys.argv[2:])
