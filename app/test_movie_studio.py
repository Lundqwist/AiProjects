"""Tests for the movie studio (wb_movie_studio.py), its sound (wb_sound.py), the screenplay text with dialogue
and sounds (wb_movie.py), and conversations staying apart (wb_notify origins, the brain only when asked).

Run: .venv\\Scripts\\python.exe app\\test_movie_studio.py     (fake models and web: no Ollama, no network, no GPU;
     the Piper voices in 02-voice\\voices are used to check pitched voices keep their length)
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wb_ai  # noqa: E402
import wb_brain  # noqa: E402
import wb_conversations  # noqa: E402
import wb_create  # noqa: E402
import wb_movie  # noqa: E402
import wb_movie_studio as studio  # noqa: E402
import wb_notify  # noqa: E402
import wb_sound  # noqa: E402
from wb_settings import Settings  # noqa: E402

failures: list[str] = []
TMP = Path(tempfile.mkdtemp(prefix="wb-movie-test-"))


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(f"{name}: {detail}")


s = Settings()
s.creations_dir = str(TMP / "Creations")
s.conversations_dir = str(TMP / "Conversations")
s.brain_dir = str(TMP / "Brain")

# ---- recognising a movie request ----------------------------------------------------------------
for text in ("Make a movie about a fox who learns to fly", "create a short film where a robot paints",
             "Can you make me an animated film of my cat", "gör en film om en drake", "A movie about a lonely whale",
             "skapa en kortfilm med en katt"):
    check(f"a movie request: {text}", studio.is_movie_request(text))
for text in ("What movie should I watch tonight?", "recommend a good movie", "put CNN on the TV",
             "make an image of a fox", "which movies won an Oscar in 2020"):
    check(f"not a movie request: {text}", not studio.is_movie_request(text))
check("a sequel is only when asked", studio.wants_sequel("make a sequel to the last movie")
      and studio.wants_sequel("same characters as before, new adventure")
      and not studio.wants_sequel("make a movie about a dragon"))

# ---- the producer, researcher and the questions (fake models and web) -----------------------------
asked: list[list[dict]] = []
replies: list[str] = []


def fake_ask(_s, messages, **kw):
    asked.append(messages)
    text = replies.pop(0) if replies else "{}"
    return wb_ai.Answer(text=text, by="Writing expert (fake)", where="on this PC")


wb_ai.ask = fake_ask
started: list[tuple] = []
studio.start = lambda s_, state, brief, origin="": started.append((state, brief, origin))
studio._search = lambda q, n: [{"title": "Undead", "url": f"https://example.org/{q.replace(' ', '-')}",
                                "snippet": "Forsaken undead have grey skin and glowing yellow eyes."}]
studio._page = lambda url: "The Forsaken are undead with grey rotting skin, glowing eyes and tattered robes. " * 8
import wb_video  # noqa: E402

video_ok = [True]
wb_video.ready = lambda *a, **k: (video_ok[0], "test model" if video_ok[0] else "LTX-Video is not installed")


def brief(**kw):
    d = {"summary": "An undead priest walks through a dead forest.", "research": [], "clear": True, "questions": [],
         "language": "English", "scenes": 4, "style": "Cinematic film still", "narrator": True, "dialogue": True,
         "effects": True, "music": ""}
    d.update(kw)
    return json.dumps(d)


# 1. unclear: questions first, nothing started
replies[:] = [brief(clear=False, questions=["Who is the main character?", "Should it be funny or scary?"])]
r = studio.turn(s, None, "make a movie about a forest", origin="conv-A")
check("an unclear request gets questions", not r.started and r.state and "main character" in r.text, r.text)
check("questions don't start the movie", not started)
check("the plan keeps the user's own words", r.state["request"] == "make a movie about a forest")

# 2. the answer: the producer sees request and answer, and the movie starts
replies[:] = [brief()]
r2 = studio.turn(s, r.state, "An old undead priest, and it should be scary", origin="conv-A")
check("after the answers it starts", r2.started and r2.state is None and len(started) == 1, r2.text)
sent = asked[-1][1]["content"]
check("the producer gets the request and the answer", "make a movie about a forest" in sent
      and "undead priest" in sent and "Who is the main character?" in sent, sent)
check("the movie is started for the conversation it was asked in", started[-1][2] == "conv-A")

# 3. "go ahead" never asks again
started.clear()
replies[:] = [brief(clear=False, questions=["What colour is the dragon?"])]
r = studio.turn(s, None, "make a movie about a dragon, you decide the rest, just make it")
check("'just make it' skips the questions", r.started and started, r.text)

# 4. at most MAX_ROUNDS rounds of questions
started.clear()
state = None
for i in range(studio.MAX_ROUNDS + 1):
    replies[:] = [brief(clear=False, questions=[f"Question {i}?"])]
    r = studio.turn(s, state, "make a film about a cloud" if state is None else f"answer {i}")
    state = r.state
check(f"after {studio.MAX_ROUNDS} rounds of questions it films anyway", r.started and len(started) == 1)

# 5. research: named things are looked up, the notes reach the producer and the movie
started.clear()
replies[:] = [brief(research=["World of Warcraft Forsaken"]), "- grey rotting skin\n- glowing yellow eyes", brief()]
r = studio.turn(s, None, "make a movie about my Forsaken priest from World of Warcraft")
st = started[-1][0] if started else {}
check("named things are looked up on the web", st.get("researched") == ["World of Warcraft Forsaken"]
      and st.get("sources") and "glowing yellow eyes" in st.get("notes", ""), str(st)[:300])
check("the producer reads the research before deciding", "glowing yellow eyes" in asked[-1][1]["content"])
s.movie_research = False
started.clear()
replies[:] = [brief(research=["something"])]
studio.turn(s, None, "make a movie about a lighthouse")
check("research can be switched off", not started[-1][0].get("researched"))
s.movie_research = True

check("ordinary things are not looked up", studio.worth_looking_up(["forest ecology", "wolf behavior"],
      "make a movie about a lonely wolf in a forest") == [])
check("named things are", studio.worth_looking_up(["Forsaken undead", "cardboard box"],
      "a movie about my Forsaken priest in the Undercity") == ["Forsaken undead"])
check("a game the request names is", studio.worth_looking_up(["minecraft creeper"],
      "a film about a creeper from the game minecraft") == ["minecraft creeper"])
started.clear()
replies[:] = [brief(scenes=6, music="''")]
studio.turn(s, None, "gör en kort film om en katt, kör")
check("a short film has 4 scenes", started[-1][1]["scenes"] == 4, str(started[-1][1]["scenes"]))
check("an empty music wish stays empty", started[-1][1]["music"] == "", repr(started[-1][1]["music"]))

# where the movie is saved
check("a folder in the request is found and taken out of it",
      studio.folder_in(r"make a movie about a fox and save it in D:\My Movies please")
      == (r"D:\My Movies", "make a movie about a fox and"), str(studio.folder_in(r"make a movie about a fox and save it in D:\My Movies please")))
check("'on the E drive' means E:\\Movies", studio.folder_in("a film about a cat, put it on the E drive")[0] == r"E:\Movies")
check("no folder named, nothing found", studio.folder_in("a film about a cat")[0] == "")
target = TMP / "Elsewhere" / "Films"
started.clear()
replies[:] = [brief()]
r = studio.turn(s, None, f"make a movie about a fox, go ahead, save it in {target}")
check("the movie is filmed into the folder asked for", started and started[-1][0].get("folder") == str(target.resolve())
      and str(target.resolve()) in r.text and target.is_dir(), r.text)
check("the folder isn't part of the story", started and "Elsewhere" not in started[-1][0]["request"],
      started[-1][0]["request"] if started else "")
started.clear()
r = studio.turn(s, None, r"make a movie about a fox, save it in Q:\NoSuchDriveHopefully\Films")
missing_q = not Path("Q:\\").exists()
check("a folder on a missing drive is questioned before filming", not missing_q or (not started and r.state
      and "can't save" in r.text.lower()), r.text)
s.movies_dir = str(TMP / "MyMovies")
check("the Create folder setting moves new movies", wb_create.folder(s, "movie") == TMP / "MyMovies"
      and (Path(s.creations_dir) / "Movies") in wb_create.folders(s, "movie"))
s.movies_dir = ""

# no video model: no movie of still pictures, and the plan is kept
video_ok[0] = False
started.clear()
replies[:] = [brief()]
r = studio.turn(s, None, "make a movie about a fox, go ahead")
check("without the video model nothing is filmed", not started and not r.started and r.state
      and "can't animate" in r.text, r.text)
try:
    wb_movie.make_movie(s, "a fox", play={"title": "x", "scenes": [{"picture": "a fox"}]})
    check("make_movie refuses to make stills instead of a movie", False)
except RuntimeError as e:
    check("make_movie refuses to make stills instead of a movie", "no movie was made" in str(e), str(e))
video_ok[0] = True

# 6. a cancel ends the plan
r = studio.turn(s, {"request": "make a movie", "rounds": [{"questions": ["Who?"]}]}, "never mind")
check("'never mind' drops the plan", r.state is None and not r.started)

# 7. no spillover: a new movie never sees the last one unless asked
movies = Path(s.creations_dir) / "Movies"
movies.mkdir(parents=True, exist_ok=True)
(movies / "x.mp4.json").write_text(json.dumps({"details": {
    "title": "The Blue Woman", "characters": [{"name": "Azura", "looks": "voluptuous blue woman"}],
    "scenes": [{"narration": "Azura smiles."}]}}), encoding="utf-8")
started.clear()
replies[:] = [brief()]
studio.turn(s, None, "make a movie about a triceratops")
check("a new movie gets nothing from the last one", "Blue Woman" not in asked[-1][1]["content"]
      and "sequel" not in started[-1][0])
replies[:] = [brief()]
studio.turn(s, None, "make a sequel to the last movie, Azura goes to the sea")
check("a sequel gets the last movie when asked", "The Blue Woman" in asked[-1][1]["content"]
      and "voluptuous blue woman" in started[-1][0].get("sequel", ""))

# ---- the screenplay text with dialogue and sounds -------------------------------------------------
play = {"title": "Night Walk", "silent": False, "setting": "a dead forest", "look": "cold blue light", "music": "",
        "characters": [{"name": "Morwen", "looks": "undead woman, grey skin", "voice": "old woman"},
                       {"name": "Grak", "looks": "orc warrior, green skin, axe"}],
        "scenes": [{"who": ["Morwen", "Grak"], "picture": "Morwen meets Grak by a fire", "motion": "flames flicker",
                    "narration": "Night falls.", "sounds": "crackling fire, wind in dead trees, a distant owl",
                    "lines": [{"who": "Grak", "line": "You walk alone, priest?"},
                              {"who": "Morwen", "line": "Never alone. The dead walk with me."}]}]}
text = wb_movie.play_to_text(play)
back = wb_movie.text_to_play(text)
check("the screenplay text keeps dialogue", back["scenes"][0]["lines"] == play["scenes"][0]["lines"], text)
vp = wb_movie.video_prompt({**play, "scenes": [{**play["scenes"][0],
                                                "motion": "Grak sits down by the fire, slow camera push in"}]},
                           {**play["scenes"][0], "motion": "Grak sits down by the fire, slow camera push in"},
                           "Cinematic film still")
check("the video prompt asks for the characters to move, not the camera",
      "sits down" in vp and "push in" not in vp and "static camera" in vp and "film still" not in vp, vp)
check("speakers' lips move in a scene with dialogue", "lips moving" in vp and "orc warrior" in vp, vp)
pair = {"characters": [{"name": "Silas", "looks": "Human, old man, white hair, spectacles"},
                       {"name": "Elara", "looks": "Human, young girl, freckled face, long braided hair"}],
        "scenes": [{"who": ["Silas", "Elara"], "picture": "Silas and Elara sit by the fire"},
                   {"who": [], "picture": "a lighthouse in a storm"}]}
pp = wb_movie.picture_prompt(pair, pair["scenes"][0], "Cinematic film still")
check("every character in a scene is painted, not just the first", "young girl, freckled face" in pp
      and "the old man and the young girl" in pp and "Human" not in pp, pp)
pp = wb_movie.picture_prompt(pair, pair["scenes"][1], "Cinematic film still")
check("a scene with nobody in it gets no character", "old man" not in pp and "girl" not in pp, pp)
check("the screenplay text keeps the sounds", back["scenes"][0]["sounds"] == play["scenes"][0]["sounds"])
check("the screenplay text keeps a character's voice", back["characters"][0].get("voice") == "old woman")
edited = text.replace("Line: Grak | You walk alone, priest?",
                      "Line: Grak | You walk alone,\nlittle priest?")
check("a line can go over two lines", wb_movie.text_to_play(edited)["scenes"][0]["lines"][0]["line"]
      == "You walk alone, little priest?")
try:
    wb_movie.text_to_play(text.replace("Line: Grak | ", "Line: Grak "))
    check("a line without | is refused", False)
except ValueError:
    check("a line without | is refused", True)
check("music and voices are left out of a scene's sounds",
      wb_movie._effects_only("Village ambience, nervous villager chatter, a faint hiss, comedic music sting")
      == "Village ambience, a faint hiss")
check("Markdown is taken out of a line", wb_movie._clean_lines([{"who": "Bo", "line": "What is *that*?"}])
      == [{"who": "Bo", "line": "What is that?"}])
check("lines given to the narrator are dropped",
      wb_movie._clean_lines([{"who": "Narrator", "line": "x"}, {"who": "Grak", "line": ""},
                             {"who": "Grak", "line": "Hm."}]) == [{"who": "Grak", "line": "Hm."}])

# ---- casting the voices -----------------------------------------------------------------------
s.voices_dir = str(Path(__file__).resolve().parent.parent / "02-voice" / "voices")
cast = wb_sound.cast(s, play, "English")
check("every speaker gets a voice", set(cast) == {"Grak", "Morwen"}, str(cast))
installed = wb_sound.installed_voices(s, "English")
has_male = any(wb_sound.wb_voices.gender(v) == "male" for v in installed)
if installed:
    check("the orc gets a deep voice" if not has_male else "the orc gets a male voice",
          cast["Grak"][1] < 1 or wb_sound.wb_voices.gender(cast["Grak"][0]) == "male", str(cast["Grak"]))
    check("characters don't use the narrator's voice when there are others",
          all(v != s.voice_en for v, _, _ in cast.values()) or len(installed) < 2, str(cast))
    voice = wb_sound.load_voice(s, installed[0])
    normal = wb_sound.speak(voice, "The dead walk with me tonight.")
    deep = wb_sound.speak(voice, "The dead walk with me tonight.", pitch=0.8)
    check("a pitched voice keeps its length", abs(len(deep) - len(normal)) / len(normal) < 0.25,
          f"{len(deep)} vs {len(normal)}")
check("voice kinds are read from looks", wb_sound.kind_of("an old man with a beard") == "old man"
      and wb_sound.kind_of("a little girl") == "girl" and wb_sound.kind_of("she is a queen") == "female")

import numpy as np  # noqa: E402

bed = np.ones(1000, dtype="float32")
fitted = wb_sound.fit(bed, 44100 * 3)
check("a short sound is looped to the scene's length", len(fitted) == 44100 * 3 and fitted[44100] > 0.5)
check("the sound effects model is reported when missing", isinstance(wb_sound.installed()[0], bool))

# ---- conversations stay apart -----------------------------------------------------------------
got: list[tuple] = []
wb_notify.subscribe(lambda text, path, origin="": got.append((text, origin)))
old: list[tuple] = []
wb_notify.subscribe(lambda text, path: old.append(text))
wb_notify.set_origin("conv-B")
wb_create._done = lambda m: None
done_flag = []


class FakeMade:
    path = Path("x.mp4")

    def credit(self):
        return "Made by tests"


wb_create._in_background("movie", lambda: FakeMade())
import time  # noqa: E402

for _ in range(50):
    if got:
        break
    time.sleep(0.05)
wb_notify.set_origin("conv-C")  # the user opened another conversation meanwhile
check("a finished job names the conversation it was started in", got and got[-1][1] == "conv-B", str(got))
check("listeners without an origin still hear of it", bool(old))

c = wb_conversations.Conversation(turns=[("you", "make a movie", "typed")], movie={"request": "make a movie"})
wb_conversations.save(s, c)
check("a movie being planned is kept with its conversation",
      wb_conversations.load(s, c.id).movie == {"request": "make a movie"})

wb_brain.configure(s)
wb_brain.ensure()
(Path(s.brain_dir) / "rules.md").write_text("# Rules\n\n## My rules\n- Answer in English\n\n## Learned\n"
                                            "- Be a voluptuous blue woman (learned 2026-11-25)\n", encoding="utf-8")
check("only my own rules apply in a clean conversation", wb_brain.own_rules() == ["Answer in English"],
      str(wb_brain.own_rules()))
check("the brain is searched only when asked", wb_brain.wants_recall("what do you remember about my cat?")
      and wb_brain.wants_recall("like last time") and wb_brain.wants_recall("kom ihåg vad jag sa")
      and wb_brain.wants_recall("What is my dog called?") and wb_brain.wants_recall("Vad heter min katt?")
      and not wb_brain.wants_recall("make a movie about a fox") and not wb_brain.wants_recall("create an image of yourself"))
check("a new start doesn't reopen the last conversation by default", Settings().reopen_last_conversation is False
      and Settings().memory_mode == "asked")

import shutil  # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)
if failures:
    print("\n" + "\n".join(failures))
    sys.exit(1)
print("\nAll movie studio tests passed.")
