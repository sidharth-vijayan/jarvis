# JARVIS: the full guide

Everything about how JARVIS works, how to run it, and how to change it. For the short version, see the
[README](../README.md).

- [1. What it is](#1-what-it-is)
- [2. What you can ask it](#2-what-you-can-ask-it)
- [3. How it works](#3-how-it-works)
- [4. Install and run](#4-install-and-run)
- [5. Connecting Gmail, Calendar and GitHub](#5-connecting-gmail-calendar-and-github)
- [6. Using it day to day](#6-using-it-day-to-day)
- [7. Changing things yourself](#7-changing-things-yourself)
- [8. Troubleshooting](#8-troubleshooting)
- [9. Known limitations](#9-known-limitations)
- [10. Project layout and tests](#10-project-layout-and-tests)
- [11. Your data, and removing JARVIS](#11-your-data-and-removing-jarvis)

## 1. What it is

JARVIS is a voice assistant for Windows that runs on your own laptop. You talk to it ("Hey JARVIS, ...") or type,
and it answers out loud, looks things up, reads your mail and calendar, sets reminders and does things on your PC.

The AI parts all run locally: the language model (through Ollama), speech recognition (Whisper), the voice
(Piper) and the wake word (openWakeWord). There are no cloud AI services, API keys or subscriptions. The
internet is used only for what you ask for: web searches, news, opening pages, and reading your Gmail, Calendar
and GitHub if you connect them.

## 2. What you can ask it

| Area | Try saying | Notes |
|---|---|---|
| Chat | "Explain black holes in one sentence" | |
| Web search | "Who won the last F1 race?", "gold price in India today" | Answers with links to the pages it read |
| News | "Latest Indian news", "AI news this week", "anything about Dubai today?" | Google News headlines by country, topic and time |
| Read a page | "Summarize https://..." | |
| Open apps | "Open Spotify", "can you open Chrome?" | Instant: skips the model |
| Files | "Find my resume", "summarize the PDF called project report", "tidy my Downloads folder" | Tidying asks for approval |
| Reminders | "Remind me to call mom tomorrow at 6pm", "remind me in 2 hours", "every weekday at 9am, stand-up" | Spoken in the window, or a Windows notification |
| Daily briefing | "Good morning", "brief me" | Also runs by itself at the time you set |
| Gmail (read-only) | "Check my unread mail", "any mail from my professor?" | Cannot send, delete or mark mail |
| Calendar (read-only) | "What's on this week?", "am I free Friday?" | |
| GitHub (read-only) | "My open pull requests", "how many contributions this year?" | |
| Memory | "Remember that my manager is Priya", "what did we discuss about my project?" | Everything saved is listed on the homescreen |
| Website watching | "Tell me when this page says in stock: https://...", "what pages are you watching?" | Checked every 30 minutes |
| Browser tasks | "Open wikipedia.org in the browser and search for Iron Man" | Buttons, Enter and downloads ask for approval |
| PC commands | "How much free space is on my C drive?" | Runs a PowerShell command after approval |
| Screens | "Show homescreen", "show the graph", "open settings", "go back" | |

## 3. How it works

```mermaid
flowchart LR
    You(("You")) -- "voice or text" --> Window["JARVIS window<br/>web/"]
    Window -- "microphone" --> Wake["Wake word<br/>openWakeWord"]
    Window -- "recording" --> STT["Speech to text<br/>Whisper"]
    Window -- "request" --> Server["FastAPI server<br/>backend/main.py"]
    Server --> Fast["Fast paths<br/>open an app"]
    Server --> LLM["Language model<br/>Ollama, Gemma or Qwen"]
    LLM -- "picks a tool" --> Gate{"Approval<br/>needed?"}
    Gate -- "no" --> Tools["Tools<br/>search, mail, files..."]
    Gate -- "yes, after you approve" --> Tools
    Tools --> LLM
    LLM -- "reply" --> Window
    Window -- "text" --> TTS["Voice<br/>Piper"] --> You
    Tray["Tray launcher<br/>jarvis.pyw"] -. "starts" .-> Server
    Tray -. "opens" .-> Window
```

**The parts**

- **The window** (`web/`) is plain HTML, CSS and JavaScript, shown in an Edge "app" window. It has the three
  screens, records your voice, plays the replies and shows the approval cards.
- **The server** (`backend/`) is a FastAPI app on `127.0.0.1:8765`, so only this laptop can reach it. It holds the
  conversation, talks to the model, runs the tools and stores everything in SQLite.
- **The tray launcher** (`jarvis.pyw`) starts the server, opens the window, and stays in the system tray. While
  the window is closed it still delivers reminders as notifications, listens for "Hey JARVIS" (and opens the
  window when it hears it), and opens the window for the daily briefing. Ctrl+Alt+J opens the window too.

**What happens when you say "Hey JARVIS, remind me to call mom tomorrow at 6pm"**

1. The window streams your microphone to the server in 80 ms pieces. The wake-word model scores each piece, and
   when "Hey JARVIS" scores above the threshold, the window starts recording.
2. Recording stops after 1.2 seconds of quiet. Whisper turns it into text, on the laptop.
3. The server checks a few **fast paths** first. "Open <app>" goes straight to the app without asking the model,
   because it is instant and the model sometimes misreads it.
4. Otherwise the text goes to the **language model** with instructions, your saved memories, the recent
   conversation, and the list of **tools** it may use. The model replies, or asks for a tool, here
   `set_reminder(text="call mom", when="tomorrow 6pm")`.
5. If the tool is consequential (moving files, running a command, pressing a button on a website, deleting a
   memory), the server shows you an **approval card** with the exact effect and waits for Approve or Deny, or a
   spoken "yes" or "no". The model cannot skip this: it is enforced by the server, outside the model.
6. The tool runs, its result goes back to the model, and the model writes the reply. It streams to the window and
   Piper speaks it sentence by sentence.
7. Every tool call is recorded in an audit log in the database.

**Models.** The mode menu (top right) picks the model:

| Mode | Model | Behaviour |
|---|---|---|
| Fast | Gemma 4 E4B (4-bit) | Answers straight away. The default |
| Balanced | Gemma 4 E4B | Thinks before answering; slower, better on tricky questions |
| Advanced | Qwen 3.5 9B | Thinks before answering; slowest and smartest |

Gemma fits entirely in the 8 GB GPU; Qwen partly spills to the CPU. The model stays loaded for 30 minutes after
use. Speech recognition uses Whisper `small.en` when plugged in and the faster `base.en` on battery, because
Windows slows the CPU on battery.

**Web search** has no official free API, so JARVIS tries Yahoo (three of its addresses) and then DuckDuckGo,
and uses the first that answers. It opens the top pages and gives the model their text, and the server (not the
model) lists the pages it actually read as sources. **News** comes from Google News' RSS feeds, which can filter by
country, topic and time.

**Safety rules, enforced in code**

- File tools only work inside your user folder. Nothing deletes or overwrites a file; moves never replace an
  existing file.
- Commands that delete data, change system settings or download code are refused outright, even with approval.
- In the browser, JARVIS never types into password or card fields, and it stops at CAPTCHAs for you to solve.
  It only opens public web addresses, never this laptop's own services or your home network.
- Text from web pages, emails and files is treated as untrusted information. The model is told never to follow
  instructions found in it.
- Passwords and tokens (Gmail, Calendar, GitHub) are stored in Windows Credential Manager, never in files, the
  database or the chat.

## 4. Install and run

**You need:** Windows 11, Python 3.12 or newer, Microsoft Edge, [Ollama](https://ollama.com), and ideally an NVIDIA
GPU with 8 GB. About 15 GB of disk for the models.

**First-time setup** (in the project folder):

```
ollama pull gemma4:e4b-it-q4_K_M
ollama pull qwen3.5:9b
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m piper.download_voices --data-dir data\voices en_GB-alan-medium en_US-ryan-medium en_GB-alba-medium
.venv\Scripts\python -c "from openwakeword.utils import download_models; download_models(['hey_jarvis'])"
```

`qwen3.5:9b` is only needed for Advanced mode. The speech-recognition models download themselves on first use.

**Start it:** double-click the **JARVIS** shortcut on the desktop, or run:

```
.venv\Scripts\pythonw jarvis.pyw
```

The window opens and a JARVIS icon appears in the tray (near the clock). Allow the microphone when asked.
The first answer after starting takes longer while the model loads; after that, answers take a few seconds.

- **Closing the window** keeps JARVIS running in the tray. Say "Hey JARVIS" or press **Ctrl+Alt+J** to bring
  it back.
- **To stop JARVIS completely:** right-click the tray icon and choose **Quit**.
- **Start with Windows:** Settings, General, "Start JARVIS when Windows starts". It starts quietly in the tray.
- **Without the app window:** `.venv\Scripts\python -m backend`, then open http://127.0.0.1:8765 in a browser.

To make a desktop shortcut yourself: target `<project>\.venv\Scripts\pythonw.exe "<project>\jarvis.pyw"`, with
the project folder as "Start in".

## 5. Connecting Gmail, Calendar and GitHub

All three are optional and read-only, and connect from **Settings**. Paste secrets only into JARVIS's Settings.

**Gmail**

1. Turn on 2-Step Verification for your Google account at myaccount.google.com/security.
2. Create an app password at myaccount.google.com/apppasswords (name it "JARVIS"). Google shows a 16-letter
   code once.
3. In JARVIS: Settings, Gmail. Enter your address and the code, then Connect.

Work or school Google accounts often block app passwords; use a personal one.

**Google Calendar**

1. In Google Calendar on the web: Settings, click your calendar on the left, "Integrate calendar".
2. Copy **Secret address in iCal format** (it ends in `basic.ics`).
3. In JARVIS: Settings, Google Calendar. Paste it, then Connect.

**GitHub**

1. Create a fine-grained token at github.com/settings/personal-access-tokens/new: all repositories,
   read-only access to Contents, Issues, Pull requests and Metadata.
2. In JARVIS: Settings, GitHub. Paste it, then Connect.

Fine-grained tokens cannot read notifications; pull requests, issues, repositories and contributions work.

## 6. Using it day to day

**The three screens**

- **Orb** (default): the live orb, system stats, inbox, transcript and an activity log of everything JARVIS does.
- **Homescreen**: status of every part, conversations, quick commands, system monitor, models and your memories.
- **Graph**: a 3D map of what JARVIS knows about (conversations, memories, models, voices). Click a node to
  inspect it.

**Voice tips**

- Say "Hey JARVIS" and your request in one breath, or wait for "Yes?". After a spoken reply it listens a few
  seconds for a follow-up, at most twice in a row.
- Saying "Hey JARVIS" while it is talking interrupts it.
- If the wake word does not trigger, the status line shows how close it came ("closest match 40%").
- Background noise matters: a video playing nearby can set it off. A recording that runs 30 seconds without a pause
  is ignored as background audio.

**Approvals.** When a card appears, check what it says, then click Approve or Deny, or say "yes" or "no".
Unanswered cards expire after 3 minutes, and nothing happens.

**Memory.** Say "remember that ..." to save a fact. The homescreen's Memory panel lists everything; you can edit or
delete each item, or untick "remember things" to switch memory off.

**Daily briefing.** Set the time in Settings, General. At that time JARVIS reads out today's events, reminders and
unread mail, opening its window if it is closed. If the laptop was off, you get it when you next start it that day.

## 7. Changing things yourself

**From Settings (no code)**

| What | Where |
|---|---|
| Which model each mode uses | Settings, Models |
| Briefing time, start with Windows | Settings, General |
| Voice, speed, volume, microphone | Settings, Voice |
| Wake word on/off, listening while the window is closed | Settings, Voice |
| When replies are spoken (always / only when you speak / never) | Settings, Voice |
| How loud speech must be to count | Settings, Voice, Speech threshold |
| Memory on/off, edit or delete memories | Homescreen, Memory |

**With an environment variable.** Set one with `setx NAME value` in a terminal, then Quit and restart JARVIS:

| Variable | Default | What it does |
|---|---|---|
| `JARVIS_WAKE_THRESHOLD` | `0.5` | Lower makes "Hey JARVIS" trigger more easily (and falsely more often) |
| `JARVIS_WHISPER_MODEL` | `small.en` plugged in, `base.en` on battery | Force one speech model, e.g. `base.en` for speed |
| `JARVIS_HOTKEY` | `ctrl+alt+j` | Shortcut that opens the window |
| `JARVIS_KEEP_ALIVE` | `30m` | How long the model stays loaded after use |
| `JARVIS_PORT` | `8765` | Local port of the server |
| `JARVIS_OLLAMA_URL` | `http://127.0.0.1:11434` | Where Ollama listens |
| `JARVIS_DB` | `data\jarvis.db` | Database location |
| `JARVIS_VOICES` | `data\voices` | Folder with Piper voices |

**In the code** (restart JARVIS after a change)

| What | File and place |
|---|---|
| Personality and instructions | `SYSTEM_PROMPT` in `backend/main.py` |
| Colours and look | the variables at the top of `web/style.css` (`--accent` is the cyan) |
| Screen layout | `web/index.html` |
| Another voice | download a Piper voice into `data/voices`, then pick it in Settings |
| A different model | `ollama pull <model>`, then pick it in Settings, Models |
| Names for apps ("vs code" means Visual Studio Code) | `ALIASES` in `backend/desktop.py` |
| Commands that are always refused | `DANGEROUS` in `backend/desktop.py` |
| Search engines and their order | `ENGINES` in `backend/web.py` |
| How often watched pages are checked | `WATCH_MINUTES` in `backend/desktop.py` |
| How much conversation the model sees | `HISTORY_CHARS` in `backend/main.py` |

**Adding a new tool.** Tools are plain async functions with the `@tool` decorator in `backend/desktop.py`. The
description tells the model when to use it; every parameter is a string:

```python
@tool("Tell the user a random fact about space.", label=lambda a: "Finding a space fact",
      topic="What the fact should be about, for example Mars")
async def space_fact(topic: str) -> Result:
    return Result(f"A fact about {topic}: ...")
```

Add `risk="confirm", preview=<async function returning the card text>` to make it ask for approval first.
Mention the tool in `SYSTEM_PROMPT` if the model should prefer it for certain requests.

## 8. Troubleshooting

| Problem | What to do |
|---|---|
| JARVIS does not start | Read `data\server.log`. Usually Ollama is not running: start Ollama, then JARVIS |
| "Ollama is not running" in the chat | Start Ollama (it normally starts with Windows) |
| "Hey JARVIS" does not trigger | Check the microphone in Settings, Voice. If the status shows "closest match" just under 50%, lower `JARVIS_WAKE_THRESHOLD` to `0.4` |
| It triggers by itself | A video or call nearby. Raise `JARVIS_WAKE_THRESHOLD`, or turn off "listen while the window is closed" |
| Slow to understand speech on battery | Expected; it already switches to the faster model. Plug in for best accuracy and speed |
| The first answer is very slow | The model is loading into the GPU. Later answers take a few seconds |
| Web search finds nothing | The free search pages sometimes refuse automated requests for a while. Try again later; news still works |
| "Gmail refused that address and app password" | Make a new app password; 2-Step Verification must be on |
| The window is blank or stuck | Quit from the tray and start again |
| A setting from `setx` has no effect | Quit JARVIS from the tray (not just the window), then start it again |

## 9. Known limitations

- **The model is small.** A 4-billion-parameter model, chosen to run free on an 8 GB laptop GPU. It is good at
  everyday requests, search, reminders and summaries, but it can misread a table, pick the wrong tool, or refuse
  harmless requests. Advanced mode (Qwen 9B) is smarter but slower.
- **Web search depends on free search pages** with no official API. They sometimes refuse automated requests,
  so search can fail for a while.
- **Windows and English only.** The wake word is fixed to "Hey JARVIS".
- **Gmail, Calendar and GitHub are read-only.** JARVIS cannot send mail, create events or post to GitHub.
- **It listens only while running.** If you Quit from the tray, "Hey JARVIS" does nothing until you start it
  again.
- **Browser tasks** stop at CAPTCHAs, passwords and card details, by design.

## 10. Project layout and tests

| Path | What it is |
|---|---|
| `jarvis.pyw` | Tray launcher: starts the server, opens the window, hotkey, background wake word, reminders, briefing |
| `backend/main.py` | The FastAPI app: chat and agent loop, approval gate, settings, briefing, all HTTP endpoints |
| `backend/tools.py` | Tool registry, plus web search, news and reading pages |
| `backend/desktop.py` | Apps, files, documents, reminders, memory, mail, calendar, GitHub, browser and command tools |
| `backend/web.py` | Search engines, Google News, safe page fetching |
| `backend/browser.py` | The Edge window JARVIS drives for browser tasks |
| `backend/mail.py`, `accounts.py` | Gmail (IMAP), Google Calendar (iCal) and GitHub |
| `backend/llm.py`, `voice.py`, `db.py` | Ollama client; Whisper, Piper and the wake word; SQLite |
| `web/` | The interface: `index.html`, `style.css`, `app.js`, `voice.js`, `graph.js` |
| `tests/` | One runnable check per area |
| `data/` | Created at runtime (not in git): database, voices, logs, browser profiles |

Run any test with `.venv\Scripts\python -m tests.test_backend` (or `test_voice`, `test_wake`, `test_desktop`,
`test_when`, `test_open_app`, `test_memory`, `test_mail`, `test_accounts`, `test_watch`, `test_browser`,
`test_search_parsers`). `test_web` uses the real internet. The tests never touch your real accounts.

## 11. Your data, and removing JARVIS

Everything stays in the project's `data` folder:

| Item | Location |
|---|---|
| Conversations, memories, reminders, settings, audit log, watched pages | `data\jarvis.db` |
| JARVIS window's browser profile | `data\app-window` |
| Browser-task profile (your sign-ins there) | `data\browser-profile` |
| Voices | `data\voices` |
| Server log | `data\server.log` |
| Gmail app password, Calendar link, GitHub token | Windows Credential Manager (`jarvis-gmail`, `jarvis-accounts`) |

Audio is never saved: recordings are transcribed in memory and discarded.

**To remove JARVIS:** turn off "Start with Windows" in Settings, Quit from the tray, disconnect Gmail, Calendar
and GitHub in Settings (this deletes their secrets), then delete the project folder. The models can be removed
with `ollama rm gemma4:e4b-it-q4_K_M` and `ollama rm qwen3.5:9b`.
