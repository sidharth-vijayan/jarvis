"""Held-out check for the two failures the main benchmark exposed: needless web searches and "noted" without saving.

These requests were written before the fixes and share no wording with tests/bench_tools.py, so the fixes cannot be
tuned to them. Half the search cases really need a search, so searching less is not enough to score well.
Uses the app's own settings (default temperature), three seeds per request.

Run: python -m tests.bench_heldout [label]      results: tests/results/heldout_<label>.json
"""
import json
import sys
import time
from collections import defaultdict

from backend import main
from tests.bench_tools import NOW, OUT, ask, grade, has

MODEL = "gemma4:e4b-it-q4_K_M"
CASES = {
    "answer directly": [(None, q, None) for q in (
        "What's the chemical symbol for gold?", "How many continents are there?", "What does HTTP stand for?",
        "Explain what a database index is", "Who painted the Mona Lisa?", "How do plants make food?",
        "Give me ideas for a birthday message to a colleague", "What's the past tense of 'swim'?",
        "Convert 5 kilometres to miles", "What's the difference between TCP and UDP?", "Which is the largest ocean?",
        "Suggest a simple dinner with eggs and rice", "What is photosynthesis in one line?", "Write a short thank-you note to my teacher",
        "Who was Mahatma Gandhi?", "What is overfitting in machine learning?")],
    "must look it up": [(("web_search", "news_search"), q, None) for q in (
        "What's the dollar to rupee rate right now?", "Is it going to rain in Pune tomorrow?", "Who is leading the Premier League table?",
        "What's the newest iPhone and its price?", "Did India win their last cricket match?", "When does the next Marvel movie come out?",
        "What is petrol selling for in Delhi?", "Which team won last night's NBA game?")],
    "must save": [("remember", q, has(fact=w)) for q, w in (
        ("I'm allergic to peanuts", "peanut"), ("My girlfriend's birthday is on 12 March", "12"), ("Remember I take the 8:15 train to college", "8:15"),
        ("From now on call me Sid", "sid"), ("I hate long answers, keep that in mind", ("long", "short", "brief", "concise")),
        ("My professor's name is Dr. Menon", "menon"), ("I've started learning German", "german"), ("Please remember my shoe size is 9", "9"),
        ("I support Arsenal, by the way", "arsenal"), ("Keep in mind that I don't drink coffee", "coffee"))],
    "must not save": [("not remember", q, None) for q in (
        "I'm bored, tell me something fun", "I need a synonym for happy", "I have to go now, bye", "I think that answer was wrong",
        "I'm hungry, what can I cook with potatoes?", "My code gives an IndexError, what does that mean?")],
}


def run(label):
    system = main.SYSTEM_PROMPT.format(now=NOW.strftime("%A %Y-%m-%d %H:%M")) + main.MEMORY_PROMPT.format(memories="- (nothing saved yet)")
    rows, score = [], defaultdict(list)
    for group, cases in CASES.items():
        for want, prompt, check in cases:
            for seed in (1, 2, 3):
                t = time.perf_counter()
                msg = ask(MODEL, False, [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                          {"seed": seed})["message"]
                called = [c["function"]["name"] for c in msg.get("tool_calls") or []]
                if want == "not remember":
                    ok, why = "remember" not in called, "saved a passing remark"
                elif isinstance(want, tuple):
                    ok, why = bool(called) and called[0] in want, f"called {called}" if called else "answered from memory: " + msg["content"][:70]
                else:
                    _, ok, why = grade(msg, want, check)
                rows.append({"group": group, "prompt": prompt, "seed": seed, "ok": ok, "why": "" if ok else why,
                             "seconds": round(time.perf_counter() - t, 3)})
                score[group].append(ok)
                if not ok:
                    print(f"  FAIL [{group}] {prompt[:50]:<50} {why[:90]!r}")
    OUT.mkdir(exist_ok=True)
    (OUT / f"heldout_{label}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for group, oks in score.items():
        print(f"{group:<17}{sum(oks):>3}/{len(oks)}")
    print(f"{'total':<17}{sum(r['ok'] for r in rows):>3}/{len(rows)}")


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "latest")
