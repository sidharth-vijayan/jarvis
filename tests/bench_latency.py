"""Latency benchmark through the real server: time to first token (TTFT) and end-to-end time, p50/p95.

60 typed requests in Fast mode, each in a new conversation, sent one at a time to /api/chat on a separate server
with an empty temporary database: 24 plain chat, 20 local tools, 16 internet (8 news, 8 web search). Tools really
run, except that nothing touches real accounts and nothing opens on screen. TTFT is what the user perceives: from
sending the request to the first visible word, including any tool calls before it. Speech is not included.
With --cold: 3 cold starts instead, the model being unloaded before each.

Run: python -m tests.bench_latency [--cold]      results: tests/results/latency.json (timings only)
"""
import json
import math
import os
import platform
import random
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

import httpx
import psutil

PORT = 8768
BASE = f"http://127.0.0.1:{PORT}"
MODEL = "gemma4:e4b-it-q4_K_M"
OUT = Path(__file__).parent / "results" / "latency.json"

CHAT = ["What is the capital of Japan?", "Explain gravity in two sentences", "Tell me a joke", "What's 23 times 7?",
        "Write a haiku about the sea", "What is machine learning, briefly?", "Give me a name for a coffee shop",
        "How do I say thank you in Spanish?", "What is an API in one sentence?", "Why is the sky blue? Keep it short",
        "Good morning!", "Give me two tips for better sleep", "What does CPU stand for?", "Explain recursion simply",
        "Fix the grammar: she have two cat", "What is a black hole in one sentence?", "Who was Isaac Newton, briefly?",
        "Name three programming languages", "What is the boiling point of water?", "Write one line of motivation for me",
        "What is the opposite of ancient?", "Summarize Hamlet in two sentences", "What is a binary search?", "How are you today?"]
LOCAL = ["Remind me to stretch in 2 hours", "Remind me to pay rent tomorrow at 9am", "Remind me to call the bank on Friday at 11am",
         "Every weekday at 8am remind me to plan the day", "Remind me to drink water in 30 minutes", "What reminders do I have?",
         "Show my pending reminders", "Did I ask you to remind me about anything?", "Remember that my favourite colour is green",
         "Remember that I study computer science", "Remember that my dog is called Bruno", "Which sites are you monitoring?",
         "What pages are you keeping an eye on?", "What did we discuss earlier about gravity?", "Search our past chats for jokes",
         "Do I have any files about zebra migration?", "Look for a file called quarterly unicorn report",
         "Find a spreadsheet named moon budget", "Remind me to back up my laptop on Sunday at 6pm", "List my upcoming reminders"]
NEWS = ["Top world headlines", "Latest Indian news", "AI news this week", "Cricket news today", "Any news about space this week?",
        "Latest business headlines", "News about electric cars this week", "What's in the UK news today?"]
WEB = ["What is the current price of gold in India?", "Who won the most recent Formula 1 race?", "How tall is the Burj Khalifa?",
       "What is the latest stable version of Python?", "What is the population of Dubai?", "How much does a PS5 cost in India?",
       "Who is the current CEO of Intel?", "When is the next solar eclipse?"]


def ask(client, message):
    start, first, tools, failed, tokens = time.perf_counter(), None, [], [], 0
    with client.stream("POST", BASE + "/api/chat", json={"message": message, "mode": "fast"}) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            ev = json.loads(line)
            if ev["type"] == "token" and first is None:
                first = time.perf_counter() - start
            elif ev["type"] == "tool":
                tools.append(ev["name"])
            elif ev["type"] == "tool_result" and not ev["ok"]:
                failed.append(ev["name"])
            elif ev["type"] == "confirm":  # never approve anything in a benchmark
                httpx.post(f"{BASE}/api/confirm/{ev['id']}", json={"approve": False})
            elif ev["type"] == "error":
                raise RuntimeError(ev["message"])
            elif ev["type"] == "done":
                tokens = ev.get("tokens", 0)
    return {"ttft": first and round(first, 3), "total": round(time.perf_counter() - start, 3), "tools": tools, "failed": failed, "tokens": tokens}


def pct(values, p):
    """Nearest-rank percentile."""
    v = sorted(values)
    return v[max(0, math.ceil(len(v) * p) - 1)]


def line(name, rows):
    a, b = [r["ttft"] for r in rows if r["ttft"] is not None], [r["total"] for r in rows]
    print(f"{name:<16}{len(rows):>4}{pct(a, .5):>11.2f}{pct(a, .95):>9.2f}{pct(b, .5):>12.2f}{pct(b, .95):>9.2f}{max(b):>8.2f}")


def save(**part):
    """Merge one part (warm or cold) into the results file."""
    battery = psutil.sensors_battery()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    data |= {"model": MODEL, "mode": "fast", "os": platform.platform(), **part}
    for k in part:
        data[k + "_run"] = {"date": datetime.now().isoformat(timespec="minutes"), "plugged_in": bool(battery is None or battery.power_plugged)}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1), encoding="utf-8")


def cold_starts(client):
    """The model is unloaded from the GPU before each request."""
    rows = []
    for message in CHAT[4:7]:
        subprocess.run(["ollama", "stop", MODEL], check=True, capture_output=True)
        while client.get("http://127.0.0.1:11434/api/ps").json()["models"]:
            time.sleep(0.5)
        time.sleep(5)  # let the driver release the memory
        try:
            rows.append({"prompt": message, **ask(client, message)})
        except RuntimeError as e:
            rows.append({"prompt": message, "error": str(e)[:200]})
        print(" ", rows[-1], flush=True)
        save(cold=rows)


def main():
    tmp = tempfile.mkdtemp()
    env = os.environ | {"JARVIS_PORT": str(PORT), "JARVIS_DB": str(Path(tmp) / "bench.db"), "PYTHONIOENCODING": "utf-8"}
    # The server runs with accounts, app launching and commands stubbed out, so a wrong tool choice stays harmless.
    stub = ("import uvicorn\nfrom backend import main, tools\n"
            "async def off(**k): return tools.Result('Not available in this benchmark.', ok=False)\n"
            "for n in ('check_email','read_email','check_calendar','check_github','open_app','open_website','open_file','run_command',"
            "'browser_open','browser_click','browser_type','organize_folder','move_file'): tools.REGISTRY[n].run = off\n"
            f"uvicorn.run(main.app, host='127.0.0.1', port={PORT}, log_level='warning')\n")
    server = subprocess.Popen([sys.executable, "-c", stub], env=env)
    try:
        with httpx.Client(timeout=300) as client:
            for _ in range(100):
                try:
                    client.get(BASE + "/api/settings")
                    break
                except httpx.HTTPError:
                    time.sleep(0.3)
            if "--cold" in sys.argv:
                return cold_starts(client)
            ask(client, "hello")  # warm up: model loaded, prompt prefix cached
            work = [(k, m) for k, ms in (("chat", CHAT), ("local tool", LOCAL), ("news", NEWS), ("web search", WEB)) for m in ms]
            random.Random(1).shuffle(work)
            rows = []
            for kind, message in work:
                rows.append({"kind": kind, "prompt": message, **ask(client, message)})
                r = rows[-1]
                print(f"  {kind:<11}{r['ttft'] or 0:>7.2f}{r['total']:>7.2f}  {message[:48]:<48} {','.join(r['tools'])}{'  FAILED ' + ','.join(r['failed']) if r['failed'] else ''}", flush=True)
                if kind in ("news", "web search"):
                    time.sleep(3)  # be polite to the free search pages
    finally:
        for p in psutil.Process(server.pid).children(recursive=True) + [psutil.Process(server.pid)]:
            p.kill()
    save(warm=rows)
    print(f"\n{'seconds':<16}{'n':>4}{'TTFT p50':>11}{'p95':>9}{'total p50':>12}{'p95':>9}{'max':>8}")
    line("ALL", rows)
    for kind in ("chat", "local tool", "news", "web search"):
        line(kind, [r for r in rows if r["kind"] == kind])
    print("requests with a failed tool:", sum(bool(r["failed"]) for r in rows))


if __name__ == "__main__":
    main()
