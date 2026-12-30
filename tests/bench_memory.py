"""Does JARVIS really save what it is told? Real model, whole chat endpoint, checked in the database (a temporary one).

"dev" was used while building the fix. "final" was written afterwards and run once, so it is the honest number.
Run: python -m tests.bench_memory dev|final
"""
import asyncio
import json
import os
import sys
import tempfile

os.environ["JARVIS_DB"] = os.path.join(tempfile.mkdtemp(), "bench.db")

import httpx  # noqa: E402

from backend import db, main  # noqa: E402

SETS = {
    "dev": (["I live in Sharjah these days", "My brother studies medicine", "I wear glasses", "Bear in mind that I get up at 6 every morning",
             "I really dislike horror films", "My laptop is an Asus ROG", "Call my mother Amma when you mention her",
             "I am training for a half marathon", "Just FYI I am left-handed", "I play the guitar", "My favourite food is biryani", "I prefer metric units"],
            ["I am so tired today", "I need to buy milk later", "I am waiting for my cab", "That joke was good",
             "I have an exam in an hour, wish me luck", "I just finished lunch"]),
    "final": (["I'm lactose intolerant", "My best friend is Arjun", "I'm in my final year of engineering", "I speak Malayalam at home",
               "My parents' anniversary is on 4 May", "I want to become an AI engineer", "I drive a blue Swift", "I can't stand loud music",
               "I always use dark mode", "My cat is named Miso", "I usually study late at night", "I'm a huge Formula 1 fan",
               "My blood group is O positive", "I go to the gym on Mondays and Thursdays", "I'm scared of heights", "My sister works in Bangalore"],
              ["I'm heading out now", "I didn't get that, say it again", "I feel a bit sick this morning", "My tea is getting cold",
               "I think you're funny", "I'm stuck in traffic", "I lost my train of thought", "Give me a minute, my phone is ringing",
               "I liked your last answer", "Can I ask you something?"]),
}


async def run(name):
    db.init()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test", timeout=120) as c:
        for title, items, expected in (("lasting facts saved", SETS[name][0], True), ("passing remarks left alone", SETS[name][1], False)):
            right = 0
            for message in items * 2:
                db.delete_memories([m["id"] for m in db.list_memories()])
                r = await c.post("/api/chat", json={"message": message, "mode": "fast"})
                kept = [m["text"] for m in db.list_memories()]
                right += bool(kept) == expected
                if bool(kept) != expected:
                    said = "".join(e.get("text", "") for e in map(json.loads, r.text.splitlines()) if e["type"] == "token")
                    print(f"  MISS {message!r}: {said[:70]!r} saved={kept}")
            print(f"{title}: {right}/{2 * len(items)}", flush=True)


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1]))
