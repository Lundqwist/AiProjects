"""The movie's sound designer: character voices, sound effects and the mix.

Voices: every speaking character gets a Piper voice of their own (wb_voices knows which installed voices
are female or male). When no installed voice fits (no male English voice, a child, a creature), a voice is
pitched: Piper reads faster and the result is stretched back to normal length, which lowers (or raises) the
pitch without changing the speed. Not a real new voice, but the characters are told apart.

Sound effects and ambience: AudioLDM 2 (cvssp/audioldm2, diffusers) on this PC, one sound bed per scene
from the screenplay's "sounds" line (rain on stone, crows, a creaking door). It is installed separately by
install-sound-maker.ps1 (about 4.5 GB); without it the movie has voices and music only, and says so.
"""
from __future__ import annotations

import re
from pathlib import Path

import wb_create
import wb_voices
from wb_settings import Settings

AUDIO_RATE = 44100
SFX_MODEL = "cvssp/audioldm2"
SFX_RATE = 16000
SFX_MAX = 10.0          # seconds made per scene; longer scenes loop it with a crossfade
SFX_STEPS = 60

# voice kinds from the screenplay -> (gender of the installed voice to start from, pitch factor)
KINDS = {
    "female": ("female", 1.0), "woman": ("female", 1.0), "girl": ("female", 1.12),
    "male": ("male", 1.0), "man": ("male", 1.0), "boy": ("female", 1.06),
    "child": ("female", 1.15), "old man": ("male", 0.92), "old woman": ("female", 0.94),
    "creature": ("male", 0.82), "monster": ("male", 0.78), "undead": ("male", 0.84), "robot": ("male", 0.95),
}
MALE_FROM_FEMALE = 0.80     # pitch for a male part read by a female voice when no male voice is installed


# ---- voices --------------------------------------------------------------------------------------

def installed_voices(s: Settings, language: str) -> list[str]:
    prefix = "sv_" if language == "Swedish" else "en_"
    return sorted(p.stem for p in Path(s.voices_dir).glob(f"{prefix}*.onnx"))


def kind_of(text: str) -> str:
    low = str(text or "").lower()
    for k in sorted(KINDS, key=len, reverse=True):
        if re.search(rf"\b{k}\b", low):
            return k
    return "female" if re.search(r"\b(she|her|queen|princess|priestess|mother|lady)\b", low) else "male"


def cast(s: Settings, play: dict, language: str) -> dict[str, tuple[str, float, str]]:
    """{character name: (Piper voice, pitch, why)} for the characters who speak. The narrator's voice
    (Settings) is kept for the narrator, so characters get the other voices first."""
    narrator = s.voice_sv if language == "Swedish" else s.voice_en
    voices = installed_voices(s, language)
    by_gender = {g: [v for v in voices if wb_voices.gender(v) == g] for g in ("female", "male")}
    speakers = []
    for sc in play.get("scenes", []):
        for ln in sc.get("lines", []) or []:
            if isinstance(ln, dict) and ln.get("who") and ln["who"] not in speakers:
                speakers.append(str(ln["who"]))
    looks = {str(c.get("name")): c for c in play.get("characters", []) if isinstance(c, dict)}
    used: dict[str, int] = {}
    out = {}
    for name in speakers:
        c = looks.get(name, {})
        kind = str(c.get("voice") or "") or kind_of(f"{c.get('looks', '')} {name}")
        kind = kind if kind in KINDS else kind_of(kind)
        gender, pitch = KINDS.get(kind, ("male", 1.0))
        pool = [v for v in by_gender.get(gender, []) if v != narrator] or by_gender.get(gender, [])
        why = f"{kind} voice"
        if not pool:  # no voice of that kind installed: pitch one of the others
            pool = [v for v in voices if v != narrator] or voices or [narrator]
            if gender == "male":
                pitch *= MALE_FROM_FEMALE
                why += f" (no male {language} voice installed: a pitched-down female voice)"
        pick = min(pool, key=lambda v: (used.get(v, 0), pool.index(v)))
        n = used.get(pick, 0)
        used[pick] = n + 1
        if n:  # the same voice for a second character: shift it a little so they sound apart
            pitch *= 0.93 if n % 2 else 1.07
        out[name] = (pick, round(pitch, 3), why)
    return out


_loaded: dict[str, object] = {}


def load_voice(s: Settings, name: str):
    if name not in _loaded:
        from piper import PiperVoice
        path = Path(s.voices_dir) / f"{name}.onnx"
        if not path.exists():
            raise RuntimeError(f"The voice {name} is not installed (Settings → Voice library).")
        _loaded[name] = PiperVoice.load(path)
    return _loaded[name]


def speak(voice, text: str, speed: float = 1.0, pitch: float = 1.0):
    """Piper speech as float32 at AUDIO_RATE. pitch < 1 is deeper, > 1 higher; the speed stays."""
    import numpy as np
    from piper import SynthesisConfig
    text = str(text or "").strip()
    if not text:
        return np.zeros(0, dtype="float32")
    read_speed = max(speed, 0.1) / pitch  # read faster (or slower), then stretch back to speed
    chunks = list(voice.synthesize(text, syn_config=SynthesisConfig(length_scale=1 / read_speed)))
    if not chunks:
        return np.zeros(0, dtype="float32")
    pcm = np.concatenate([c.audio_int16_array for c in chunks]).astype("float32") / 32768
    return resample(pcm, chunks[0].sample_rate * pitch)


def resample(wave, rate: float):
    import numpy as np
    if abs(rate - AUDIO_RATE) < 1 or len(wave) == 0:
        return wave.astype("float32")
    n = int(len(wave) * AUDIO_RATE / rate)
    return np.interp(np.linspace(0, len(wave) - 1, n), np.arange(len(wave)), wave).astype("float32")


# ---- sound effects -------------------------------------------------------------------------------

def installed() -> tuple[bool, str]:
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False, "huggingface_hub is not installed"
    for f in ("model_index.json", "unet/diffusion_pytorch_model.safetensors", "vocoder/model.safetensors"):
        if not isinstance(try_to_load_from_cache(SFX_MODEL, f), str):
            return False, "the sound-effects model (AudioLDM 2) is not installed: run install-sound-maker.ps1"
    return True, ""


def ready() -> tuple[bool, str]:
    ok, why = installed()
    if not ok:
        return ok, why
    return wb_create.cuda_ready()


def _generate_language_model(self, inputs_embeds, max_new_tokens: int | None = None, **model_kwargs):
    """AudioLDM 2's GPT-2 step without the KV cache. diffusers' own version calls
    GPT2Model._update_model_kwargs_for_generation, which transformers 5 removed ("'GPT2Model' object has no
    attribute…"). Running the whole sequence each step gives the same hidden states; it is only 8 steps."""
    import torch
    steps = max_new_tokens or self.language_model.config.max_new_tokens
    mask = model_kwargs.get("attention_mask")
    for _ in range(steps):
        out = self.language_model(inputs_embeds=inputs_embeds, attention_mask=mask, output_hidden_states=True,
                                  return_dict=True)
        inputs_embeds = torch.cat([inputs_embeds, out.hidden_states[-1][:, -1:, :]], dim=1)
        if mask is not None:
            mask = torch.cat([mask, mask.new_ones((mask.shape[0], 1))], dim=1)
    return inputs_embeds[:, -steps:, :]


def _pipe():
    if "sfx" not in wb_create._pipes:
        import types

        import torch
        from diffusers import AudioLDM2Pipeline
        pipe = AudioLDM2Pipeline.from_pretrained(SFX_MODEL, torch_dtype=torch.float16, use_safetensors=True)
        if not hasattr(pipe.language_model, "_update_model_kwargs_for_generation"):
            pipe.generate_language_model = types.MethodType(_generate_language_model, pipe)
        pipe.enable_model_cpu_offload()  # parts go to the graphics card only while they work, as SDXL does
        wb_create._pipes["sfx"] = pipe
    return wb_create._pipes["sfx"]


def unload() -> None:
    pipe = wb_create._pipes.pop("sfx", None)
    if pipe is not None:
        del pipe
        try:
            import gc

            import torch
            gc.collect()
            torch.cuda.empty_cache()
        except ImportError:
            pass


NEGATIVE = "music, singing, speech, talking, voice, low quality, distorted"


def effects(prompt: str, seconds: float, seed: int = 0):
    """A sound bed for one scene (ambience and effects, no music or voices) as float32 at AUDIO_RATE."""
    import numpy as np
    import torch
    with wb_create._lock:
        pipe = _pipe()
        length = min(SFX_MAX, max(2.5, seconds))
        out = pipe(prompt, negative_prompt=NEGATIVE, num_inference_steps=SFX_STEPS, audio_length_in_s=length,
                   num_waveforms_per_prompt=1, generator=torch.Generator("cpu").manual_seed(seed))
    wave = np.asarray(out.audios[0], dtype="float32")
    wave = wave / max(1e-6, float(np.abs(wave).max())) * 0.9
    return resample(wave, SFX_RATE)


def fit(wave, length: int, fade_in: int = AUDIO_RATE // 2, fade_out: int = AUDIO_RATE):
    """Loop (with a crossfade) or cut a sound to `length` samples, fading in and out."""
    import numpy as np
    if len(wave) == 0 or length <= 0:
        return np.zeros(max(length, 0), dtype="float32")
    out = wave.copy()
    cross = min(AUDIO_RATE, len(wave) // 3)
    while len(out) < length and cross > 0:
        ramp = np.linspace(0, 1, cross, dtype="float32")
        out[-cross:] = out[-cross:] * (1 - ramp) + wave[:cross] * ramp
        out = np.concatenate([out, wave[cross:]])
    out = np.pad(out, (0, max(0, length - len(out))))[:length]
    fi, fo = min(fade_in, length // 3), min(fade_out, length // 3)
    if fi:
        out[:fi] *= np.linspace(0, 1, fi, dtype="float32")
    if fo:
        out[-fo:] *= np.linspace(1, 0, fo, dtype="float32")
    return out


def duck(voice_track, rate: int = AUDIO_RATE):
    """0..1 per sample: how much someone is talking, smoothed, to turn music and effects down under it."""
    import numpy as np
    talking = (np.abs(voice_track) > 0.01).astype("float32")
    win = rate // 2
    return np.clip(np.convolve(talking, np.ones(win, dtype="float32") / win, mode="same") * 4, 0, 1)
