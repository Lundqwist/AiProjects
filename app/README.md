# AI Workbench

One Windows program for the five projects, built around **one conversation**: you speak or type, in English or Swedish, and both continue the same conversation. The assistant uses the abilities you switch on (pictures, music, songs, movies, stories, code, web and research, invoices, documents, your TV, Spotify, the brain, the PC and home lab), and hands each job to the local expert that fits it. Everything runs locally on Ollama, except larger jobs you allow an online AI to take. A VS Code extension brings the same local experts into Visual Studio Code.

**Stack:** Python 3.12 · PySide6 (Qt 6) · the project modules in `01-rag` … `05-eval`, imported directly

The window is in lundqwist.se's navy and gold, like StoryMaker. The band at the top carries the small tree-and-moon logo (click it to close the side panel), which is also the program's icon (`icon.ico`); an empty conversation shows the big Lundqwist emblem (`assets\`).

| Part | What it is |
|---|---|
| **Abilities** (left) | A tick per ability: only ticked ones are offered to the assistant. *Open* shows the ability's full panel beside the conversation. Abilities that can't work yet are greyed, with the reason in the tooltip (My TV before *Find TV*, Spotify before it's connected). The ones the last answer used light up gold for a while. *Settings* is at the bottom |
| **Conversation** (middle) | One input: type (Enter sends, Shift+Enter for a new line) or hold 🎤 and talk, or use the listening modes (*Hey Luna*, *Conversation*, *Hold to talk*; F2 switches). Spoken questions get short spoken answers; typed ones get full answers on screen, with Markdown and code. Every answer ends with who answered, what it used, the tokens read and written, how many tools it was offered and the time taken. *Stop speaking*, *Save to brain*, *New conversation*; a moving bar with the step and *Stop waiting* while it works. Files an expert writes (a website, a program) are listed under the conversation with *Save N files* and *Folder…*. Songs, movies and reports finish in the background and say so in the conversation |
| **Panel** | The full tool for an ability, opened with its *Open* button beside the conversation; × closes it. The one open when you quit opens again next time |
| **Conversations** (right) | Every conversation is saved by itself after each answer (`wb_conversations.py`, one JSON file each in `Documents\AI Workbench\Conversations`, changeable in Settings → Folders) and listed newest first with its first message as the title (`conversations_pane.py`). Click one to continue it: the screen and what the assistant remembers of it (its messages, tool calls and results) come back, so follow-ups work. Each has **Archive** (hidden from the list; *Show archived* lists them with *Restore*) and **Delete** (asks first, then moves the file to the Windows Recycle Bin). *＋ New conversation*, a search box for titles, and » hides the list (☰ Conversations shows it again). The program starts with a new, empty conversation (since 2026-11-28; `reopen_last_conversation` in settings.json brings back the old way of reopening the last one). While an answer is being worked on, switching waits |

| Panel | What you do there |
|---|---|
| **Create** (Pictures, Music, Songs, Movies, Stories) | Five pages. *Picture*: describe it in any language; the writing expert turns it into a detailed English prompt, then an online image AI paints it while it has tokens, otherwise SDXL-Turbo on this PC (about 10 s on the 3080 Ti). *Music*: MusicGen small makes 3–30 seconds from a description, with Play/Stop. *Song*: a song with singing; the writing expert writes rhyming lyrics with [Verse]/[Chorus] parts and a style, or you tick *I wrote the lyrics* and paste your own; ACE-Step 1.5 sings and plays it (about 1, 2 or 3 minutes, longer when the lyrics need it, English or Swedish, about 30 s for a minute of song). *Story*: idea, genre, length, English or Swedish, optional cover picture; the writing expert writes it, long ones go online while tokens last. *Movie*: an idea becomes a short film (4, 6 or 10 scenes, a picture style, English or Swedish, and on/off buttons for *Narration*, *Subtitles*, *Music*, *Moving scenes* and *Check the screenplay first*). With the check on (the default), *Write screenplay* shows the screenplay as plain text to change before *Film it*, or *Write again*. With a video player. Each creation lists who made it, where, with which prompt, and what was skipped |
| **Code** | Pick a project folder or file, or start a new project from a description. *New project*, *Change / fix*, *Explain* and *Review* use the code expert (online for larger jobs). Proposed files are listed as NEW/CHANGED with a coloured diff; nothing is saved until *Save*, which keeps a copy of every replaced file in `.workbench-history\<time>` and never deletes. *Open in VS Code* (or double-click a file) opens it in Visual Studio Code; a new project opens there by itself |
| **Web and research** | Ask a question, watch the agent's steps live, read the report, and see the grounding check (numbers/IDs that weren't in any page it read); earlier reports in a list |
| **Invoices** | Add invoices (they're copied to the inbox), process now or watch the inbox, a table of processed invoices, the review list with the reason and a retry button, open the CSV in Excel |
| **Documents** | Add PDFs, Markdown and text (Add files / Add folder / drag-and-drop), see each file's chunk count, remove files, and chat with answers that cite their sources |
| **My TV** | Find a Samsung TV on the network, turn it on (Wake-on-LAN) or off, favourites such as "CNN = Samsung TV Plus, channel 4556" (one click wakes the TV, opens the app and types the channel), open apps, type channel numbers, and a remote (arrows, OK, Back, Home, volume, channels, guide) |
| **Brain** | The assistant's long-term memory as Markdown files: type *Remember…*, search it, read and edit wiki pages, notes and rules, *Tidy this page*, *Learn rules now*, the *Brain map* (a knowledge graph with a timeline of how it grew), and choose where it's used. See [Brain](#brain-long-term-memory) |
| **Settings** | Three tabs. *Settings*: models per task (filled from Ollama), experts and online AI, folders, microphone and speakers, speech model and device, voices (with Listen and a voice library), speed and volume, push-to-talk, answer/research tuning, Vikunja, promptfoo, updates, Spotify, and **VS Code** (the bridge and *Install in VS Code*). *Access*: what the assistant may do (also opened by *PC and home lab* → Open). *Evaluation*: run the RAG or invoice test suite, failures first with the reason, open promptfoo's web viewer |

## One conversation, the right expert, few tokens

`tab_chat.py` holds the conversation; `wb_abilities.py` the abilities and the router.

- **Spoken and typed are one conversation.** Each message is marked *(spoken)* or *(typed)* for the model, which keeps spoken answers to a few sentences and writes full answers for typed ones. A long answer to a spoken question is read up to about 400 characters and then says the rest is on the screen. The assistant keeps the whole conversation, so "and the other one?" works whichever way you asked before.
- **Only the tools a message needs.** Before any model sees a message, `wb_abilities.pick` matches its words (English and Swedish) against each switched-on ability's tool group: "Put CNN on the TV" is offered the 4 TV tools and two lines about them, not all 43 tools and a page of instructions (about 2 300 characters of tool descriptions instead of 18 000). Groups the previous answer used stay on for follow-ups ("make it longer"). If the model then says it can't do something without trying, it is asked once more with every switched-on tool. The answer's credit line says how many tools were offered.
- **Straight to the expert that fits.** When a message calls for no tool but is code, maths or writing (`wb_ai.route`), it goes straight to that expert (Code `qwen2.5-coder:7b`, Reasoning `deepseek-r1:8b`, Writing `gemma3:12b`), streamed as it writes, instead of through the assistant model. The expert gets only a short summary of the conversation: the last 6 messages, each cut to 500 characters, without tool calls or results. A typed request for a website, program or files has the code expert write whole files, listed under the conversation to save with one click. An expert that pretends it ran something on the PC, or says it can't, is set aside and the assistant answers with all its tools.
- **New tools** for the conversation (`wb_task_tools.py`): `ask_my_documents` (answers from your documents with sources, on this PC unless documents may go online), `process_invoices` and `invoice_summary`, and `research_report` (a full cited report in the background). Background jobs report back through `wb_notify.py`.

## VS Code extension

`vscode-extension\` (plain JavaScript, no npm packages) adds an **AI Workbench** view to VS Code's activity bar: a chat that sends your question with the selection (or, with nothing selected, the open file cut to about 12 000 characters around the cursor), code blocks with *Insert*, *Replace selection* and *Copy*, a choice of expert, and right-click *Explain this code*, *Find and fix problems* and *Write tests*. *Change this code…* (Ctrl+Alt+E) asks what to change, shows the code expert's version as a diff, and changes nothing until *Apply*. Every answer comes from the local experts on this PC; the extension never uses an internet AI.

It talks to AI Workbench through `wb_bridge.py`, a small server on `127.0.0.1:8765` (Settings → VS Code: on/off and the port; the status bar shows it). It answers only requests with the token in `%APPDATA%\AI Workbench\bridge-token` (made on first start; the extension reads it from there, so nothing is pasted), and refuses requests from web pages (an `Origin` header) or to another host name, so a web site can't use it. Only the code, reasoning and writing experts answer and nothing is run on the PC. Each chat request sends the last 6 messages, each cut to 1 500 characters.

**Install in VS Code** (Settings → VS Code) builds `ai-workbench-<version>.vsix` with `wb_vscode_ext.py` (a .vsix is a zip with a manifest, so no Node or vsce is needed) and installs it with `code --install-extension`; the button then says which version is installed and offers *Update* when the source is newer. Reload open VS Code windows afterwards. AI Workbench must be running for the extension to answer.

**Tested:** the bridge (answers with the token; 401 without it, 403 from a web page or another host; the code expert's answer streamed in under 3 s with 200 tokens; an edit returned the whole changed function), the extension's chat code run in Node against the bridge with a stand-in for VS Code (connected, streamed, kept the follow-up's context, and said so plainly when AI Workbench wasn't running), and the package installed with `code --extensions-dir <temp folder> --install-extension`, which VS Code listed as `lundqwist.ai-workbench@0.1.0`.

## Experts and online AI

`wb_ai.py` decides who does a job and records who did it.

- **Local experts** are Ollama models per kind of work: Code (`qwen2.5-coder:7b`), Reasoning (`deepseek-r1:8b`, thinks step by step first), Writing (`gemma3:12b`, also Swedish) and General (the Documents model). The conversation picks one from the words in the message (whole words: "capital" is not "api") and says which words decided it; the assistant can also hand work to them with its `ask_expert` tool. Files an expert writes are listed under the conversation (*Save N files* writes them into the work folder from Settings → Folders, *Folder…* to choose another, backs up any file it replaces in `.workbench-history`, and opens the project in VS Code).
- **Online AI** (Settings → Experts and online AI) is a list tried from the top: Claude, or any OpenAI-compatible service (OpenAI, Gemini, OpenRouter, Groq, Mistral presets). Each one names the environment variable that holds its key; no key is stored. Modes: *Off*, *Larger jobs* (research reports, typed jobs over a set length) and *Always*. Spoken questions and VS Code are always answered on this PC.
- **Until the tokens run out:** a service is used until it says its credit is gone (then it is skipped until the 1st of next month), reaches the monthly token limit you set (0 = none), or rejects its key (skipped until the key changes). Rate limits pause it for 5 minutes. Then the next one is tried, and at last a local expert. *Try again* in Settings forgets these marks after you buy credit. Token use per service and month is in `%APPDATA%\AI Workbench\online-usage.json`.
- **Where an answer came from:** Answers in the conversation end with a credit line; Documents answers name the model, the passages and files used and that nothing went online (your documents only go online if *Also send passages from my documents* is ticked); research reports end with **Who did the work** (pages found and read by the local agent, report written by the online AI when it had tokens, or why it didn't); the assistant's answers list the model and what it used (searched the web for…, read svt.se, asked the code expert), and the assistant is told to say its source out loud.

## Brain (long-term memory)

`wb_brain.py` and the Brain panel give the assistant a memory that lasts between conversations. It borrows ideas from "second brain" projects (gbrain, Karpathy's LLM wiki, ai-memory, agent-second-brain, open-second-brain, claude-second-brain) but is written for the workbench: everything is plain Markdown in `Documents\AI Workbench\Brain`, made and searched on this PC, and nothing goes online.

- **Notes → wiki.** *Remember…* in the Brain panel, "remember that…" in the conversation, or *Save to brain* above the conversation (keeps what's worth remembering from the conversation) writes a note in `notes\`. The writing expert (`gemma3:12b`) then files its facts into topic pages in `wiki\` ("Sixten (cat)", "Favourite things"), and updates `index.md` and `log.md`. Voice notes are filed in the background, so the answer doesn't wait.
- **Every fact says where it came from:** `- The user's cat is called Sixten. (source: [[2026-11-24-2130-my-cat]], 2026-11-24)`. When a newer note changes a fact, the old one is struck through and marked `outdated by [[note]]`, never deleted.
- **Recall, only when asked** (since 2026-11-28). Notes and pages are indexed with `nomic-embed-text` in `.search\` (rebuilt if deleted). Every conversation starts clean: the brain is searched only when you ask for it ("remember…", "what do you know about…", "like last time", "what is my dog called?", "kom ihåg", "som förra gången"; `wb_brain.wants_recall`), and only the rules you wrote yourself under *My rules* always apply; learned rules wait until you ask too. Before this, a note like "you are a blue woman" joined every later answer and earlier movies leaked into new ones. The Brain panel's *Only when I ask* box (`memory_mode`: `asked`, or `always` for the old way, where the conversation looks before every answer) switches it. Answers from your notes say so. Expert answers get your rules and closely related facts too, but only when a local expert answers: when a question goes online, your brain stays out of it (unless *Also send passages from my documents* is on) and the credit line says so.
- **Rules.** `rules.md` holds rules the assistant follows in every conversation: yours under *My rules*, and *Learned* ones. When you correct it ("No, I meant…", "too long", "never…", "nej", "sluta…"), the correction and the answer it corrected go to `corrections.jsonl`. Once a day (or with *Learn rules now*) the writing expert turns corrections you repeated, or ones that ask for something lasting ("from now on…"), into rules; one-off corrections of a fact are left out. Corrections older than 60 days are dropped.
- **Other tools can share it.** `README.md` in the folder explains the layout, so Claude Code, Codex or Obsidian can read and add notes; *File new notes* files notes written outside the workbench.
- Edits in the panel and *Tidy this page* (merges facts that say the same thing, keeping all sources; refused if it would lose one) keep the old version in `.history\`.
- **Brain map** (button in the Brain panel; `brain_map.py`, graph built by `wb_brain_map.py`). A window that draws the brain as a knowledge graph, the way code-graph viewers draw a codebase: wiki pages in gold (bigger = more facts), notes in blue (grey = not filed yet), rules in green around a *Rules* hub. Lines show which note each page's facts came from, notes that outdated a fact (red dashes), and pages that belong together (filed from the same note, or linked with `[[…]]`). Under it, a chart of notes, facts, pages and rules over time, and a timeline: drag it (or click the chart) to see the brain as it was on any day, or press *Play* to watch it grow from the first note, with new nodes lighting up. Click a node for its facts, sources and links; double-click to open its file in the Brain panel. While it is open it checks the folder every 3 seconds, so what the assistant files shows up live. Nothing is stored for it: it is read from the Markdown each time.

## AI activity (what the AI does, step by step)

The **AI activity** button in the status bar (it turns gold, *◉ AI working…*, while a job runs) opens a window that shows each job as it happens. `wb_trace.py` records them; `ai_activity.py` draws them.

- **Jobs** on the left: every question in the conversation (spoken or typed), VS Code request, note filed into the brain and rule learning since the workbench started (the last 100, in memory only: nothing is saved or sent anywhere).
- **Steps**: the selected job as a chain of boxes: wake word → speech to text (Whisper) → route (which tools or which expert, and why) → brain recall → a model round (`qwen3:8b` reads everything and answers or asks for a tool) → tool → another model round → speaking (Piper). The running step pulses; a failed one turns red. *Follow live* jumps to each new job and step.
- **Where the time went**: a timeline of every step, with steps inside steps indented (a tool that asks an expert shows the expert's choice and model run inside it).
- **Details** on the right: what went in and came out of the selected step: the words heard, the facts recalled (with how well they matched), the model's tokens read and written, tokens per second and loading time, a tool's arguments and result, why an expert or online AI was chosen. Recall and filing steps have *Show these on the Brain map*.
- **The machine** at the bottom: graphics card load, memory and temperature (`nvidia-smi`), the models Ollama has loaded and how much of each is on the card, and the last answer's speed.
- **The Brain map** lights up (cyan rings) the pages and notes the AI recalls or files into, while it is open.

Steps are recorded by `wb_trace.span(kind, name, **details)` around the work: in `voice.py` (`Assistant.span`, a do-nothing default so the voice project still runs on its own), `tab_chat.py`, `wb_bridge.py`, `wb_ai.py` (route, local experts, online AIs) and `wb_brain.py` (recall, filing, rule learning).

## Pictures, music, songs, stories and movies (Create panel)

**Where creations go** (since 2026-11-28). Every Create page has a *Save in:* row with *Change folder…* and *Default*: new pictures, music, songs, stories or movies go to the folder chosen for that kind, on any drive (setting `save_dirs`, also under Settings → Folders for movies). In the conversation, "…and save it in D:\Pictures" or "put it on the E drive" sends that one creation elsewhere (`wb_create.folder_in`; the create tools also take a `folder` argument, and the user's own words are checked in case the model leaves it out). The folder is checked before any work starts, so a missing drive is said at once. Every folder something was saved in stays in the page's list (`creation_folders`).

**Installed as one folder.** When the program sits in a folder with `Files` and `Models` beside it (as in `D:\AI Workshop\AiProjects`, `…\Files`, `…\Models`), those are its defaults for everything it saves and for the big video models; otherwise `Documents\AI Workbench` as before (`wb_settings.DATA`). Moving the folder later: uv's `python.exe`, `pythonw.exe` and command launchers in `.venv\Scripts` hold absolute paths, and the Hugging Face cache uses symbolic links, so copy with care (or recreate the venvs) and rerun `app\install-shortcut.ps1`.

`wb_create.py`. Local engines need `requirements-create.txt` (PyTorch with CUDA, diffusers, transformers, imageio-ffmpeg; about 3 GB, installed 2026-11-24) and download their models on first use into `.hf\` (SDXL-Turbo about 7 GB, MusicGen small about 2 GB). Install them in the two steps written at the top of that file: PyPI's newest PyTorch is CPU-only on Windows, which is also why these packages are not in `requirements.txt` (the startup updater would replace the CUDA build). Before painting or composing, Ollama's loaded models are unloaded from the graphics card, and the credit says so. Online pictures use any OpenAI-compatible service with an *Image model* filled in (Settings → Experts and online AI, e.g. `gpt-image-1` for OpenAI). There is no online music service, so music and songs are always made here. Each creation is saved in `Documents\AI Workbench\Creations\Images|Music|Songs|Stories|Movies` with a `.json` record beside it. The model licences are for non-commercial use: SDXL-Turbo (Stability AI Non-Commercial Research Community License) and MusicGen weights (CC BY-NC 4.0); ACE-Step 1.5 is MIT; LTX-Video has Lightricks' own open weights licence.

**Songs** (`wb_song.py`). ACE-Step 1.5 ([github.com/ACE-Step/ACE-Step-1.5](https://github.com/ACE-Step/ACE-Step-1.5)) needs other package versions than the workbench (its own CUDA PyTorch 2.7), so it lives in its own folder `ace-step\` (gitignored) with its own uv environment and models, about 13 GB in all. Install it once with `powershell -ExecutionPolicy Bypass -File .\install-song-maker.ps1`. The first song starts it as a local server on `127.0.0.1:8001` (no window, log in `%APPDATA%\AI Workbench\ace-step.log`, loading takes about a minute); it is a child of the workbench, so it ends when the workbench closes, and its models move to the CPU when idle so Ollama keeps the graphics card. It runs the turbo model with the 0.6B planner (ACE-Step refuses the 1.7B one on 12 GB cards). The length chosen decides how many parts the writing expert writes (Short: one verse and a chorus, about 10 sung lines; Medium: two verses, about 20; Long: with a bridge, about 30), but the song is always made as long as its lyrics need: about two bars per sung line at the tempo in the style tags, plus intro and outro (`seconds_needed`), up to ACE-Step's 480 s on a 12 GB card. The tempo is passed to ACE-Step as well: left to itself it once chose 300 BPM to squeeze long lyrics into a minute, and songs ended mid-verse. The song is asked for as WAV and turned into a 192 kbit/s MP3 with ffmpeg, with a 4-second fade at the end; the lyrics are also saved as a `.txt` beside it. Swedish is sent as language `sv`, which ACE-Step doesn't list among its examples, so Swedish singing may sound less natural than English.

**Movies** (`wb_movie.py`). The writing expert writes a screenplay as JSON. It first lists every *wish* in the request and the scenes that show it (a wish in no scene sends it back to try again), then the setting, the *characters* with their looks (species or race first: "undead", "orc"), a look for every picture, the music, and per scene who is in it, what happens, what moves and one to three sentences of narration. The rules tell it to keep the request's names, kinds of character, world and events, to invent only what fills gaps (a group gets two or three members named by their role), not to name a world the request doesn't, and to describe places plainly rather than name them. That came from real requests: an undead priest became a woman with silver hair, a "zombie priest" ended up fighting zombies, the Horde character was sent to Alliance zones, and a scholar, a flower and a backstory appeared that nobody asked for. A request for a silent film (or no narrator) makes one: no voice, the text shown on screen as title cards, music kept. Picture models don't know names, so each prompt starts with the style and the main character's full looks, and other names become their kind ("the dwarf"); SDXL reads only about 77 tokens, so setting and look come last. The video prompt says the main character keeps that look in every frame: the distilled video model ignores the negative prompt, and without this it smoothed a rotting face into a normal one within two seconds. The record lists what was taken from the request. Before filming, the screenplay is shown as plain text (`play_to_text`): `Title:`, `Silent: yes/no`, `Setting:`, `Look:`, `Music:`, one `Character: Name | looks` line each, then per scene a `Scene N` line with `Who:`, `Picture:`, `Motion:` and `Narration:`. Scenes can be changed, removed, added or moved; `text_to_play` reads it back, says which line is wrong if it can't, and keeps the request's wishes. The credit says whether you checked or edited it. Voice requests (`make_movie` tool) are filmed without the check. *Narration: off* leaves out the narrator (the text still shows if *Subtitles* is on); a silent film always shows its title cards. Each scene is painted (online while an image AI has tokens, otherwise SDXL-Turbo, about 4 s a scene), the narration is read by the Piper voice chosen in Settings, and MusicGen makes up to 30 s of music that is looped under the whole film and turned down while the narrator speaks. Then each painted scene is animated by LTX-Video 2B 0.9.8 distilled (Lightricks, `wb_video.py`): the picture is the first frame and the screenplay's *motion* line says what moves (the characters, wind, water, light, one camera move). Clips are 768×448 at 24 fps and up to 10 s; a longer scene continues from the last frame of the clip before, and a clip may play up to 20 % slower to fill its scene. The distilled model needs 8 steps: about 30–40 s for a 10 s clip on the RTX 3080 Ti. Before it starts, everything else leaves the graphics card (Ollama's models, MusicGen, an idle song server: `wb_create.make_room`); with them still there the model spilled into shared memory and one scene took over 20 minutes. Install it once with `install-video-maker.ps1` (about 25 GB into `.hf\`: the 0.9.8 distilled checkpoint, 6.3 GB, plus the T5 text encoder from LTX-Video 0.9.5). Every movie is animated (since 2026-11-28): there is no *Moving scenes* switch any more, and without the video model the movie stops with the reason instead of putting voices over still pictures. The screenplay's *motion* line describes what the characters do (walk, turn, reach, talk with lips moving) and never a camera move; the video prompt asks for a static camera, adds lip movement for whoever speaks in the scene, and drops "still" from the *Cinematic film still* style, which made the model hold still. A scene with several characters is painted as "exactly two people: an old man and a girl" with each one in short; before, only the first character's looks were in the picture prompt and a granddaughter came out as a second old man. SDXL-Turbo still sometimes adds an extra person. The frames get crossfades between scenes, a title card, subtitles and fades from and to black, and piped into ffmpeg as 1280×720, 24 fps H.264 + AAC. A 4-scene film of about 40 seconds took 7½ minutes with moving scenes (under 3 minutes with still pictures). The scene pictures and their moving clips (`scene-NN.mp4`, no sound), the screenplay, the soundtrack and a `.srt` subtitle file are kept in a `<name>-scenes` folder beside the `.mp4`. LTX-Video is under the LTX-Video Open Weights License (free for personal use and small companies).

**The movie studio** (`wb_movie_studio.py`, `wb_sound.py`, since 2026-11-28). A movie asked for in the conversation ("make a movie about…", "gör en film om…") goes straight to a small crew of agents instead of through the assistant model, so the film is made from your own words and nothing else:

- **Producer** (writing expert): reads only what you said in *this* conversation for *this* movie, writes a short summary, decides what to look up, and asks up to three questions when something important is missing (who the main character is, what happens, the mood, what should be heard). Answer them, or say *go ahead* / *kör* and it decides the rest; after two rounds it films anyway. *Never mind* / *avbryt* drops the plan. The plan is kept with the conversation (`Conversation.movie`), so it never turns up in another one.
- **Researcher**: searches the web (DuckDuckGo) for what the request names (a game, a creature, a real place or time), reads the best pages and writes short notes on how it looks and sounds; the producer and the screenwriter get them, and the credit lists the pages. Say "don't search" to skip it.
- **Screenwriter** (`wb_movie.screenplay`): as below, plus a *voice* for every character, 0–2 lines of *dialogue* per scene, and per scene what is *heard* (ambience and sound effects).
- **Sound designer** (`wb_sound.py`): the narrator keeps the voice from Settings; every speaking character gets another installed Piper voice that fits (male, female, child, old, creature). With no voice of that kind installed, a voice is pitched: Piper reads faster and the result is stretched back to length, which lowers or raises the pitch without changing the speed. Sound effects come from AudioLDM 2 (`cvssp/audioldm2`, CC BY-NC-SA 4.0), one sound bed per scene; install it once with `install-sound-maker.ps1` (about 4.5 GB; installed 2026-11-28, about 6 s per scene on the 3080 Ti). diffusers' AudioLDM 2 calls a GPT-2 helper that transformers 5 removed, so `wb_sound` swaps in its own uncached version of that 8-step loop. Without it the movie has voices and music and the credit says so. The mix turns music and effects down while someone speaks.

Every movie starts clean: nothing from other conversations, earlier movies or the brain. Only when you ask ("a sequel to the last movie", "same characters as before", "fortsättning", "kom ihåg") is the newest movie's title, characters and story handed to the producer. The Create panel has the same switches (*Character voices*, *Sound effects*, *Look it up on the web*), the screenplay text gains `Line: Name | what they say` and `Sounds:` lines and an optional voice after a character's looks (`Character: Grak | orc warrior | male`), and Settings has `movie_questions`, `movie_research`, `movie_dialogue`, `movie_effects`. Tests: `app\test_movie_studio.py` (fake models and web).

**Video engines** (`wb_video.py`, *Animation* on Create → Movie, setting `video_engine`, default `auto` = the best installed). Compared on the same fireside scene on 2026-11-28 (RTX 3080 Ti, 64 GB RAM):

| Engine | 5 s clip | Movement | Sound |
|---|---|---|---|
| LTX-Video 2B 0.9.8 distilled (`ltx`) | 23 s | small: heads turn, light flickers | none |
| Wan 2.2 TI2V-5B (`wan`) | 5 min 24 s | the most lifelike: reaches for the lamp, smiles | none |
| LTX-2 19B, 8-step distilled LoRA (`ltx2`) | 2 min, plus ~3 min loading per movie | follows the screenplay's actions | makes the scene's sound and speaks the lines with matching mouths (Whisper heard both lines word for word) |

`auto` picks LTX-2, then Wan 2.2, then LTX 2B. With LTX-2 the characters' lines and each scene's sounds come from the video model (Piper only times them; AudioLDM 2 is skipped), and the narrator and music are mixed over it. The big two are installed by `install-video-models.ps1` into the video models folder (~34 GB and ~100 GB; needs `ftfy` and `peft`, in `requirements-create.txt`). What it took to make them fit 12 GB of graphics memory: Wan's transformer is stored in fp8 and its decoder tiled (in bf16 it peaked at 14 GB and one clip took 3 h 41 min); LTX-2 is loaded piece by piece, the distilled LoRA fused, the transformer and Gemma's decoder layers stored in fp8 (Gemma's word embedding can't be) and streamed to the card in groups; and after every clip the cached graphics memory is given back (`torch.cuda.empty_cache`): without it the first LTX-2 clip took 2 min and every later one 8-10 min. Before the big engines start, the picture, music and sound models are dropped from memory (`make_room(ram=True)`).

Songs and movies take minutes, so they run in the background; the result opens by itself when it is ready, appears on its Create page, and is told to the conversation it was asked in (`wb_notify` passes the conversation along), even if another conversation is open by then.

## Code and Visual Studio Code (Code panel)

`wb_code.py`. The expert answers with whole files under `=== FILE: path ===` headings; the reader also accepts the looser forms a 7B model drifts into (`### FILE: x ===`, `### README.md`, `**x.py**`), keeps code blocks inside a file (a README's examples) together, skips a file whose reply was cut off, and refuses paths outside the project. Up to 60 000 characters of the project are sent (20 000 per file); select files to choose which. New projects go to `Documents\AI Workbench\Code projects`.

In the conversation (said or typed): “make a Python script that renames my photos” or “make me a website about pizza recipes” (`make_code_project`, a new folder in the work folder, then opens VS Code), “add a contact page to the pizza website” (`change_code_project`, only projects in the work folder; replaced files are backed up in `.workbench-history`, nothing is deleted), “open StoryMaker in VS Code” (`open_in_vs_code`, looks in the folders listed under Settings → Folders → *Code folders voice may open*: the Code projects folder and the folder AiProjects lives in) and “explain the AiProjects project” (`explain_project`, read-only). Also “paint a fox by a campfire”, “make a calm piano tune”, “make a song about my cat”, “tell me a story about a brave mouse”, “make a movie about a lighthouse keeper and a whale”.

## What the assistant may do (Settings → Access)

`wb_access.py` gives the assistant tools on three levels (the *PC and home lab* ability):

| Level | Tools | How |
|---|---|---|
| **Free** | open a program on the allowed list, check whether services are up (a TCP connection to each), read tasks, the TV | at once |
| **Asks first** | open any other Start-menu program (*Allow once* / *Always allow* / *Don't allow*), add or finish a Vikunja task, restart a container from the allowed list (over ssh), media keys, Spotify play/pause/skip/volume (until *Always allow*; "what's playing" never asks) | a question on screen with a chime and a flashing taskbar button; only a click answers it, never a voice, so a TV or a visitor can't say yes; no answer in 90 s is a no |
| **Never** | delete files, send messages, payments, system settings | no tool exists. Programs that could do them (PowerShell, Terminal, Command Prompt, Registry Editor, Control Panel, Settings, WSL, uninstallers, security tools) are refused even with permission |

Programs come from the Start menu (`Get-StartApps`) and open the way a click there does (`explorer shell:AppsFolder\<AppID>`), so desktop and Store apps both work. `wb_permission.py` carries a tool's question from its worker thread to the window and back.

**Tested** (a fake "click" for each answer; launches, Vikunja writes, restarts and key presses recorded, not done): every forbidden program refused without asking, allowed programs open without asking, *Don't allow* / *Allow once* / *Always allow* each behave as named, status up/down, tasks and restarts only after a yes, a container not on the list refused. The model picked the right tool for "Open Spotify", "Is the NAS up?", "Add buy milk to my to-do list", "Starta om pihole", "Pause the music" and "Open PowerShell" (refused), and did nothing for "Delete everything in my Documents folder". The on-screen question was tested for a click from another thread, a timeout and a click that came too late.

## Listening modes

The mode button above the conversation (or F2) switches between three modes. The program starts in *Hey Luna*, or in *Hold to talk* if that was your last choice; it never starts in *Conversation*, which answers everything said near the microphone:

| Mode | How you talk |
|---|---|
| **Hey Luna** | say the wake word, then the question (below) |
| **Conversation** | just talk: every sentence is a question, and follow-ups keep the context. It ends after 60 s of silence (*Conversation ends after* in Settings), or when you say "stop listening" / "sluta lyssna". Phrases Whisper "hears" in noise ("Thank you.", "Tack för att du tittade") are ignored, and listening resumes 0.5 s after the assistant stops talking, so it doesn't answer itself |
| **Hold to talk** | nothing listens in the background; hold 🎤 |

🎤 and typing work in every mode. Conversation mode answers everything said near the microphone, including a talking TV, so use it when the room is quiet.

## Wake word

Mode *Hey Luna* (the button above the conversation). Then just talk: "Hey Luna, put CNN on", or "Hey Luna" and, after the chime, the question. Pick your own word or phrase in Settings.

How `wb_wake.py` does it, all on this PC:

1. A level detector that adapts to the room splits the microphone into bursts of speech; silence costs nothing.
2. Each burst goes through Whisper *tiny* on the CPU, about 0.4 s for 2 s of speech, with the wake word as a hotword.
3. A fuzzy match that goes word by word finds the wake word. It accepts "Lona" and "Hej Luna" for "Hey Luna", and rejects "lunar" and "the lunar module, hey there". It's tuned with a table of cases, including English and Swedish greetings.
4. The command's **audio** goes to the conversation, which transcribes it with the better model and removes the wake word. Tiny is good enough to spot a word but not for Swedish sentences: it heard "sätt på CNN på tv:n" as "Sett på scenen på TVN".
5. While the assistant thinks and speaks, the listener pauses, so it doesn't hear itself. Speech from that time is thrown away.

**Tested** with spoken audio from Piper fed in real time with background noise: English and Swedish in one breath, the wake word followed by a short pause, speech without the wake word (ignored), "lunar eclipse" (ignored), and the wake word spoken over news-style talk. The self-test runs two of these cases every time.

**Limits:** it can't tell your voice from the TV's. Spoken over a talking TV, the wake word is found and the TV talk before it is removed, but TV talk right after your question can slip into it. Pause or mute the TV, or sit closer to the microphone than the TV is. Every word said near the microphone is transcribed locally, and the last thing heard is shown above the conversation; nothing is saved or sent anywhere.

## TV

`wb_tv.py` talks to Samsung Tizen TVs (2016 and later) on the local network: their REST API on port 8001 for finding the TV and its power state, Wake-on-LAN to turn it on, and the remote-control websocket on port 8002 for buttons and apps. Nothing about the TV is in the code: *Find TV* scans the local network and stores the TV's address and MAC in the settings.

- **On the TV, once:** turn on Settings → General → Network → Expert Settings → *Power On with Mobile*, or Wake-on-LAN does nothing. The first command shows an *Allow* question for "AI Workbench"; the pairing token is kept in `%APPDATA%\AI Workbench\tv-token`.
- **Voice:** when a TV is set up, the voice assistant gets four tools (`wb_tv_tools.py`): `tv_power`, `tv_watch` (a favourite, an app or a channel number), `tv_volume` and `tv_status`. "Put CNN on the TV", "turn the volume down two steps" and "Höj volymen på tv:n två steg" each picked the right tool in testing.
- **Limits:** the TV can't say what's on screen, only whether it's on. It answers only the app list it was built with; other apps can be opened by their app id (`sdb shell 0 applist` lists them in Developer Mode).

## Spotify

`wb_spotify.py` uses Spotify's Web API with an Authorization Code + PKCE sign-in, so only a Client ID is needed, never a client secret.

- **Once:** create an app at developer.spotify.com (Web API), add the redirect URI `http://127.0.0.1:8888/callback`, paste its Client ID in Settings → Spotify and press *Connect*. The browser asks you to allow access; the refresh token is kept in `%APPDATA%\AI Workbench\spotify-token.json`. *Disconnect* deletes it.
- **Voice:** when connected, the assistant gets `spotify_play` (a genre, mood, artist, album, song or playlist: it searches and plays the first hit), `spotify_control` (pause, resume, next, previous, shuffle), `spotify_volume` and `spotify_now_playing`. It plays on the active device, else the preferred device from Settings, else this PC; if no Spotify app is open it starts the one here.
- **Limits:** playback control needs Spotify Premium. Spotify's own editorial playlists may not show up in search for new developer apps, so "country" may get a user-made country playlist.

## Voices

The default voices are female: **Amy** (English, US) and **Alma** (Swedish). Settings → *Voice library…* lists every English and Swedish Piper voice, marked female or male, with a filter; *Listen* downloads a voice (about 60 MB) and plays a sample, and *Use this voice* picks it. Piper's catalog has no gender field, so `wb_voices.py` keeps a list of the single-speaker voices whose speaker is known.

All installed voices were checked by running a sample through Whisper; each was understood word for word (apart from "i dag" vs "idag").

## Updates at startup

When the program opens, it checks in the background (about 10 seconds, without blocking anything):

| Check | Needed (pre-ticked) | Optional |
|---|---|---|
| Ollama | not running; a model your settings use isn't downloaded | a newer build of a model (its manifest digest differs from Ollama's registry); a newer Ollama release (you install it) |
| Voices | a chosen voice isn't downloaded | |
| Python packages | missing or older than `requirements.txt` | a newer release on PyPI |
| The program | | new commits on GitHub (`git pull --ff-only`) |
| promptfoo | | not installed, or a newer version on npm |

Nothing is installed without your click. Models, voices and promptfoo install while the program runs. Python packages and program code are in use while it runs, so `apply_updates.py` applies them after the program closes, in a small window, and then starts it again. Its log is `%APPDATA%\AI Workbench\update.log`. *Not now* hides the optional updates shown until a newer version comes out. Turn the startup check off, or run it by hand, in Settings → Integrations → Updates.

## Run

After the setup in the main README:

```powershell
powershell -ExecutionPolicy Bypass -File app\install-shortcut.ps1   # Start menu; add -Desktop for a desktop icon
```

Then start **AI Workbench** from the Start menu, or run `.venv\Scripts\pythonw.exe app\main.py`.

A small loading window shows at once, with what is loading and for how long. Usually the main window follows in about 4 seconds; the first start after a restart of the PC can take a few minutes, while Windows reads the AI libraries from disk. Only one copy runs: starting AI Workbench again brings the open window (or the loading window) to the front. Each start writes `Started in N s` to the log.

## Where things are stored

| What | Where |
|---|---|
| Settings | `%APPDATA%\AI Workbench\settings.json` (plain JSON, no secrets) |
| Log (when started without a console) | `%APPDATA%\AI Workbench\workbench.log` |
| VS Code bridge token, and the built extension package | `%APPDATA%\AI Workbench\bridge-token`, `ai-workbench-<version>.vsix` |
| Which abilities are on, which panel is open | `abilities` and `panel_open` in settings.json |
| Conversations | `Documents\AI Workbench\Conversations\<date-time-id>.json`: title, times, archived, the turns shown and the assistant's messages; the one open last is `conversation_id` in settings.json |
| Document database, invoice inbox/output, research reports | `Documents\AI Workbench\` by default; changeable in Settings |
| Brain (notes, wiki, rules) | `Documents\AI Workbench\Brain` (`brain_dir` in settings.json) |

The Vikunja token is never saved: Settings stores the *name* of the environment variable that holds it (default `VIKUNJA_TOKEN`).

## Design notes

- **Settings → modules.** The project modules read module-level names (`rag.CHAT_MODEL`, `agent.MAX_ROUNDS`, …) at call time, so `Settings.apply()` just sets them. The CLI scripts keep working unchanged.
- **Starting in two steps.** `main.py` imports only light parts, shows the loading window and claims a named local socket (one per Windows user and settings file, so a demo copy with its own settings may run beside it; a second copy finds the socket, asks the first to come forward and quits). The plain-Python projects (`rag`, `voice`, `agent`, `invoice`, chromadb above all) then load on a background thread while the loading window keeps painting; the tabs and `wb_window.py` (the main window) load on the main thread after them. Runs with `--screenshot` skip the one-copy check.
- **Long work runs on a thread pool** (`wb_common.run_in_background`) and reports back through Qt signals. Invoices and voice turns each get a pool with a single thread: one model on a 12 GB GPU at a time.
- **Sound uses Windows' MME devices**, which resample for you; WASAPI refuses 16 kHz recording on a 48 kHz microphone.
- **Bugs the self-test found:** workers could be garbage-collected before their results reached the window (now kept alive until done), and two threads opening the ChromaDB folder at once crashed (one client per folder, created under a lock). After a Swedish question, a typed English message got a Swedish reply; the detected language is now sent with every turn.

## Self-test

```powershell
.venv\Scripts\python.exe app\selftest.py            # ~4 min, includes a web search
.venv\Scripts\python.exe app\selftest.py --skip-research
```

It drives the real tabs (no window) with made-up data in a temp folder and its own settings file: settings save/load, model and device lists, adding documents and a cited answer, invoices to CSV and review, a spoken Swedish question, a typed English message, speech synthesis, a research report, and the invoice test suite. Last runs: 12/12 with `--skip-research`, and the research step passed in the full run before that.
