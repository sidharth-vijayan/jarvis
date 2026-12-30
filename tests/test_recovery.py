"""Recovering from failures outside JARVIS: a model that dies while loading, blocked search pages, and a reply that
says "noted" without saving anything. No Ollama or internet needed. Run: python -m tests.test_recovery"""
import asyncio
import json
import os
import tempfile

os.environ["JARVIS_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

import httpx  # noqa: E402

from backend import db, llm, main, web  # noqa: E402

CRASH = "llama-server process has terminated: exit status 0xc0000409: CUDA error"
real_client = httpx.AsyncClient


def with_transport(handler):
    return lambda **k: real_client(transport=httpx.MockTransport(handler), timeout=k.get("timeout"))


async def collect(gen):
    return [x async for x in gen]


def model_load():
    calls = []

    def dies(times, error=CRASH):
        def handler(request):
            calls.append(1)
            return httpx.Response(500, json={"error": error}) if len(calls) <= times else httpx.Response(200, text='{"message": {"content": "hi"}}\n')
        return handler
    llm.LOAD_PAUSE = 0
    for times, error, tries, works in ((0, CRASH, 1, True), (2, CRASH, 3, True), (9, CRASH, 3, False), (9, "model not found", 1, False)):
        calls.clear()
        llm.httpx.AsyncClient = with_transport(dies(times, error))
        try:
            out = asyncio.run(collect(llm.chat_stream("m", [], False)))
            assert works and out[0]["message"]["content"] == "hi"
        except RuntimeError as e:
            assert not works and error in str(e), e
        finally:
            llm.httpx.AsyncClient = real_client
        assert len(calls) == tries, (times, error, len(calls))


def search_pages():
    seen = []

    def handler(request):  # DuckDuckGo blocks; Yahoo fails until its fifth request
        seen.append(request.url.host)
        if "duckduckgo" in request.url.host:
            return httpx.Response(202, text="prove you are human")
        yahoo = sum("yahoo" in h for h in seen)
        return httpx.Response(500) if yahoo < 5 else httpx.Response(200, text='<div class="algo-sr"><a href="https://r.search.yahoo.com/x/RU=https%3a%2f%2fa.example/RK=2/RS=y"><h3>A</h3></a></div>')

    async def run():
        async with real_client(transport=httpx.MockTransport(handler)) as c:
            return await web.search(c, "q")
    web.PAUSE = 0
    web._blocked_until.clear()
    assert asyncio.run(run())[0]["url"] == "https://a.example"
    assert sum("duckduckgo" in h for h in seen) == 2
    seen.clear()
    assert asyncio.run(run())[0]["title"] == "A"
    assert not any("duckduckgo" in h for h in seen), "a blocking engine was asked again straight away"


def missed_facts():
    for about in ("I'm vegetarian", "my dog is called Bruno", "Remember the spare key is outside", "Call me Sid"):
        assert main.ABOUT_USER.search(about), about
    for other in ("What is the capital of France?", "Tell a joke", "Summarize this imaginary myth"):
        assert not main.ABOUT_USER.search(other), other
    db.init()

    def fake(second):
        async def chat_stream(model, messages, think, tools=None):
            if messages[0]["content"] == main.FACT_CHECK:
                assert [t["function"]["name"] for t in tools] == ["remember"]
                yield {"message": second}
            else:
                yield {"message": {"content": "Noted, you like jazz."}, "done": True}
        return chat_stream

    async def say():
        async with real_client(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as c:
            r = await c.post("/api/chat", json={"message": "I like jazz", "mode": "fast"})
            return [json.loads(x) for x in r.text.splitlines()]
    llm.chat_stream = fake({"content": "NO"})
    asyncio.run(say())
    assert db.list_memories() == []
    llm.chat_stream = fake({"tool_calls": [{"function": {"name": "remember", "arguments": {"fact": "The user likes jazz.", "category": "preference"}}}]})
    events = asyncio.run(say())
    assert [m["text"] for m in db.list_memories()] == ["The user likes jazz."]
    assert "".join(e["text"] for e in events if e["type"] == "token") == "Noted, you like jazz." and events[-1]["type"] == "done"
    db.set_settings({"memory_enabled": "0"})
    db.delete_memories([m["id"] for m in db.list_memories()])
    asyncio.run(say())
    assert db.list_memories() == [], "saved although memory is switched off"


if __name__ == "__main__":
    model_load()
    search_pages()
    missed_facts()
    print("recovery OK")
