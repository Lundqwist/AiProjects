"""Make a short narrated movie from an idea, all on this PC unless online AI is allowed.

1. The writing expert writes a screenplay as JSON: title, a look shared by every picture (style and
   how the characters look, so they stay the same), music, and 4-10 scenes (a picture prompt in
   English and one to three sentences of narration in English or Swedish).
2. Each scene is painted (wb_create.paint: online image AI while it has tokens, else SDXL-Turbo).
3. Each narration is read by the Piper voice chosen in Settings (the voice assistant's voice).
4. MusicGen makes up to 30 s of music, looped with a crossfade under the whole movie.
5. Each painted scene is brought to life by LTX-Video (wb_video.py): the characters act (walk, turn,
   gesture, talk) for as long as the scene's voices need, with a still camera. A movie is never made
   from still pictures: without the video model it stops and says why (stills with voices over them
   are not a movie). moving=False (stills with a slow zoom) is kept only for quick tests.
6. Crossfades between scenes, a title and subtitles are added and the frames piped into ffmpeg (from
   imageio-ffmpeg) as H.264 + AAC in an .mp4.

The scene pictures, narration and a .srt subtitle file are kept in a folder beside the movie.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

import wb_ai
import wb_create
from wb_settings import Settings

FPS = 24
W, H = 1280, 720
FADE = 0.8          # crossfade between scenes, seconds
LEAD = 0.5          # silence before each narration starts
TAIL = 1.2          # picture stays after the narration ends
MIN_SCENE = 4.0
LENGTHS = {"Short (4 scenes)": 4, "Medium (6 scenes)": 6, "Long (10 scenes)": 10}
STYLES = ["Cinematic film still", "Watercolour illustration", "3D animated film", "Anime", "Comic book",
          "Oil painting", "Children's picture book"]
AUDIO_RATE = 44100


# ---- 1. screenplay ------------------------------------------------------------------------------

def _json_from(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("the screenplay was not JSON")
    return json.loads(text[start:end + 1])


SILENT_WORDS = re.compile(r"\b(silent (movie|film)|stumfilm|no narrat\w*|without (a )?narrat\w*|no voice|"
                          r"utan (berättar\w*|röst|speaker)|no talking)\b", re.I)


def screenplay(s: Settings, idea: str, scenes: int, style: str, language: str, online: bool | None,
               notes: str = "", dialogue: bool = True) -> tuple[dict, wb_ai.Answer]:
    """The writer first lists what the request asks for, then keeps to it. Before this, a small model
    dropped details ("undead priest" became a woman with silver hair), invented others (new characters,
    a flower, a backstory), and couldn't make a silent film because the narrator was always added."""
    system = (
        "You write screenplays for short picture films. Reply with JSON only, no other text:\n"
        '{"wishes": [{"wish": "<each specific thing the request asks for, a short English phrase>", '
        '"scenes": [<numbers of the scenes that show it, or [] for things about the whole film>]}],\n'
        ' "silent": <true only if the request asks for a silent film, no narrator or no voice; else false>,\n'
        ' "title": "<title in LANGUAGE>",\n'
        ' "setting": "<English, at most 12 words: the world, game or place and the time the request gives>",\n'
        ' "characters": [{"name": "<name>", "looks": "<English, 10-18 words: species or race FIRST, then body, '
        'face, hair, clothes, held items>", "voice": "<one of: male, female, boy, girl, old man, old woman, '
        'creature, robot>"}],\n'
        ' "look": "<English, at most 12 words: colours, light and art direction for every picture>",\n'
        ' "music": "<English, 10-25 words: genre, mood, instruments, tempo, for background music>",\n'
        ' "scenes": [{"who": ["<names of the characters in this scene>"], "picture": "<English, 12-25 words: '
        'who is where doing what, framed as a medium shot so the characters\' bodies and faces are seen>", '
        '"motion": "<English, 15-30 words: what the characters DO during the scene, as physical action: walk, '
        'turn, reach, run, sit down, embrace, fight, talk with mouths moving and hands gesturing; plus what moves '
        'around them (rain, fire, cloth, hair). Never a camera move>", "narration": "<1-3 short sentences in LANGUAGE read by a '
        'narrator; if silent, the text of a title card: one short sentence of 6-12 words in LANGUAGE that tells '
        'what happens>"LINES, "sounds": "<English, 6-15 words: what is HEARD in this scene besides voices and '
        "music: the place's ambience and the sound effects of what happens (rain on stone, crows, a sword drawn, "
        'footsteps on gravel)>"}]}\n'
        "Rules:\n"
        "1. Stay true to the request. Everything it asks for must be in the film; list each wish and the "
        "scenes that show it. Keep its names, its words for what a character is (undead, zombie, orc, robot, "
        "child...), the world or game it names, and the events it describes. A character described as undead "
        "or a zombie IS undead and must look it (e.g. grey rotting skin, glowing eyes); never turn that into "
        "something else or into enemies.\n"
        "2. Invent only what the story needs to fill gaps, and keep it plain. No extra main characters, "
        "subplots, backstories or objects the request doesn't suggest. If it mentions a group, give the group "
        "two or three members named by their role (the warrior, the rogue), not new names.\n"
        "3. If the request names a game, book or world, keep to it; if it names none, don't name one. Don't "
        "name places: describe them plainly (a misty lake in a dead grey forest, a torch-lit crypt), in a way "
        "that fits the character's kind and home.\n"
        "4. Write exactly N scenes with a beginning, a middle and an end. No text, letters or words in the "
        "pictures.\n"
        "5. This is a film with sound. Every scene has its own sounds line, true to the place and the action."
        + (" Characters talk: give a scene 0-2 short lines of dialogue (at most 15 words each) spoken by the "
           "characters in it, in LANGUAGE, in their own voice and manner; the narration then only sets the "
           "scene (it may be empty when the characters tell the story). A narrator never speaks a line."
           if dialogue else " No dialogue: the characters don't speak.")
        + ("\n6. Reference notes from the web follow the request. Use them for how the things the request names "
           "look, sound and behave; the request itself always wins." if notes else "")
    )
    lines = (', "lines": [{"who": "<name of a character in this scene>", "line": "<what they say aloud, in '
             'LANGUAGE>"}]') if dialogue else ""
    system = system.replace("LINES", lines).replace("LANGUAGE", language).replace("exactly N", f"exactly {scenes}")
    request = f"The request:\n{idea}" + (f"\n\nReference notes from the web:\n{notes}" if notes else "")
    last_error = ""
    for attempt in range(3):
        a = wb_ai.ask(s, [{"role": "system", "content": system},
                          {"role": "user", "content": request
                           + (f"\n\n(Your last reply had a problem: {last_error}. Fix it. JSON only.)"
                              if last_error else "")}],
                      task="story", expert="writing", big=online, temperature=0.6, max_tokens=5000)
        try:
            play = _json_from(a.text)
            items = [sc for sc in play.get("scenes", []) if str(sc.get("picture", "")).strip()]
            if len(items) < 2:
                raise ValueError("fewer than two scenes")
            if not play.get("characters") and attempt < 2:
                raise ValueError("no characters with their looks")
            missing = [str(w.get("wish", "")) for w in play.get("wishes", [])
                       if isinstance(w, dict) and w.get("scenes") == [] and not _film_wide(str(w.get("wish", "")))]
            if missing and attempt < 2:
                raise ValueError(f"these wishes are in no scene: {'; '.join(missing)}")
            play["scenes"] = items[:scenes + 2]
            for sc in play["scenes"]:  # 'Title card: "Wounded"' -> 'Wounded'
                sc["narration"] = re.sub(r"^\s*(title card|intertitle|card)\s*:\s*", "", str(sc.get("narration", "")),
                                         flags=re.I).strip().strip("'\"“”‘’")
                sc["narration"] = re.sub(r"[*_#`]+", "", sc["narration"])
                sc["sounds"] = _effects_only(sc.get("sounds"))
                sc["lines"] = _clean_lines(sc.get("lines")) if dialogue else []
            # silent only when the request asks: the writer once chose it by itself for a paper boat story
            asked = [str(w.get("wish", "")) for w in play.get("wishes", []) if isinstance(w, dict)]
            play["silent"] = bool(SILENT_WORDS.search(idea)) or (
                bool(play.get("silent")) and any(re.search(r"silent|narrat|voice|talk", w, re.I) for w in asked))
            play.setdefault("title", idea[:60])
            play.setdefault("look", style)
            play.setdefault("setting", "")
            play.setdefault("music", "gentle cinematic orchestral background music, 80 BPM")
            return play, a
        except (ValueError, TypeError, AttributeError) as e:
            last_error = str(e)
    raise RuntimeError(f"The writing expert didn't write a usable screenplay ({last_error}).")


def _film_wide(wish: str) -> bool:
    """Wishes about the whole film rather than a scene (silent, style, music, length, language)."""
    return bool(re.search(r"silent|style|music|sound|narrat|voice|language|swedish|english|long|short|colou?r|"
                          r"black and white|animated|anime|cartoon|title|subtitle", wish, re.I))


def _effects_only(sounds) -> str:
    """The scene's sounds without music or voices, which have their own tracks: "village ambience, nervous
    villager chatter, comedic music sting" -> "village ambience". The writer adds them despite being told."""
    parts = [p.strip() for p in re.split(r"[,;]", str(sounds or ""))]
    return ", ".join(p for p in parts if p and not re.search(r"\b(music|song|singing|melody|chatter|talking|voices?|"
                                                               r"speech|dialogue)\b", p, re.I))


def _clean_lines(lines) -> list[dict]:
    """Dialogue as [{"who", "line"}], without empty lines or lines given to the narrator."""
    out = []
    for ln in lines or []:
        if not isinstance(ln, dict):
            continue
        who = str(ln.get("who") or "").strip()
        line = re.sub(r"[*_#`]+", "", str(ln.get("line") or "")).strip().strip("'\"“”‘’")
        if who and line and who.lower() not in ("narrator", "the narrator", "berättare", "berättaren"):
            out.append({"who": who, "line": line})
    return out


def _chars(play: dict) -> list[dict]:
    return [c for c in play.get("characters", []) if isinstance(c, dict) and c.get("looks") and c.get("name")]


GENERIC_KIND = {"human", "a human", "person", "a person", "humanoid", "mortal"}


def _parts(c: dict) -> list[str]:
    """The looks split at commas, without a bare "Human" in front (it says nothing a painter can use)."""
    parts = [p.strip() for p in re.split(r"[,;.]", str(c.get("looks") or "")) if p.strip()]
    return parts[1:] if len(parts) > 1 and parts[0].lower() in GENERIC_KIND else parts


def _tag(c: dict) -> str:
    """A short description that stands in for a name: the first part of the looks, which the screenplay
    asks to be the species or race ("undead female elf", "dwarf", "old man"), at most three words. With
    "Human, young girl, …" the tag was "Human" for everyone, and a granddaughter was painted as an old man."""
    parts = _parts(c)
    return " ".join((parts[0] if parts else str(c.get("name", ""))).split()[:3])


def _short_looks(c: dict, n: int = 3) -> str:
    """The first few parts of the looks ("young girl, freckled face, long braided hair"): enough to paint a
    second character without crowding the main one out of the 77 tokens."""
    return ", ".join(_parts(c)[:n])


def _in_scene(play: dict, sc: dict, text: str) -> list[dict]:
    chars = _chars(play)
    who = [str(n).lower() for n in sc.get("who", []) if n]
    found = [c for c in chars if str(c["name"]).lower() in who or re.search(
        rf"\b{re.escape(str(c['name']).split()[0])}\b", text, re.I)]
    if not found and "who" not in sc:  # an older screenplay without "who": the first character leads
        found = chars[:1]
    return found


def _scene_text(play: dict, sc: dict, field: str) -> tuple[str, str]:
    """The scene's picture (or motion) text with names swapped for looks, since picture models don't know
    names, and the full looks of the scene's main character, which go first in the prompt ("" when nobody
    is in the scene: a storm over the sea is painted without the hero standing in it)."""
    chars = _chars(play)
    text = str(sc.get(field) or "").strip().rstrip(".")
    in_scene = _in_scene(play, sc, str(sc.get("picture") or "") + " " + text)
    lead = in_scene[0] if in_scene else None
    for c in sorted(chars, key=lambda c: -len(str(c["name"]))):
        if str(c["name"]).lower().startswith("the "):  # a role ("the warrior") already says what to paint
            continue
        for name in {str(c["name"]), str(c["name"]).split()[0]}:
            text = re.sub(rf"\b{re.escape(name)}\b", "the " + _tag(c), text)
    return text, (", ".join(_parts(lead)) if lead else "")


def picture_prompt(play: dict, sc: dict, style: str) -> str:
    """SDXL reads only ~77 tokens: style, the main character's full looks, then each other character in the
    scene in short ("with a young girl, freckled face, long braided hair"), the scene; setting and look last."""
    scene, looks = _scene_text(play, sc, "picture")
    cast = _in_scene(play, sc, str(sc.get("picture") or ""))
    if len(cast) > 1:
        # Several people: say who is there first ("an old man and a young girl, together"), then each in
        # short. With the first one's full looks first, SDXL painted a granddaughter as a second old man.
        count = {2: "two", 3: "three"}[len(cast[:3])]
        who = f"exactly {count} people: " + " and ".join(
            f"{'an' if _tag(c)[:1].lower() in 'aeiou' else 'a'} {_tag(c)}" for c in cast[:3])
        looks = "; ".join(f"the {_short_looks(c)}" for c in cast[:3])
        return ". ".join(p for p in (style, who, looks, scene, play.get("setting", ""), play.get("look", "")) if p)
    return ". ".join(p for p in (style, looks, scene, play.get("setting", ""), play.get("look", "")) if p)


def video_prompt(play: dict, sc: dict, style: str, speech: bool = False) -> str:
    """The video model's T5 encoder reads 128 tokens. The main character's looks go right after the
    style and are said to stay: with them after the motion, LTX smoothed an undead priest's rotting face
    into a normal woman's within two seconds. (The distilled model runs without guidance, so the negative
    prompt has no effect: what must stay has to be in this prompt.)
    speech=True (LTX-2, which makes the sound too): each line is written out as said, in quotes, and the
    scene's sounds are described, so the model speaks the words with matching mouths."""
    motion, looks = _scene_text(play, sc, "motion")
    scene, _ = _scene_text(play, sc, "picture")
    motion = re.sub(r"[^.,;]*\b(camera|zoom|pan|dolly|push in|pull back|tracking shot)\b[^.,;]*[.,;]?", "",
                    motion, flags=re.I).strip(" ,;.")  # the characters move, not the camera
    talk = ""
    speakers = [ln["who"] for ln in _clean_lines(sc.get("lines"))]
    if speakers:  # a scene with dialogue: the speakers' mouths and hands move
        names = {str(c["name"]): "the " + _tag(c) for c in _chars(play)}
        who = list(dict.fromkeys(names.get(n, n) for n in speakers))
        talk = f"{' and '.join(who)} {'talk' if len(who) > 1 else 'talks'}, lips moving as they speak, natural gestures"
    keep = f"The {looks} keeps exactly this look in every frame" if looks else ""
    others = _in_scene(play, sc, str(sc.get("picture") or ""))[1:]
    if others:
        keep += "; beside them " + " and ".join(f"a {_short_looks(c, 2)}" for c in others)
    look = re.sub(r"\s*film still\b", " film", style, flags=re.I)  # "still" made the model hold still
    if speech:
        names = {str(c["name"]): "the " + _tag(c) for c in _chars(play)}
        said = " ".join(f'{names.get(ln["who"], ln["who"]).capitalize()} says: "{ln["line"]}"'
                        for ln in _clean_lines(sc.get("lines")))
        heard = f"Sound: {sc['sounds']}" if sc.get("sounds") else ""
        talk = ". ".join(p for p in (said, heard, "no music") if p)  # the movie's own music goes under it
    return ". ".join(p for p in (f"{look}, lifelike natural movement, static camera", keep,
                                 motion or "the characters move naturally, breathing, shifting, looking around",
                                 talk, scene, play.get("setting", "")) if p)


# ---- 3. narration -------------------------------------------------------------------------------

def _voice(s: Settings, language: str):
    from piper import PiperVoice
    name = s.voice_sv if language == "Swedish" else s.voice_en
    path = Path(s.voices_dir) / f"{name}.onnx"
    if not path.exists():
        raise RuntimeError(f"The {language} voice {name} is not installed (Settings → Voice library).")
    return name, PiperVoice.load(path)


def narrate(voice, text: str, speed: float):
    """Piper speech as float32 at AUDIO_RATE."""
    import numpy as np
    from piper import SynthesisConfig
    cfg = SynthesisConfig(length_scale=1 / max(speed, 0.1))
    chunks = list(voice.synthesize(text, syn_config=cfg))
    if not chunks:
        return np.zeros(0, dtype="float32")
    pcm = np.concatenate([c.audio_int16_array for c in chunks]).astype("float32") / 32768
    return _resample(pcm, chunks[0].sample_rate)


def _resample(wave, rate: int):
    import numpy as np
    if rate == AUDIO_RATE or len(wave) == 0:
        return wave.astype("float32")
    n = int(len(wave) * AUDIO_RATE / rate)
    return np.interp(np.linspace(0, len(wave) - 1, n), np.arange(len(wave)), wave).astype("float32")


# ---- 4. music -----------------------------------------------------------------------------------

def _loop_to(wave, length: int, cross: int = AUDIO_RATE * 2):
    """Repeat music to `length` samples with crossfades, fading in and out."""
    import numpy as np
    if len(wave) == 0:
        return np.zeros(length, dtype="float32")
    out = wave.copy()
    cross = min(cross, len(wave) // 3)
    while len(out) < length:
        ramp = np.linspace(0, 1, cross, dtype="float32")
        out[-cross:] = out[-cross:] * (1 - ramp) + wave[:cross] * ramp
        out = np.concatenate([out, wave[cross:]])
    out = out[:length]
    fade_in, fade_out = min(AUDIO_RATE, length // 4), min(AUDIO_RATE * 3, length // 3)
    out[:fade_in] *= np.linspace(0, 1, fade_in, dtype="float32")
    out[-fade_out:] *= np.linspace(1, 0, fade_out, dtype="float32")
    return out


# ---- 5. pictures in motion ----------------------------------------------------------------------

def _font(size: int, bold: bool = False):
    from PIL import ImageFont
    for name in (["seguisb.ttf", "segoeuib.ttf"] if bold else ["segoeui.ttf"]) + ["arial.ttf"]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(draw, text: str, font, width: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        test = f"{line} {word}".strip()
        if draw.textlength(test, font=font) <= width or not line:
            line = test
        else:
            lines.append(line)
            line = word
    return lines + ([line] if line else [])


def _subtitle(text: str):
    """A transparent 1280x720 layer with the narration at the bottom."""
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font = _font(30)
    lines = _wrap(d, text, font, W - 240)[:4]
    if not lines:
        return layer
    lh = 40
    top = H - 50 - lh * len(lines)
    box_w = max(d.textlength(l, font=font) for l in lines) + 40
    d.rounded_rectangle(((W - box_w) / 2, top - 12, (W + box_w) / 2, H - 38), 10, fill=(8, 18, 36, 165))
    for i, l in enumerate(lines):
        d.text((W / 2, top + i * lh), l, font=font, fill=(238, 242, 248, 255), anchor="ma")
    return layer


def _title_card(title: str):
    from PIL import Image, ImageDraw
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    font = _font(64, bold=True)
    lines = _wrap(d, title, font, W - 200)[:3]
    top = H / 2 - 40 * len(lines)
    d.rectangle((0, top - 40, W, top + 80 * len(lines) + 30), fill=(8, 18, 36, 140))
    for i, l in enumerate(lines):
        d.text((W / 2, top + i * 80), l, font=font, fill=(212, 175, 55, 255), anchor="ma")
    return layer


class Shot:
    """One scene's picture with its camera move: zoom in or out, panning one way."""

    def __init__(self, img, index: int):
        from PIL import Image
        img = img.convert("RGB")
        scale = max(W * 1.25 / img.width, H * 1.25 / img.height)
        self.img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
        self.zoom_in = index % 2 == 0
        self.pan = [(-1, 0), (1, 0), (0, -1), (1, 1), (-1, 1)][index % 5]

    def frame(self, t: float):
        """t from 0 to 1 over the scene."""
        from PIL import Image
        t = min(max(t, 0.0), 1.0)
        ease = t * t * (3 - 2 * t)
        z = 1.0 + 0.16 * (ease if self.zoom_in else 1 - ease)
        iw, ih = self.img.size
        base_w = min(iw, ih * W / H)
        cw, ch = base_w / z, base_w / z * H / W
        room_x, room_y = (iw - cw) / 2, (ih - ch) / 2
        cx = iw / 2 + self.pan[0] * room_x * 0.8 * (ease - 0.5)
        cy = ih / 2 + self.pan[1] * room_y * 0.8 * (ease - 0.5)
        box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
        return self.img.transform((W, H), Image.EXTENT, box, Image.BILINEAR)


class MovingShot:
    """One scene as video frames from LTX-Video, cropped to 16:9 and scaled to the movie size."""

    def __init__(self, frames: list):
        self.frames = frames

    def frame(self, t: float):
        from PIL import Image
        t = min(max(t, 0.0), 1.0)
        im = self.frames[min(len(self.frames) - 1, int(t * len(self.frames)))]
        crop = round(im.width * H / W)
        top = (im.height - crop) // 2
        return im.crop((0, top, im.width, top + crop)).resize((W, H), Image.BICUBIC)


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
    except ImportError as e:
        raise RuntimeError("imageio-ffmpeg is not installed (see requirements-create.txt).") from e
    return imageio_ffmpeg.get_ffmpeg_exe()


def render(shots: list, starts: list[float], durs: list[float], cues: list, title_layer, audio_path: Path,
           out: Path, emit=lambda m: None) -> None:
    """cues: (from, to, text layer) in seconds of the whole movie: narration and dialogue as subtitles."""
    from PIL import Image
    total = starts[-1] + durs[-1]
    frames = int(total * FPS)
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", str(audio_path), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=0x08000000)
    black = Image.new("RGB", (W, H))

    def scene_frame(i: int, tau: float):
        return shots[i].frame((tau - starts[i]) / durs[i])

    try:
        for f in range(frames):
            tau = f / FPS
            live = [i for i in range(len(shots)) if starts[i] <= tau < starts[i] + durs[i]]
            if not live:
                live = [len(shots) - 1]
            im = scene_frame(live[-1], tau)
            if len(live) > 1:  # crossfade into the next scene
                a = min(1.0, (tau - starts[live[-1]]) / FADE)
                im = Image.blend(scene_frame(live[0], tau), im, a)
            showing = [layer for a, b, layer in cues if a <= tau < b]
            if showing:
                im = Image.alpha_composite(im.convert("RGBA"), showing[-1]).convert("RGB")
            if title_layer is not None and tau < 4.0:
                alpha = min(1.0, tau / 0.6, (4.0 - tau) / 0.8)
                layer = title_layer.copy()
                layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
                im = Image.alpha_composite(im.convert("RGBA"), layer).convert("RGB")
            edge = min(tau / 0.8, (total - tau) / 1.2, 1.0)  # fade from and to black
            if edge < 1.0:
                im = Image.blend(black, im, max(edge, 0.0))
            proc.stdin.write(im.tobytes())
            if f % (FPS * 2) == 0:
                emit(f"Filming… {f * 100 // frames} %")
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {err.strip()[-300:]}")
    finally:
        if proc.poll() is None:
            proc.kill()


def _save_clip(frames: list, path: Path) -> None:
    """One scene's raw clip (no sound) beside the scene picture, to reuse or look at."""
    w, h = frames[0].size
    r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                        "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "20",
                        "-pix_fmt", "yuv420p", str(path)],
                       input=b"".join(f.convert("RGB").tobytes() for f in frames), capture_output=True,
                       creationflags=0x08000000)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg couldn't save {path.name}: {r.stderr.decode(errors='replace')[-200:]}")


def _srt(cues: list[tuple[float, float, str]]) -> str:
    def ts(x):
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "\n".join(f"{n}\n{ts(a)} --> {ts(b)}\n{tx}\n" for n, (a, b, tx) in enumerate(cues, 1) if tx)


# ---- the screenplay as editable text ------------------------------------------------------------

def write_screenplay(s: Settings, idea: str, length: str = "Short (4 scenes)", style: str = STYLES[0],
                     language: str = "English", online: bool | None = None, emit=lambda m: None,
                     notes: str = "", dialogue: bool = True, research: bool = False) -> dict:
    """Only the screenplay, to check and edit before filming. Who wrote it is kept in _by/_where/_notes.
    research=True looks up what the idea names on the web first (wb_movie_studio), unless notes are given."""
    sources: list[str] = []
    if research and not notes:
        import wb_movie_studio
        notes, sources = wb_movie_studio.research_for(s, idea, emit)
    emit("Writing the screenplay…")
    play, writer = screenplay(s, idea, LENGTHS.get(length, 4), style, language, online, notes, dialogue)
    play.update({"_by": writer.by, "_where": writer.where, "_notes": list(writer.notes),
                 "_web_notes": notes, "_sources": sources})
    return play


YES = {"yes", "y", "true", "ja", "on", "1"}
FIELDS = {"who": "Who", "picture": "Picture", "motion": "Motion", "narration": "Narration", "sounds": "Sounds"}


def play_to_text(play: dict) -> str:
    """The screenplay as plain text that is easy to read and change."""
    lines = [f"Title: {play.get('title', '')}",
             f"Silent: {'yes' if play.get('silent') else 'no'}",
             f"Setting: {play.get('setting', '')}",
             f"Look: {play.get('look', '')}",
             f"Music: {play.get('music', '')}", ""]
    for c in play.get("characters", []):
        if isinstance(c, dict):
            lines.append(f"Character: {c.get('name', '')} | {c.get('looks', '')}"
                         + (f" | {c['voice']}" if c.get("voice") else ""))
    for i, sc in enumerate(play.get("scenes", []), 1):
        lines += ["", f"Scene {i}"]
        for key, label in FIELDS.items():
            val = sc.get(key, "")
            lines.append(f"{label}: {', '.join(map(str, val)) if isinstance(val, list) else val}")
            if key == "narration":
                lines += [f"Line: {ln['who']} | {ln['line']}" for ln in _clean_lines(sc.get("lines"))]
    return "\n".join(lines) + "\n"


def text_to_play(text: str, base: dict | None = None) -> dict:
    """Read the text back. Scenes can be changed, removed, added (a new "Scene" line) or moved; the
    request's wishes and who wrote it come from `base`. Raises ValueError with what is wrong."""
    play = {k: v for k, v in (base or {}).items() if k.startswith("_") or k == "wishes"}
    play.update({"characters": [], "scenes": []})
    scene, last = None, None  # last: the field a following unlabelled line continues
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r"(scene|scen)\s*\d*\s*:?", line, re.I):
            scene = {"who": [], "picture": "", "motion": "", "narration": "", "sounds": "", "lines": []}
            play["scenes"].append(scene)
            last = None
            continue
        key, sep, val = line.partition(":")
        if not sep or (scene is not None and key.strip().lower() not in [*map(str.lower, FIELDS.values()), "line"]
                       and last is not None):
            if scene is not None and last is not None:  # a narration or a line over several lines
                if last == "line" and scene["lines"]:
                    scene["lines"][-1]["line"] += " " + line
                elif last != "line" and scene.get(last):
                    scene[last] += " " + line
                else:
                    raise ValueError(f"line {n} needs a label such as 'Picture:' — “{line[:50]}”")
                continue
            raise ValueError(f"line {n} needs a label such as 'Picture:' — “{line[:50]}”")
        key, val = key.strip().lower(), val.strip()
        if scene is None:
            if key == "character":
                name, _, rest = val.partition("|")
                looks, _, voice_kind = rest.partition("|")
                if not looks.strip():
                    raise ValueError(f"line {n}: write a character as 'Character: Name | how they look | voice'")
                play["characters"].append({"name": name.strip(), "looks": looks.strip()}
                                          | ({"voice": voice_kind.strip()} if voice_kind.strip() else {}))
            elif key == "silent":
                play["silent"] = val.lower() in YES
            elif key in ("title", "setting", "look", "music"):
                play[key] = val
            else:
                raise ValueError(f"line {n}: unknown label '{key.title()}' before the first scene")
        elif key == "line":
            who, _, said = val.partition("|")
            if not said.strip():
                raise ValueError(f"line {n}: write dialogue as 'Line: Name | what they say'")
            scene["lines"].append({"who": who.strip(), "line": said.strip()})
            last = "line"
        else:
            field = next((f for f, label in FIELDS.items() if label.lower() == key), None)
            if not field:
                raise ValueError(f"line {n}: a scene has Who, Picture, Motion, Narration, Line and Sounds, "
                                 f"not '{key.title()}'")
            scene[field] = [w.strip() for w in val.split(",") if w.strip()] if field == "who" else val
            last = field if field in ("narration", "sounds", "picture", "motion") else None
    play["scenes"] = [sc for sc in play["scenes"] if sc["picture"]]
    if not play["scenes"]:
        raise ValueError("the screenplay needs at least one scene with a Picture line")
    play.setdefault("title", "Untitled")
    play.setdefault("silent", False)
    for k in ("setting", "look", "music"):
        play.setdefault(k, "")
    return play


# ---- the whole movie ----------------------------------------------------------------------------

GAP = 0.35            # silence between two voices in a scene
READ_RATE = 0.4       # seconds per word to read a text that nobody speaks (silent film, narration off)


def _reading_time(text: str) -> float:
    return max(2.5, len(text.split()) * READ_RATE + 1.0)


def make_movie(s: Settings, idea: str, length: str = "Short (4 scenes)", style: str = STYLES[0],
               language: str = "English", subtitles: bool = True, music: bool = True, online: bool | None = None,
               emit=lambda m: None, moving: bool = True, play: dict | None = None,
               narration: bool = True, dialogue: bool = True, effects: bool = True, research: bool = False,
               web_notes: str = "", sources: list | None = None, out_dir: str | Path | None = None,
               engine: str | None = None) -> wb_create.Made:
    """The whole movie, with sound: a narrator, the characters' own voices, sound effects per scene and
    music. With `play` (from write_screenplay, perhaps edited with text_to_play) the screenplay is filmed
    as it is; without it one is written first (after looking things up on the web when research=True, or
    with the web_notes given). narration=False: no narrator (the text is still shown if subtitles are on);
    dialogue=False: the characters don't speak; effects=False: no sound effects. A silent film (asked for
    in the request or "Silent: yes" in the screenplay) has no voices at all and shows its text on screen."""
    import io

    import numpy as np
    import soundfile as sf
    from PIL import Image

    import wb_sound
    import wb_video

    t0 = time.time()
    still_why = "" if moving else "test only: still pictures with a slow zoom, no animation"
    eng = wb_video.ENGINES.get(engine or "", wb_video.engine_of(s))
    if moving:
        ok, why = wb_video.ready(eng.key, s)
        if not ok:  # never stills with voices over them instead of a movie
            raise RuntimeError(f"Can't animate the scenes, so no movie was made: {why}.")
    video_sound = moving and eng.key == "ltx2"  # LTX-2 makes the characters' voices and the scene's sounds
    where = wb_create.target(s, "movie", out_dir)  # checked before any work is done
    if play is None:
        play = write_screenplay(s, idea, length, style, language, online, emit, notes=web_notes,
                                dialogue=dialogue, research=research)
        if sources:
            play["_sources"] = list(sources) + [u for u in play.get("_sources", []) if u not in sources]
    writer_by, writer_where = play.get("_by", "the writing expert"), play.get("_where", "on this PC")
    notes = ([f"screenplay written by {writer_by} {writer_where}"
              + (", then checked and edited by you" if play.get("_edited") else
                 ", checked by you" if play.get("_checked") else "")]
             + list(play.get("_notes", [])) + ([still_why] if still_why else []))
    web_sources = list(play.get("_sources", []) or [])
    if web_sources:
        notes.append("looked up on the web for the screenplay: " + ", ".join(web_sources[:6]))
    play = {k: v for k, v in play.items() if not k.startswith("_")}
    for sc in play["scenes"]:
        sc["lines"] = _clean_lines(sc.get("lines")) if dialogue else []
        sc["sounds"] = str(sc.get("sounds") or "")
    stem = f"{wb_create._stamp()}-{wb_create._slug(play['title'])}"
    out = where / f"{stem}.mp4"
    work = out.with_name(stem + "-scenes")
    work.mkdir(parents=True, exist_ok=True)
    (work / "screenplay.json").write_text(json.dumps(play, indent=2, ensure_ascii=False), encoding="utf-8")
    fx_on = effects and any(sc["sounds"] for sc in play["scenes"]) and not video_sound
    if video_sound:
        notes.append(f"the characters' voices and each scene's sounds made by {eng.model} with the picture, "
                     "so mouths match the words")
    if fx_on:
        fx_on, fx_why = wb_sound.ready()
        if not fx_on:
            notes.append(f"no sound effects: {fx_why}")

    with wb_create._lock:  # paint, voice and score without another GPU job in between
        painters, shots, pictures = [], [], []
        seed = int(time.time()) % 2**30
        for i, sc in enumerate(play["scenes"]):
            emit(f"Painting scene {i + 1} of {len(play['scenes'])}…")
            png, by, where, _ = wb_create.paint(s, picture_prompt(play, sc, style), "Wide", online, notes, seed=seed + i)
            (work / f"scene-{i + 1:02}.png").write_bytes(png)
            painters.append((by, where.split(" (")[0]))
            pictures.append(Image.open(io.BytesIO(png)).convert("RGB"))
            shots.append(Shot(pictures[-1], i))

        # ---- voices: the narrator, then each line of dialogue, one after another in the scene
        silent = bool(play.get("silent"))
        narrator_on = narration and not silent
        talk_on = dialogue and not silent and any(sc["lines"] for sc in play["scenes"])
        voice_name, narrator, cast = "", None, {}
        if narrator_on or talk_on:
            emit("Casting the voices…")
            voice_name = s.voice_sv if language == "Swedish" else s.voice_en
            if narrator_on:
                narrator = wb_sound.load_voice(s, voice_name)
            if talk_on:
                cast = wb_sound.cast(s, play, language)
        scene_clips = []  # per scene: [(offset in the scene, wave or None, text shown, seconds)]
        for i, sc in enumerate(play["scenes"]):
            emit(f"Recording the voices for scene {i + 1}…" if narrator_on or talk_on else "Timing the scenes…")
            told = str(sc.get("narration", "")).strip()
            texts = ([("", told)] if told else []) + [(ln["who"], ln["line"]) for ln in sc["lines"]]
            parts, at = [], LEAD
            for who, text in texts:
                wave = None
                if not who and narrator is not None:
                    wave = wb_sound.speak(narrator, text, s.speech_speed)
                elif who and who in cast:
                    v, pitch, _ = cast[who]
                    wave = wb_sound.speak(wb_sound.load_voice(s, v), text, s.speech_speed, pitch)
                shown = f"{who}: {text}" if who else text
                seconds = len(wave) / AUDIO_RATE if wave is not None and len(wave) else _reading_time(text)
                parts.append((at, wave, shown, seconds, who))
                at += seconds + GAP
            scene_clips.append(parts)
        speech_lens = [(p[-1][0] + p[-1][3] - LEAD) if p else 0.0 for p in scene_clips]
        durs = [max(MIN_SCENE, LEAD + ln + TAIL) for ln in speech_lens]
        starts = [0.0]
        for d in durs[:-1]:
            starts.append(starts[-1] + d - FADE)
        total = starts[-1] + durs[-1]
        n = int(total * AUDIO_RATE) + AUDIO_RATE

        voice_track = np.zeros(n, dtype="float32")
        cues = []
        for st, parts in zip(starts, scene_clips):
            for off, wave, shown, seconds, who in parts:
                if video_sound and who:
                    pass  # a character's line: LTX-2 speaks it in the scene (Piper only timed it)
                elif wave is not None and len(wave):
                    a = int((st + off) * AUDIO_RATE)
                    voice_track[a:a + len(wave)] += wave[:n - a]
                cues.append((st + off, st + off + max(seconds, 1.5), shown))
        talking = wb_sound.duck(voice_track)

        # ---- sound effects and ambience, one bed per scene
        fx_track = np.zeros(n, dtype="float32")
        if fx_on:
            try:
                for i, sc in enumerate(play["scenes"]):
                    if not sc["sounds"]:
                        continue
                    emit(f"Making the sounds of scene {i + 1}: {sc['sounds'][:60]}…")
                    bed = wb_sound.effects(sc["sounds"], durs[i], seed + 7 * i)
                    sf.write(work / f"scene-{i + 1:02}-sounds.wav", bed, AUDIO_RATE)
                    a = int(starts[i] * AUDIO_RATE)
                    piece = wb_sound.fit(bed, min(int(durs[i] * AUDIO_RATE), n - a), AUDIO_RATE // 2,
                                         int(FADE * AUDIO_RATE))
                    fx_track[a:a + len(piece)] += piece
                notes.append(f"sound effects by AudioLDM 2 ({wb_sound.SFX_MODEL}) on this PC")
            except Exception as e:  # noqa: BLE001 - a movie without effects is better than none
                fx_on = False
                fx_track[:] = 0
                notes.append(f"no sound effects: AudioLDM 2 failed ({type(e).__name__}: {str(e)[:120]})")
            finally:
                wb_sound.unload()

        mix = voice_track * 0.95 + fx_track * (0.42 - 0.22 * talking)
        music_desc = ""
        if music and str(play.get("music", "")).strip().lower() not in ("none", "no music", "ingen musik"):
            music_desc = str(play.get("music", "")) or "gentle cinematic orchestral background music, 80 BPM"
            wave, rate, device = wb_create.compose(music_desc, min(30, int(total) + 2), notes, emit)
            bed = _loop_to(_resample(wave, rate), n)
            level = 0.24 if fx_on else 0.32
            mix += bed * (level - (level - 0.12) * talking)  # quieter while someone speaks
            notes.append(f"music by MusicGen small ({wb_create.MUSIC_MODEL}, Meta) on this PC ({device})")
        if moving:
            t_anim = time.time()
            freed = wb_create.make_room(ram=eng.key != "ltx")  # the big engines need the RAM too
            if freed:
                notes.append(f"moved {', '.join(freed)} out of the way for the video model")
            scene_sound = np.zeros(n, dtype="float32")
            try:
                for i, sc in enumerate(play["scenes"]):
                    emit(f"Animating scene {i + 1} of {len(shots)} ({durs[i]:.0f} s)…")
                    clip = wb_video.animate_clip(
                        pictures[i], video_prompt(play, sc, style, speech=video_sound), durs[i], seed + 100 * i,
                        lambda m, i=i: emit(f"Animating scene {i + 1} of {len(shots)} {m}"), s, eng.key)
                    _save_clip(clip.frames, work / f"scene-{i + 1:02}.mp4")
                    shots[i] = MovingShot(clip.frames)
                    if video_sound and clip.audio is not None and len(clip.audio):
                        wave = clip.audio.mean(axis=1) if clip.audio.ndim == 2 else clip.audio
                        wave = wb_sound.resample(wave.astype("float32"), clip.rate)
                        sf.write(work / f"scene-{i + 1:02}-sound.wav", wave, AUDIO_RATE)
                        a = int(starts[i] * AUDIO_RATE)
                        piece = wb_sound.fit(wave / max(1e-6, float(np.abs(wave).max())) * 0.9,
                                             min(int(durs[i] * AUDIO_RATE), n - a), AUDIO_RATE // 8,
                                             int(FADE * AUDIO_RATE))
                        scene_sound[a:a + len(piece)] += piece
            finally:
                wb_video.unload()
            notes.append(f"scenes animated by {eng.model} on this PC ({time.time() - t_anim:.0f} s)")
            if video_sound:  # the scene's own sound (voices, effects) under the narrator
                mix += scene_sound * (0.9 - 0.5 * wb_sound.duck(voice_track))
        peak = float(np.abs(mix).max()) or 1.0
        mix = mix / max(peak, 1.0) * 0.95
        audio_path = work / "soundtrack.wav"
        sf.write(audio_path, mix, AUDIO_RATE)

    (out.with_suffix(".srt")).write_text(_srt(cues), encoding="utf-8")
    # a silent film tells its story with the text on screen, so it is shown even with subtitles off
    layers = [(a, b, _subtitle(tx)) for a, b, tx in cues] if (subtitles or silent) else []
    emit("Filming…")
    render(shots, starts, durs, layers, _title_card(play["title"]), audio_path, out, emit)

    notes.insert(1, f"{len(shots)} scenes painted by {', '.join(sorted({f'{b} {w}' for b, w in painters}))}")
    if narrator_on:
        notes.append(f"narrated by the Piper voice {voice_name} on this PC")
    elif silent:
        notes.append("silent film as asked: no voices, the text is shown on screen")
    elif not narration:
        notes.append("narration turned off: no narrator" + (", the text is shown as subtitles" if subtitles else ""))
    if cast and not video_sound:
        notes.append("voices: " + "; ".join(f"{who} = {v}" + (f" pitched {p:g}" if p != 1 else "") + f" ({why})"
                                            for who, (v, p, why) in cast.items()))
    wishes = [str(w.get("wish")) for w in play.get("wishes", []) if isinstance(w, dict) and w.get("wish")]
    if wishes:
        notes.append("what the screenplay took from your request: " + "; ".join(wishes))
    notes.append(f"put together with ffmpeg on this PC: {total:.0f} s, {W}x{H}, {FPS} fps")
    makers = ([writer_by] + sorted({b.split(" (")[0] for b, _ in painters}) + ([eng.model] if moving else [])
              + (["Piper"] if narrator_on or (cast and not video_sound) else []) + (["AudioLDM 2"] if fx_on else [])
              + (["MusicGen"] if music_desc else []))
    local = writer_where == "on this PC" and all(w.startswith("on this PC") for _, w in painters)
    made = wb_create.Made(out, "movie", idea, ", ".join(makers[:-1]) + " and " + makers[-1],
                          f"{'on this PC' if local else 'on this PC and online'} ({time.time() - t0:.0f} s in all)",
                          notes, {"title": play["title"], "style": style, "language": language,
                                  "seconds": round(total, 1), "scenes": play["scenes"], "look": play["look"],
                                  "music": music_desc,
                                  "voice": voice_name if narrator_on else ("none (silent film)" if silent else "none"),
                                  "cast": {k: list(v) for k, v in cast.items()}, "effects": fx_on,
                                  "subtitles": subtitles or silent,
                                  "folder": work.name, "moving": moving, "silent": silent,
                                  "engine": eng.key if moving else "", "saved_in": str(where),
                                  "characters": play.get("characters", []), "setting": play.get("setting", ""),
                                  "wishes": play.get("wishes", []), "sources": web_sources})
    made.save_record()
    return made
