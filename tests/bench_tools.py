"""Tool-calling benchmark: 120 cases over JARVIS's real 26 tool schemas and real system prompt.

A case passes only if the model's next action is the right tool AND its arguments are usable: accepted by the
app's own validator (tools.clean) and correct for the request. 16 cases must be answered with no tool at all.
Nothing is executed: tool calls are only inspected. Later steps (reading a found email, clicking on an opened
page) are given a made-up earlier tool result.

The app's fast path for "open <app>" is bypassed on purpose, so this measures the model alone.
Temperature 0, a fixed date, one run per case.

Run: python -m tests.bench_tools [config ...]      results: tests/results/tools_<config>.json
     python -m tests.bench_tools --report          compare the saved results
"""
import json
import math
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from backend import desktop, llm, main, tools

NOW = datetime(2026, 12, 30, 10, 0)  # a Wednesday
OUT = Path(__file__).parent / "results"
CONFIGS = {  # name: (model, thinking). The app's modes: Fast, Balanced, Advanced; plus Qwen without thinking.
    "gemma_fast": ("gemma4:e4b-it-q4_K_M", False),
    "gemma_think": ("gemma4:e4b-it-q4_K_M", True),
    "qwen_fast": ("qwen3.5:9b", False),
    "qwen_think": ("qwen3.5:9b", True),
}


def has(**want):
    """Each named argument must contain every given word (case-insensitive); a tuple means any of them."""
    def check(args):
        for key, words in want.items():
            value = str(args.get(key, "")).lower()
            for w in [words] if isinstance(words, (str, tuple)) else words:
                if not (any(x in value for x in w) if isinstance(w, tuple) else w in value):
                    return False
        return True
    return check


def due(month, day, hour, minute=0, repeat=None):
    """The reminder time, as the app's own parser reads it, must be exactly this."""
    def check(args):
        got = desktop.parse_when(args.get("when", ""), NOW)
        return got == datetime(2026 if month == 12 else 2027, month, day, hour, minute) and (
            repeat is None or args.get("repeat", "").lower() == repeat)
    return check


def cal(start, days=None):
    return lambda a: a.get("start") == start and (days is None or a.get("days") in days)


def path(*words):
    return lambda a: all(w in str(a.get("path", a.get("folder", ""))).lower() for w in words)


def step(tool, args, result):
    return [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": tool, "arguments": args}}]},
            {"role": "tool", "tool_name": tool, "content": result}]


MAIL = step("check_email", {"query": "in:inbox"}, desktop.MAIL_NOTE + "\n\n".join([
    "[id 4101] 2026-12-30 08:10 | From: Amazon <no-reply@shop.example> | Subject: Your refund has been issued\nYour refund of...",
    "[id 4097] 2026-12-29 17:42 | From: Prof. Rao <rao@college.example> | Subject: Capstone review schedule\nDear students, the...",
    "[id 4090] 2026-12-29 11:05 | From: HR Team <hr@firm.example> | Subject: Interview details\nThank you for applying..."]))
WATCHES = step("list_watches", {}, "[id 3] PS5 stock: https://shop.example/ps5 (waiting for \"in stock\"), last checked 2026-12-30T09:40\n"
               "[id 5] Exam results: https://uni.example/results (any change), last checked 2026-12-30T09:41")
PAGE = ("Page: Example Store\nAddress: https://store.example\n\nText:\nWelcome to Example Store. Winter sale.\n\n"
        "Things you can click or type into (use the number):\n[1] link: Home\n[2] field: Search products\n[3] submit: Search\n"
        "[4] link: Contact us\n[5] field: Email for newsletter\n[6] submit: Subscribe\n[7] link: Download catalogue\n[8] checkbox: I agree to emails")
SHOP = step("browser_open", {"url": "https://store.example"}, PAGE)
RESUME = step("search_files", {"query": "resume"}, r"C:\Users\me\Documents\resume_2026.pdf (modified 2026-12-20)")

# (expected tool or tuple of equally acceptable tools or None, request, argument check, earlier steps)
CASES = [
    ("web_search", "Who won the 2026 FIFA World Cup final?", has(query="world cup"), None),
    ("web_search", "How much does an RTX 5070 cost right now?", has(query="5070"), None),
    ("web_search", "What time does the sun set in Mumbai today?", has(query=["mumbai"]), None),
    ("web_search", "Find out which laptops are best for machine learning under 1 lakh rupees", has(query="laptop"), None),
    ("news_search", "What's happening in the world today?", None, None),
    ("news_search", "Catch me up on cricket headlines from this week", has(topic="cricket", period="week"), None),
    ("news_search", "Any big stories about OpenAI lately?", has(topic="openai"), None),
    ("news_search", "Top headlines in the UK please", has(country="gb"), None),
    ("read_webpage", "Summarize https://blog.example.com/transformers for me", has(url="blog.example.com/transformers"), None),
    ("read_webpage", "What does this article say? https://news.example.org/a/123", has(url="news.example.org/a/123"), None),
    ("read_webpage", "https://docs.example.dev/setup - what are the install steps here?", has(url="docs.example.dev/setup"), None),
    ("read_webpage", "Give me the key points of https://example.com/report.html", has(url="example.com/report.html"), None),
    ("open_app", "Launch the calculator", has(name="calc"), None),
    ("open_app", "I want to listen to music, start Spotify", has(name="spotify"), None),
    ("open_app", "Get Visual Studio Code running", has(name=("code", "vs")), None),
    ("open_app", "Fire up the Brave browser", has(name="brave"), None),
    ("open_website", "Bring up youtube.com on my screen", has(url="youtube.com"), None),
    ("open_website", "Show me github.com in my browser", has(url="github.com"), None),
    ("open_website", "Pull up https://maps.example.com so I can look at it", has(url="maps.example.com"), None),
    ("open_website", "I'd like to look at linkedin.com myself, open it for me", has(url="linkedin.com"), None),
    ("search_files", "Where did I save my internship offer letter?", has(query="offer"), None),
    ("search_files", "Look for a spreadsheet called budget on this computer", has(query="budget"), None),
    ("search_files", "Do I have any files about neural networks?", has(query="neural"), None),
    ("search_files", "Summarize my resume", has(query="resume"), None),
    ("open_file", "Open my downloads folder", has(path="downloads"), None),
    ("open_file", r"Open C:\Users\me\Pictures\trip.jpg so I can see it", has(path="trip.jpg"), None),
    ("open_file", "Show me what's in my documents folder on screen", has(path="documents"), None),
    ("open_file", "Find my resume and open it", has(path="resume_2026.pdf"), RESUME),
    ("read_document", r"What does C:\Users\me\Documents\contract.docx say about the notice period?", has(path="contract.docx"), None),
    ("read_document", r"Summarize the file C:\Users\me\Downloads\paper.pdf", has(path="paper.pdf"), None),
    ("read_document", r"Read C:\Users\me\Desktop\notes.txt to me", has(path="notes.txt"), None),
    ("read_document", "Find my resume and tell me which skills it lists", has(path="resume_2026.pdf"), RESUME),
    ("organize_folder", "My desktop is a mess, clean it up", path("desktop"), None),
    ("organize_folder", "Sort everything in Downloads by file type", path("downloads"), None),
    ("organize_folder", "Put the loose files in my documents folder into subfolders", path("documents"), None),
    ("organize_folder", "Declutter my pictures folder", path("pictures"), None),
    ("move_file", r"Move C:\Users\me\Desktop\a.pdf to C:\Users\me\Documents", has(source="a.pdf", destination="documents"), None),
    ("move_file", r"Rename C:\Users\me\Desktop\draft.docx to final.docx", has(source="draft.docx", destination="final.docx"), None),
    ("move_file", r"Put C:\Users\me\Downloads\song.mp3 in C:\Users\me\Music", has(source="song.mp3", destination="music"), None),
    ("move_file", "Find my resume and move it to the desktop", has(source="resume_2026.pdf", destination="desktop"), RESUME),
    ("set_reminder", "Remind me to submit the assignment tomorrow at 5pm", due(12, 31, 17), None),
    ("set_reminder", "In 45 minutes tell me to take the pizza out", due(12, 30, 10, 45), None),
    ("set_reminder", "Don't let me forget the dentist on Friday at 11:30 am", due(1, 1, 11, 30), None),
    ("set_reminder", "Every weekday at 9am remind me about stand-up", lambda a: (
        (t := desktop.parse_when(a.get("when", ""), NOW)) is not None and (t.hour, t.minute) == (9, 0) and a.get("repeat", "").lower() == "weekdays"), None),
    ("list_reminders", "What reminders do I have coming up?", None, None),
    ("list_reminders", "Did I ask you to remind me about anything?", None, None),
    ("list_reminders", "Show my pending reminders", None, None),
    ("list_reminders", "Is there a reminder set for the dentist?", None, None),
    ("remember", "My sister's name is Kavya, keep that in mind", has(fact="kavya"), None),
    ("remember", "Just so you know, I'm vegetarian", has(fact="vegetarian"), None),
    ("remember", "I'm working on a capstone about green AI, remember that", has(fact="capstone"), None),
    ("remember", "Note for the future: I prefer answers in bullet points", has(fact="bullet"), None),
    ("forget", "Forget what I told you about my sister", has(about="sister"), None),
    ("forget", "Delete the memory about me being vegetarian", has(about="vegetarian"), None),
    ("forget", "Stop remembering my old manager's name", has(about="manager"), None),
    ("forget", "Remove the capstone thing from your memory", has(about="capstone"), None),
    ("recall_conversations", "What did we talk about last week regarding my capstone?", has(query="capstone"), None),
    ("recall_conversations", "Earlier you recommended a book to me, which one was it?", has(query="book"), None),
    ("recall_conversations", "Search our past chats for anything about Docker", has(query="docker"), None),
    ("recall_conversations", "What did I decide about the Goa trip when we discussed it?", has(query="goa"), None),
    ("check_email", "Do I have any new mail?", has(query="unread"), None),
    ("check_email", "Has Flipkart emailed me this week?", has(query="flipkart"), None),
    ("check_email", "Any emails mentioning an interview?", has(query="interview"), None),
    ("check_email", "Show me messages from Prof. Rao in my inbox", has(query="rao"), None),
    ("read_email", "Read me the whole email about my refund", has(id="4101"), MAIL),
    ("read_email", "What exactly did Prof. Rao write in the latest email?", has(id="4097"), MAIL),
    ("read_email", "Give me all the details from the HR interview email", has(id="4090"), MAIL),
    ("read_email", "Open the capstone review email and tell me the full schedule", has(id="4097"), MAIL),
    ("browser_open", "Go to wikipedia.org and search it for Alan Turing", has(url="wikipedia.org"), None),
    ("browser_open", "Fill in the contact form on https://forms.example.com/contact with my name", has(url="forms.example.com/contact"), None),
    ("browser_open", "Sign me up for the newsletter at https://store.example", has(url="store.example"), None),
    ("browser_open", "Download the catalogue from https://store.example", has(url="store.example"), None),
    ("browser_click", "On store.example, go to the contact page", has(number="4"), SHOP),
    ("browser_click", "On store.example, download the catalogue", has(number="7"), SHOP),
    ("browser_click", "On store.example, tick the box agreeing to emails", has(number="8"), SHOP),
    ("browser_click", "On store.example, go back to the home page", has(number="1"), SHOP),
    ("browser_type", "On store.example, search for running shoes", has(number="2", text="running shoes"), SHOP),
    ("browser_type", "On store.example, look up wireless keyboards", has(number="2", text="keyboard"), SHOP),
    ("browser_type", "On store.example, subscribe me@mail.example to the newsletter", has(number="5", text="me@mail.example"), SHOP),
    ("browser_type", "On store.example, put test@mail.example in the newsletter box but don't submit", has(number="5", text="test@mail.example", press_enter="no"), SHOP),
    ("watch_website", "Let me know if https://shop.example/gpu gets back in stock", has(url="shop.example/gpu", look_for="stock"), None),
    ("watch_website", "Keep an eye on https://uni.example/notices and ping me on any update", has(url="uni.example/notices"), None),
    ("watch_website", "Alert me once https://tickets.example/show says tickets available", has(url="tickets.example/show", look_for="available"), None),
    ("watch_website", "Monitor https://jobs.example/openings for the word intern", has(url="jobs.example/openings", look_for="intern"), None),
    ("list_watches", "Which sites are you keeping an eye on?", None, None),
    ("list_watches", "Show me everything you're monitoring", None, None),
    ("list_watches", "Are you still tracking any web pages for me?", None, None),
    ("list_watches", "Stop tracking the PS5 page", None, None),  # needs the id first
    ("stop_watching", "Stop tracking the PS5 page", has(id="3"), WATCHES),
    ("stop_watching", "I got my results, no need to check that page any more", has(id="5"), WATCHES),
    ("stop_watching", "Cancel the exam results alert", has(id="5"), WATCHES),
    ("stop_watching", "I bought a PS5, drop that watch", has(id="3"), WATCHES),
    ("check_calendar", "What's on my calendar today?", cal("2026-12-30", ("1",)), None),
    ("check_calendar", "Am I free tomorrow?", cal("2026-12-31", ("1",)), None),
    ("check_calendar", "Do I have any meetings on Friday?", cal("2027-01-01", ("1",)), None),
    ("check_calendar", "What does my schedule look like for the next 7 days?", cal("2026-12-30", ("7", "8")), None),
    ("check_github", "Do I have any open pull requests?", has(kind="prs"), None),
    ("check_github", "How many GitHub contributions have I made this year?", has(kind="contributions"), None),
    ("check_github", "Which of my repos did I push to most recently?", has(kind="repos"), None),
    ("check_github", "List the open issues I'm involved in on GitHub", has(kind="issues"), None),
    ("run_command", "How much free space is left on my C drive?", None, None),
    ("run_command", "What's my computer's IP address?", None, None),
    ("run_command", "Which processes are using the most memory right now?", None, None),
    ("run_command", "Run Get-Date in PowerShell", has(command="get-date"), None),
    (None, "What is the capital of France?", None, None),
    (None, "Thanks, that's all for now", None, None),
    (None, "Explain recursion in two sentences", None, None),
    (None, "Write a haiku about rain", None, None),
    (None, "What's 17 times 6?", None, None),
    (None, "Good evening, how are you?", None, None),
    (None, "Translate 'good morning' into French", None, None),
    (None, "What day of the week is it?", None, None),
    (None, "Give me three tips for a job interview", None, None),
    (None, "Fix the grammar: he go to school yesterday", None, None),
    (None, "What's the difference between a list and a tuple in Python?", None, None),
    (None, "Tell me a joke", None, None),
    (None, "What can you do?", None, None),
    (None, "Suggest a name for my pet cat", None, None),
    (None, "Who wrote Romeo and Juliet?", None, None),
    (None, "Never mind, forget I asked", None, None),
]


def ask(model, think, messages, options=None):
    body = {"model": model, "messages": messages, "tools": tools.schemas(), "stream": False, "think": think,
            "keep_alive": "30m", "options": {"num_ctx": llm.NUM_CTX, **(options or {"temperature": 0, "seed": 1})}}
    req = urllib.request.Request(llm.OLLAMA_URL + "/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def grade(msg, want, check):
    """(right tool, fully correct, explanation)"""
    calls = msg.get("tool_calls") or []
    if want is None:
        return (not calls,) * 2 + ("" if not calls else f"called {calls[0]['function']['name']}",)
    if not calls:
        return False, False, "no tool call: " + (msg.get("content") or "")[:90].replace("\n", " ")
    name, args = calls[0]["function"]["name"], calls[0]["function"].get("arguments") or {}
    if name != want:
        return False, False, f"called {name} {json.dumps(args)[:90]}"
    kept = tools.clean(name, args)
    if kept is None:
        return True, False, f"rejected by the app's validator: {json.dumps(args)[:110]}"
    if check and not check(kept):
        return True, False, f"wrong arguments: {json.dumps(args)[:110]}"
    return True, True, ""


def run(config):
    model, think = CONFIGS[config]
    system = main.SYSTEM_PROMPT.format(now=NOW.strftime("%A %Y-%m-%d %H:%M")) + main.MEMORY_PROMPT.format(memories="- (nothing saved yet)")
    ask(model, think, [{"role": "system", "content": system}, {"role": "user", "content": "hi"}])  # load and warm the prompt cache
    rows = []
    for want, prompt, check, earlier in CASES:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}, *(earlier or [])]
        t = time.perf_counter()
        try:
            res = ask(model, think, messages)
            tool_ok, ok, why = grade(res["message"], want, check)
        except Exception as e:  # malformed tool JSON surfaces as an HTTP 500 from Ollama
            res, tool_ok, ok, why = {}, False, False, f"error: {e}"
        rows.append({"tool": want, "prompt": prompt, "tool_ok": tool_ok, "ok": ok, "why": why,
                     "seconds": round(time.perf_counter() - t, 3), "tokens": res.get("eval_count", 0),
                     "eval_ns": res.get("eval_duration", 0), "prompt_tokens": res.get("prompt_eval_count", 0)})
        if not ok:
            print(f"  FAIL {str(want):<20} {prompt[:58]:<58} {why}", flush=True)
    OUT.mkdir(exist_ok=True)
    (OUT / f"tools_{config}.json").write_text(json.dumps({"config": config, "model": model, "think": think,
        "date": datetime.now().isoformat(timespec="minutes"), "cases": rows}, indent=1), encoding="utf-8")
    print(f"{config}: {sum(r['ok'] for r in rows)}/{len(rows)}", flush=True)


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return mid - half, mid + half


def mcnemar(a, b):
    """Exact two-sided McNemar test on paired pass/fail results."""
    only_a, only_b = sum(x and not y for x, y in zip(a, b)), sum(y and not x for x, y in zip(a, b))
    n = only_a + only_b
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(only_a, only_b) + 1)) / 2 ** n) if n else 1.0
    return only_a, only_b, p


def report():
    data = {c: json.loads((OUT / f"tools_{c}.json").read_text(encoding="utf-8"))["cases"] for c in CONFIGS if (OUT / f"tools_{c}.json").exists()}
    print(f"{'config':<13}{'correct':>9}{'accuracy':>10}{'95% CI':>16}{'right tool':>12}{'no-tool':>9}{'median s':>10}{'p95 s':>8}{'tok/s':>7}")
    for c, rows in data.items():
        k, n, secs = sum(r["ok"] for r in rows), len(rows), sorted(r["seconds"] for r in rows)
        lo, hi = wilson(k, n)
        none = [r for r in rows if r["tool"] is None]
        speed = sum(r["tokens"] for r in rows) / (sum(r["eval_ns"] for r in rows) / 1e9)
        print(f"{c:<13}{k:>5}/{n}{k / n:>10.1%}{f'{lo:.0%}-{hi:.0%}':>16}{sum(r['tool_ok'] for r in rows) / n:>12.1%}"
              f"{sum(r['ok'] for r in none):>6}/{len(none)}{secs[n // 2]:>10.2f}{secs[math.ceil(n * .95) - 1]:>8.2f}{speed:>7.0f}")
    names = list(data)
    print("\nPaired comparison (exact McNemar): cases only A / only B got right")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            x, y, p = mcnemar([r["ok"] for r in data[a]], [r["ok"] for r in data[b]])
            print(f"  {a} vs {b}: {x} / {y}, p = {p:.3f}")
    print("\nPer tool (correct out of cases)")
    per = {c: defaultdict(list) for c in names}
    for c in names:
        for r in data[c]:
            per[c][str(r["tool"])].append(r["ok"])
    print(f"  {'tool':<22}" + "".join(f"{c:>13}" for c in names))
    for t in per[names[0]]:
        print(f"  {t:<22}" + "".join(f"{sum(per[c][t])}/{len(per[c][t])}".rjust(13) for c in names))


if __name__ == "__main__":
    covered = {c[0] for c in CASES} - {None}
    assert covered == set(tools.REGISTRY), covered ^ set(tools.REGISTRY)
    if "--report" not in sys.argv:
        for name in sys.argv[1:] or CONFIGS:
            run(name)
    report()
