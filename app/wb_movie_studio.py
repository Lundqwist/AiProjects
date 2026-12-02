"""The movie studio: the agents that turn a request in the conversation into a movie with sound.

  Producer    reads the request (only what was said in THIS conversation for this movie), works out what
              the user wants, and asks up to three questions when something important is unclear. It also
              decides what has to be looked up.
  Researcher  searches the web (DuckDuckGo, no key) for the things the request names (a game, a book, a
              creature, a real place or time) and writes short notes on how they look, sound and behave.
  Writer      wb_movie.screenplay: scenes, characters with looks and voices, narration, dialogue, and
              what is heard in every scene.
  Sound       wb_sound: a voice per character, sound effects per scene, music under it all, mixed.
  Crew        wb_movie.make_movie paints, animates, voices, scores and cuts it, in the background.

Every movie starts clean. Nothing from other conversations, earlier movies or the brain is used, unless
the user asks for it in so many words ("a sequel to the last movie", "same characters as before",
"remember…"): then the last movie's screenplay is handed to the producer and the writer.

The state of a movie being planned is kept with the conversation (Conversation.movie), so questions and
answers can go back and forth, and a movie planned in one conversation never shows up in another.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

import wb_ai
import wb_create
import wb_movie
from wb_settings import Settings

MAX_ROUNDS = 2              # rounds of questions before the studio makes the movie anyway
MAX_QUESTIONS = 3
MAX_QUERIES = 3
PAGES_PER_QUERY = 2
PAGE_CHARS = 3500
NOTES_WORDS = 160

MAKE_RE = re.compile(
    r"\b(make|create|produce|film|shoot|generate|render|animate|build|do|write and film|"
    r"gör|göra|skapa|filma|producera|spela in)\b[^.?!]{0,60}?\b(movie|film|short film|video|animation|cartoon|"
    r"trailer|kortfilm|filmen|filmer|animering|tecknad)\b|"
    r"\b(movie|film|short film|kortfilm)\s+(about|of|where|with|om|där|med)\b", re.I)
NOT_MAKE_RE = re.compile(r"\b(watch|recommend|suggest a|good movies?|best movies?|which movies?|what movies?|"
                         r"titta på|tips på|bästa filmen?|vilken film)\b", re.I)
CANCEL_RE = re.compile(r"^\s*(cancel|never ?mind|forget (it|the movie)|stop the movie|no movie|don'?t make it|"
                       r"avbryt|strunta i det|glöm det|ingen film)\b", re.I)
GO_RE = re.compile(r"\b(just make it|go ahead|start( it)?( now)?|do it|you decide|your choice|surprise me|"
                   r"up to you|no more questions|make it now|that'?s (all|it)|looks good|sounds good|"
                   r"kör|sätt igång|gör den|bestäm själv|du bestämmer|överraska mig|inga fler frågor|låter bra)\b", re.I)
SEQUEL_RE = re.compile(r"\b(sequel|continu\w*|part (2|two|ii|3|three)|same characters?|same story|"
                       r"(the |my )?(last|previous|earlier) (movie|film)|like (the )?last time|as before|remember|"
                       r"uppföljare|fortsättning\w*|fortsätt\w*|del (2|två)|samma (karaktärer|figurer|historia)|"
                       r"förra filmen|som förra gången|kom ihåg)\b", re.I)
SHORT_RE = re.compile(r"\b(short|brief|quick|tiny|little film|kort\w*|snabb)\b", re.I)
LONG_RE = re.compile(r"\b(long|longer|epic|feature|lång\w*|längre)\b", re.I)
WORLD_RE = re.compile(r"\b(game|book|novel|film series|tv series|series|show|anime|manga|comic|world of|universe|lore|"
                      r"spel|bok|roman|serie|tecknad serie)\b", re.I)
SKIP_RESEARCH_RE = re.compile(r"\b(don'?t|do not|no need to|without) (search|look\w* up|google|research)\w*|"
                              r"\b(sök inte|utan att söka)\b", re.I)

PRODUCER = """You are the producer at a small film studio. The studio makes short films WITH SOUND: moving
pictures, a narrator, the characters' own voices, sound effects and music. Read the user's request (and
any answers they gave to earlier questions) and reply with JSON only:
{"summary": "<English, 1-3 sentences: the film as you understand it, keeping every detail the user gave>",
 "research": ["<web search queries for things the request NAMES that the crew must see or hear right: a game,
   book, film, show, character, creature or race from a world, a real place, a historic time, an art style.
   At most 3, a few words each. [] when nothing specific is named: ordinary things (a forest, a dog, a
   city, a robot) need no research>"],
 "clear": <true when you know enough to make a film the user will like>,
 "questions": ["<at most 3 short, friendly questions about what is missing or ambiguous AND would change
   the film a lot; [] when clear>"],
 "language": "<English or Swedish: the language of the narration and dialogue; the language the user
   writes in, unless they ask for another>",
 "scenes": <4, 6 or 10: 4 unless they ask for a longer film>,
 "style": "<the look: one of STYLES, or the user's own words for it>",
 "narrator": <false only if they want no narrator, or a silent film>,
 "dialogue": <true when the characters should talk; true by default if there are characters>,
 "effects": <false only if they want no sound effects>,
 "music": "<English: the music they want, '' to let the writer choose, 'none' for no music>"}
Rules for questions:
- Never ask about something the request or the answers already say, and never ask twice.
- Never ask about technical things (resolution, files, models, which voice engine).
- Good questions: who the main character is and what they look like, what happens and how it ends, the
  mood (funny, scary, sad, epic), the world or time, what should be heard (who talks, what music).
- A request that only names a subject ("a movie about a forest", "a film about a cat") is NOT clear: ask who
  or what it follows, what happens, and the mood.
- A request that says who or what the film is about and what happens or what mood it has is clear enough.
- If the user says to go ahead, or that you may decide, it is clear: decide the rest yourself."""

RESEARCHER = """You are the researcher at a film studio. From the web pages below, write notes for the crew
making a short film. The film: {summary}
Only about "{query}": how it looks (shapes, colours, clothes, skin, armour, creatures), the places and time,
what it sounds like, its mood, and facts the story needs. Plain English bullet points, at most {words} words.
Use only what the pages say; if the pages are about something else, reply with the single word NONE."""


@dataclass
class Reply:
    text: str                      # what the assistant says in the conversation
    state: dict | None             # the movie still being planned (None: nothing pending)
    started: bool = False
    info: str = ""
    steps: list = field(default_factory=list)


# ---- what the user said ------------------------------------------------------------------------

def is_movie_request(text: str) -> bool:
    return bool(MAKE_RE.search(text)) and not NOT_MAKE_RE.search(text)


def folder_in(text: str) -> tuple[str, str]:
    """A folder or drive named for the movie (wb_create.folder_in)."""
    return wb_create.folder_in(text, "movie")


def wants_sequel(text: str) -> bool:
    return bool(SEQUEL_RE.search(text))


def _json(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("not JSON")
    return json.loads(text[start:end + 1])


def request_text(state: dict) -> str:
    """The user's own words for this movie: the request, then each question round with its answer."""
    parts = [f"Request: {state['request']}"]
    for q in state.get("rounds", []):
        if q.get("answer"):
            asked = " / ".join(q.get("questions", []))
            parts.append(f"The studio asked: {asked}\nThe user answered: {q['answer']}")
    if state.get("sequel"):
        parts.append(f"The user asked to build on their earlier movie:\n{state['sequel']}")
    return "\n\n".join(parts)


# ---- the earlier movie, only when asked for -----------------------------------------------------

def last_movie(s: Settings) -> str:
    """A short description of the newest movie (title, characters and what happened) for a sequel."""
    folder = Path(s.creations_dir) / "Movies"
    recs = sorted(folder.glob("*.mp4.json"), key=lambda p: p.stat().st_mtime, reverse=True) if folder.exists() else []
    for rec in recs:
        try:
            d = json.loads(rec.read_text(encoding="utf-8")).get("details", {})
        except (OSError, ValueError):
            continue
        chars = "; ".join(f"{c.get('name')}: {c.get('looks')}" for c in d.get("characters", []) if isinstance(c, dict))
        story = " ".join(f"({i}) {sc.get('narration') or sc.get('picture', '')}"
                         for i, sc in enumerate(d.get("scenes", []), 1))
        return (f"Title: {d.get('title', rec.stem)}\nStyle: {d.get('style', '')}\nSetting: {d.get('setting', '')}\n"
                f"Characters: {chars}\nWhat happened: {story}")[:2500]
    return ""


# ---- the agents ---------------------------------------------------------------------------------

def produce(s: Settings, state: dict, notes: str = "", previous: dict | None = None) -> tuple[dict, wb_ai.Answer]:
    """The producer's brief as a dict (see PRODUCER). If it can't write one, its previous brief stands, or,
    with none, a brief that asks the user to say more (never a silent "clear, start filming")."""
    system = PRODUCER.replace("STYLES", ", ".join(wb_movie.STYLES))
    user = request_text(state) + (f"\n\nWhat the researcher found on the web:\n{notes}" if notes else "")
    last = ""
    for _ in range(2):
        a = wb_ai.ask(s, [{"role": "system", "content": system},
                          {"role": "user", "content": user + (f"\n\n(Your last reply was not JSON: {last}. "
                                                              "Reply with the JSON only.)" if last else "")}],
                      task="chat", expert="writing", big=False, temperature=0.3, max_tokens=1500)
        try:
            brief = _json(a.text)
            break
        except (ValueError, TypeError) as e:
            last = str(e)
    else:
        brief = dict(previous) if previous else {
            "summary": state["request"], "research": [], "clear": False,
            "questions": ["Who or what should the film follow, and what happens to them?",
                          "What mood should it have: funny, scary, sad, exciting or calm?"]}
    brief["questions"] = [str(q).strip() for q in brief.get("questions") or [] if str(q).strip()][:MAX_QUESTIONS]
    brief["research"] = [str(q).strip() for q in brief.get("research") or [] if str(q).strip()][:MAX_QUERIES]
    brief["clear"] = bool(brief.get("clear", not brief["questions"])) or not brief["questions"]
    brief["music"] = str(brief.get("music") or "").strip().strip("'\"“”‘’ ").strip()
    try:
        brief["scenes"] = min((4, 6, 10), key=lambda n: abs(n - int(brief.get("scenes") or 4)))
    except (TypeError, ValueError):
        brief["scenes"] = 4
    words = request_text(state)
    if SHORT_RE.search(words) and not LONG_RE.search(words):  # "a short film", "en kort film": 4 scenes
        brief["scenes"] = 4
    if str(brief.get("language", "")).lower().startswith(("sv", "swe")):
        brief["language"] = "Swedish"
    else:
        brief["language"] = "English"
    return brief, a


def named_things(text: str) -> set[str]:
    """Words the user wrote with a capital letter inside a sentence (Forsaken, Undercity, Gandalf, Paris):
    the names worth looking up. Ordinary things (a forest, a cat) are not."""
    names = set()
    for sentence in re.split(r"(?<=[.!?:\n])\s+", text):
        words = re.findall(r"[\wåäöÅÄÖ'-]+", sentence)
        for w in words[1:]:
            if w[:1].isupper() and w.lower() not in ("i", "i'm", "i'd", "jag"):
                names.add(w.lower())
    return names


def worth_looking_up(queries: list[str], request: str) -> list[str]:
    """Only queries about something the request names: a capitalised name, or a game, book or show it
    mentions. The local producer also asked for "forest ecology" and "cardboard box", which only cost time."""
    names = named_things(request)
    world = bool(WORLD_RE.search(request))
    asked = {w.lower() for w in re.findall(r"[\wåäöÅÄÖ'-]+", request) if len(w) > 3}
    keep = []
    for q in queries:
        words = {w.lower() for w in re.findall(r"[\wåäöÅÄÖ'-]+", q)}
        if words & names or (world and words & asked):
            keep.append(q)
    return keep


def _search(query: str, n: int) -> list[dict]:
    from ddgs import DDGS
    return [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")}
            for r in (DDGS(timeout=10).text(query, max_results=n + 3) or []) if r.get("href")]


def _page(url: str) -> str:
    import trafilatura
    html = trafilatura.fetch_url(url)
    return (trafilatura.extract(html, include_comments=False) or "")[:PAGE_CHARS] if html else ""


def research(s: Settings, queries: list[str], summary: str, emit=lambda m: None) -> tuple[str, list[str]]:
    """(notes for the crew, the web pages they came from). Searching may fail (offline): then no notes."""
    notes, sources = [], []
    for q in queries[:MAX_QUERIES]:
        emit(f"Looking up “{q}” on the web…")
        try:
            hits = _search(q, PAGES_PER_QUERY)
        except Exception as e:  # noqa: BLE001 - no internet, rate limited: the film is made without
            notes.append(f"(the search for {q} failed: {type(e).__name__})")
            continue
        pages = []
        for h in hits:
            if len(pages) >= PAGES_PER_QUERY:
                break
            try:
                text = _page(h["url"])
            except Exception:  # noqa: BLE001
                text = ""
            if len(text) > 300:
                pages.append((h["url"], text))
        if not pages:  # the snippets are better than nothing
            pages = [(h["url"], h["snippet"]) for h in hits[:3] if h["snippet"]]
        if not pages:
            continue
        emit(f"Reading about “{q}”…")
        body = "\n\n".join(f"Page {i} ({u}):\n{t}" for i, (u, t) in enumerate(pages, 1))
        a = wb_ai.ask(s, [{"role": "system", "content": RESEARCHER.format(summary=summary, query=q, words=NOTES_WORDS)},
                          {"role": "user", "content": body}],
                      task="chat", expert="writing", big=False, temperature=0.2, max_tokens=800)
        text = re.sub(r"<think>.*?</think>", "", a.text or "", flags=re.S).strip()
        if text and text.upper() != "NONE":
            notes.append(f"About {q}:\n{text}")
            sources += [u for u, _ in pages if u not in sources]
    return "\n\n".join(notes), sources


def research_for(s: Settings, idea: str, emit=lambda m: None) -> tuple[str, list[str]]:
    """For the Create tab: the producer picks what to look up from the idea, the researcher looks it up."""
    emit("Working out what to look up…")
    brief, _ = produce(s, {"request": idea, "rounds": []})
    if not brief["research"]:
        return "", []
    return research(s, brief["research"], brief.get("summary") or idea, emit)


# ---- one turn of the conversation ---------------------------------------------------------------

def _settings_line(brief: dict) -> str:
    sound = [w for w, on in (("a narrator", brief.get("narrator", True)), ("the characters' voices",
                             brief.get("dialogue", True)), ("sound effects", brief.get("effects", True)),
                             ("music", str(brief.get("music", "")).lower() != "none")) if on]
    return (f"{brief['scenes']} scenes, {brief.get('style') or wb_movie.STYLES[0]}, in {brief['language']}, with "
            + (", ".join(sound[:-1]) + " and " + sound[-1] if len(sound) > 1 else sound[0] if sound else "no sound"))


# Measured on the RTX 3080 Ti for a scene of about 7-8 s, painting and sound included: LTX 2B ~35 s per 5 s clip;
# Wan 2.2 in fp8 5.4 min per 5 s clip (a scene is usually two clips)
MINUTES_PER_SCENE = {"ltx": 1.5, "wan": 11.0, "ltx2": 5.0}   # LTX-2: 1.8 min per 5 s clip + ~3 min loading


def _minutes(brief: dict, engine: str = "ltx") -> int:
    return max(3, round(brief["scenes"] * MINUTES_PER_SCENE.get(engine, 2.0) + 2))


def turn(s: Settings, state: dict | None, said: str, spoken: bool = False, origin: str = "",
         emit=lambda m: None) -> Reply:
    """Handle one message about a movie. state: the movie being planned in this conversation, or None
    for a new request. Starts the movie in the background when it is clear enough."""
    steps = []
    if state and CANCEL_RE.search(said):
        return Reply("OK, I won't make that movie.", None, info="the movie studio · cancelled")
    named, rest = folder_in(said)
    folder, folder_problem = "", ""
    if named:  # "save it in D:\Movies": checked now, so a wrong drive is found before filming, not after
        p, why = wb_create.check_folder(named)
        folder, folder_problem = (str(p), "") if p else ("", f"I can't save movies in {named}: {why}")
        said = rest or said
    if not state:
        state = {"request": said, "rounds": [], "started_at": time.strftime("%Y-%m-%d %H:%M")}
        if wants_sequel(said):
            earlier = last_movie(s)
            if earlier:
                state["sequel"] = earlier
                steps.append(("movie_sequel", {}))
    else:
        if state.get("rounds") and not state["rounds"][-1].get("answer"):
            state["rounds"][-1]["answer"] = said
        else:
            state.setdefault("extra", []).append(said)
            state["request"] += "\n" + said
    if folder:
        state["folder"] = folder
    if folder_problem:
        return Reply(f"{folder_problem}. Which folder or drive should I use instead? (Or say go ahead for "
                     f"{state.get('folder') or wb_create.folder(s, 'movie')}.)", state,
                     info="the movie studio · where to save")
    go = bool(GO_RE.search(said))
    asked_rounds = len(state.get("rounds", []))
    save_in = state.get("folder") or str(wb_create.folder(s, "movie"))

    emit("The producer is reading your request…")
    brief, a = produce(s, state, state.get("notes", ""))
    brief["research"] = worth_looking_up(brief["research"], request_text(state))
    if (s.movie_research and brief["research"] and not state.get("researched")
            and not SKIP_RESEARCH_RE.search(request_text(state))):
        notes, sources = research(s, brief["research"], brief.get("summary", ""), emit)
        state.update(notes=notes, sources=sources, researched=brief["research"])
        steps.append(("movie_research", {"queries": brief["research"], "pages": len(sources)}))
        if notes:  # the producer reads the notes: some questions may be answered by them now
            emit("The producer is reading the research…")
            brief, a = produce(s, state, notes, previous=brief)

    ask = (s.movie_questions and not go and not brief["clear"] and brief["questions"]
           and asked_rounds < MAX_ROUNDS)
    who = f"the movie studio (producer: {a.by} {a.where})"
    if ask:
        state.setdefault("rounds", []).append({"questions": brief["questions"]})
        state["brief"] = brief
        looked = (f" I looked up {', '.join(state['researched'])} on the web first." if state.get("sources") else "")
        if spoken:
            text = (f"Before I make it, {'a question' if len(brief['questions']) == 1 else 'a few questions'}: "
                    + " ".join(brief["questions"]) + " Or say go ahead, and I'll decide.")
        else:
            text = (f"I'd like to get this right before I start filming.{looked}\n\n"
                    + "\n".join(f"{i}. {q}" for i, q in enumerate(brief["questions"], 1))
                    + "\n\nAnswer what you like, or say **go ahead** and I'll decide the rest."
                    + f"\n\n📁 It will be saved in `{save_in}`. To put it somewhere else, name the folder or drive "
                    "(for example “save it in D:\\Movies” or “on the E drive”).")
        steps.append(("movie_questions", {"questions": brief["questions"]}))
        return Reply(text, state, info=f"{who} · questions, round {asked_rounds + 1} of {MAX_ROUNDS}",
                     steps=steps)

    import wb_video
    moving, why = wb_video.ready(s=s)
    if not moving:  # a movie is animated; still pictures with voices over them are not made instead
        return Reply(f"I can't animate the scenes right now, so I haven't started the movie: {why}. "
                     "The plan is kept: say go ahead once that's fixed.", state, info=f"{who} · not started")
    start(s, state, brief, origin)
    eng = wb_video.engine_of(s)
    looked = (f" I looked up {', '.join(state['researched'])} on the web for the details." if state.get("sources")
              else "")
    sequel = " It builds on your last movie, as you asked." if state.get("sequel") else ""
    minutes = _minutes(brief, eng.key)
    if spoken:
        text = f"Making it now: {_settings_line(brief)}. It takes about {minutes} minutes and opens by itself."
    else:
        text = (f"🎬 **Filming now.** {brief.get('summary', '').strip()}{sequel}\n\n{_settings_line(brief)}, "
                f"animated by {eng.model}.{looked} It takes about {minutes} minutes and opens by itself when it's "
                f"ready.\n\n📁 Saving it in `{save_in}`.")
    steps.append(("movie_start", {"scenes": brief["scenes"]}))
    return Reply(text, None, started=True, info=f"{who} · filming in the background", steps=steps)


_handed: dict[str, dict] = {}  # conversation id -> a plan the chat model's make_movie tool left with questions


def hand_over(conversation_id: str, state: dict) -> None:
    _handed[conversation_id or ""] = state


def take_handed(conversation_id: str) -> dict | None:
    return _handed.pop(conversation_id or "", None)


def start(s: Settings, state: dict, brief: dict, origin: str = "") -> None:
    """Make the movie in the background; when it is done the conversation it was asked in hears of it."""
    idea = request_text(state)
    if brief.get("summary"):
        idea += f"\n\nThe producer's summary: {brief['summary']}"
    style = str(brief.get("style") or "").strip() or wb_movie.STYLES[0]
    length = next((k for k, v in wb_movie.LENGTHS.items() if v == brief["scenes"]), "Short (4 scenes)")
    music = str(brief.get("music", "")).strip()
    if music and music.lower() != "none":
        idea += f"\nMusic wanted: {music}"
    wb_create._in_background("movie", lambda: wb_movie.make_movie(
        s, idea, length, style, brief["language"], subtitles=True, music=music.lower() != "none",
        narration=bool(brief.get("narrator", True)), dialogue=bool(brief.get("dialogue", True)) and s.movie_dialogue,
        effects=bool(brief.get("effects", True)) and s.movie_effects, web_notes=state.get("notes", ""),
        sources=state.get("sources", []), out_dir=state.get("folder") or None), origin=origin)
