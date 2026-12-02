"""Moving scenes for movies: a video model turns each painted scene into video where the characters act.

Image-to-video: the scene's picture is the first frame and a prompt says what the characters do. A scene
longer than one clip continues from the last frame of the clip before. Three engines (Settings →
`video_engine`, or *Animation* on the Create → Movie page):

  ltx   LTX-Video 2B 0.9.8 distilled (Lightricks). 768x448, 8 steps: about 35 s for a 5 s clip on the
        RTX 3080 Ti. Real motion but modest. Files in AiProjects\\.hf (install-video-maker.ps1, ~25 GB).
  wan   Wan 2.2 TI2V-5B (Wan-AI, Apache 2.0). More lifelike motion; slower. 832x480, 24 fps, up to 5 s
        per clip. ~34 GB in the video models folder (install-video-models.ps1).
  ltx2  LTX-2 19B (Lightricks, LTX-2 Community License). Video AND its sound in one go: ambience, effects
        and the characters speaking their lines with mouths that match. 768x512, 8 steps with the distilled
        LoRA. ~100 GB in the video models folder. Too big for 12 GB of graphics memory or 64 GB of RAM as it
        comes (bf16: 38 GB model + 24 GB Gemma 3 text encoder), so both are stored in 8-bit (fp8) and
        streamed to the graphics card block by block.

Everything must leave the graphics card first (wb_create.make_room): with a song server or MusicGen still
on it, LTX-Video spilled into shared memory and one scene took over 20 minutes.
"""
from __future__ import annotations

import gc
import math
import time
from dataclasses import dataclass
from pathlib import Path

import wb_create
from wb_settings import ROOT, Settings

FPS = 24
STRETCH = 1.2            # a clip may play up to 20 % slower to fill its scene


@dataclass
class Engine:
    key: str
    label: str
    about: str
    repo: str
    model: str           # name in the movie's credits


ENGINES = {
    "ltx": Engine("ltx", "LTX-Video 2B (fast)", "Real motion, about 35 s per 5 s clip; the people move modestly",
                  "Lightricks/LTX-Video", "LTX-Video 2B 0.9.8 distilled"),
    "wan": Engine("wan", "Wan 2.2 5B (lifelike)", "More natural, lifelike movement of people; several minutes per clip",
                  "Wan-AI/Wan2.2-TI2V-5B-Diffusers", "Wan 2.2 TI2V-5B"),
    "ltx2": Engine("ltx2", "LTX-2 19B (with sound, lip sync)",
                   "Makes each scene's sound too: the characters speak their lines with matching mouths, plus "
                   "ambience and effects. The slowest", "Lightricks/LTX-2", "LTX-2 19B (distilled)"),
}
MODEL = ENGINES["ltx"].model   # kept for older callers


def _settings(s: Settings | None) -> Settings:
    return s or wb_create._settings or Settings.load()


BEST_FIRST = ("ltx2", "wan", "ltx")   # compared on the same scene 2026-11-28: LTX-2 speaks the lines in sync


def engine_of(s: Settings | None = None) -> Engine:
    """The engine chosen in Settings, or with "auto" the best one installed (LTX-2, then Wan 2.2, then LTX 2B)."""
    key = getattr(_settings(s), "video_engine", "auto") or "auto"
    if key == "auto":
        key = next((k for k in BEST_FIRST if installed(k, s)[0]), "ltx")
    return ENGINES.get(key, ENGINES["ltx"])


def models_dir(s: Settings | None = None) -> Path:
    d = getattr(_settings(s), "video_models_dir", "")
    return Path(d) if d else ROOT / ".hf" / "hub"


# ---- LTX-Video 2B (the fast one) -----------------------------------------------------------------

LTX_BASE = "Lightricks/LTX-Video-0.9.5"                   # text encoder, tokenizer, scheduler
LTX_CKPT = "ltxv-2b-0.9.8-distilled.safetensors"
LTX_PATTERNS = ["text_encoder/*", "tokenizer/*", "scheduler/*", "model_index.json"]
CW, CH = 768, 448        # clip size: LTX needs multiples of 32; cropped to 16:9 when the movie is put together
MAX_CLIP = 241           # frames per clip (10 s)
TIMESTEPS = [1000, 993, 987, 981, 975, 909, 725, 421]   # the distilled model's schedule
NEGATIVE = ("worst quality, inconsistent motion, blurry, jittery, distorted, deformed face, extra limbs, "
            "morphing, flicker, text, watermark, still image, frozen, static people")
WAN_NEGATIVE = ("static, still picture, frozen, motionless, blurred details, subtitles, worst quality, low quality, "
                "JPEG artifacts, ugly, extra fingers, poorly drawn hands, poorly drawn faces, deformed, disfigured, "
                "fused fingers, messy background, three legs, many people in the background, walking backwards")
_pipe = None
_pipe_key = ""


def _hub_has(repo: str, files: list[str], cache: Path | None) -> bool:
    """Every file is in the cache; for a model folder ("transformer/") every weight shard its index names
    (the config files arrive first, so a download in progress must not count as installed)."""
    import json as _json

    from huggingface_hub import try_to_load_from_cache

    def got(f: str):
        p = try_to_load_from_cache(repo, f, cache_dir=str(cache) if cache else None)
        return p if isinstance(p, str) else None

    for f in files:
        if not f.endswith("/"):
            if not got(f):
                return False
            continue
        complete = bool(got(f + "diffusion_pytorch_model.safetensors") or got(f + "model.safetensors"))
        for index in ("diffusion_pytorch_model.safetensors.index.json", "model.safetensors.index.json"):
            p = got(f + index)  # LTX-2's text encoder lists two copies; only one is downloaded
            if p and not complete:
                shards = set(_json.loads(Path(p).read_text(encoding="utf-8"))["weight_map"].values())
                complete = all(got(f + sh) for sh in shards)
        if not complete:
            return False
    return True


def installed(engine: str | None = None, s: Settings | None = None) -> tuple[bool, str]:
    """Whether an engine's model is in its local cache (never downloads from here)."""
    key = engine or engine_of(s).key
    try:
        if key == "ltx":
            from huggingface_hub import hf_hub_download, snapshot_download
            snapshot_download(LTX_BASE, local_files_only=True, allow_patterns=LTX_PATTERNS)
            hf_hub_download("Lightricks/LTX-Video", LTX_CKPT, local_files_only=True)
            return True, ENGINES["ltx"].model
        cache = models_dir(s)
        if key == "wan" and _hub_has(ENGINES["wan"].repo, ["model_index.json", "transformer/", "text_encoder/",
                                                           "vae/"], cache):
            return True, ENGINES["wan"].model
        if key == "ltx2" and _hub_has(ENGINES["ltx2"].repo, ["model_index.json", "transformer/", "text_encoder/",
                                                             "connectors/", "vae/", "audio_vae/", "vocoder/", "latent_upsampler/",
                                                             "ltx-2-19b-distilled-lora-384.safetensors"], cache):
            return True, ENGINES["ltx2"].model
    except Exception:  # noqa: BLE001 - not downloaded (or hub missing)
        pass
    script = "install-video-maker.ps1" if key == "ltx" else "install-video-models.ps1"
    return False, f"{ENGINES.get(key, ENGINES['ltx']).label} is not installed: run {script} in AiProjects"


def ready(engine: str | None = None, s: Settings | None = None) -> tuple[bool, str]:
    ok, why = wb_create.cuda_ready()
    if not ok:
        return False, why
    return installed(engine, s)


def _load_ltx(emit):
    import torch
    from diffusers import AutoencoderKLLTXVideo, LTXConditionPipeline, LTXVideoTransformer3DModel
    from diffusers.utils import logging as dlog
    from huggingface_hub import hf_hub_download
    dlog.set_verbosity_error()  # the distilled schedule is given as timesteps; diffusers warns on every clip
    emit("Loading LTX-Video…")
    ckpt = hf_hub_download("Lightricks/LTX-Video", LTX_CKPT, local_files_only=True)
    transformer = LTXVideoTransformer3DModel.from_single_file(ckpt, torch_dtype=torch.bfloat16)
    vae = AutoencoderKLLTXVideo.from_single_file(ckpt, torch_dtype=torch.bfloat16)
    pipe = LTXConditionPipeline.from_pretrained(LTX_BASE, transformer=transformer, vae=vae,
                                                torch_dtype=torch.bfloat16, local_files_only=True)
    pipe.enable_model_cpu_offload()  # parts go to the graphics card only while they work
    pipe.vae.enable_tiling()         # decoding many frames at once would not fit in 12 GB otherwise
    pipe.set_progress_bar_config(disable=True)
    return pipe


def _load_wan(s: Settings, emit):
    import torch
    from diffusers import AutoencoderKLWan, WanImageToVideoPipeline
    emit("Loading Wan 2.2 (the first time takes a few minutes)…")
    cache = str(models_dir(s))
    repo = ENGINES["wan"].repo
    vae = AutoencoderKLWan.from_pretrained(repo, subfolder="vae", torch_dtype=torch.float32, cache_dir=cache,
                                           local_files_only=True)
    pipe = WanImageToVideoPipeline.from_pretrained(repo, vae=vae, torch_dtype=torch.bfloat16, cache_dir=cache,
                                                   local_files_only=True)
    # In bf16 the 5B transformer (10 GB) plus its working memory peaked at 14 GB on a 12 GB card: Windows spilled
    # it into shared memory and one 5 s clip took 3 h 41 min. In fp8 it is 5 GB; the decoder works in tiles.
    _fp8(pipe.transformer)
    pipe.enable_model_cpu_offload()
    pipe.vae.enable_tiling()
    pipe.set_progress_bar_config(disable=True)
    return pipe


def _fp8(module) -> None:
    """Keep a model's weights in 8-bit and compute in bf16: half the memory, little loss."""
    import torch
    from diffusers.hooks import apply_layerwise_casting
    apply_layerwise_casting(module, storage_dtype=torch.float8_e4m3fn, compute_dtype=torch.bfloat16,
                            skip_modules_pattern=["norm", "embed", "proj_in", "proj_out", "patchify", "scale_shift"])


def _load_ltx2(s: Settings, emit):
    """LTX-2 in pieces so it fits: the Gemma text encoder and the 19B transformer are loaded one at a
    time, the distilled LoRA is fused into the transformer, both are cast to fp8 and streamed to the
    graphics card block by block (group offload). Peak RAM about 50 GB, then about 32 GB."""
    import torch
    from diffusers import LTX2ImageToVideoPipeline, LTX2VideoTransformer3DModel
    from transformers import Gemma3ForConditionalGeneration
    cache, repo = str(models_dir(s)), ENGINES["ltx2"].repo
    emit("Loading LTX-2's text encoder (Gemma 3 12B)…")
    te = Gemma3ForConditionalGeneration.from_pretrained(repo, subfolder="text_encoder", torch_dtype=torch.bfloat16,
                                                        cache_dir=cache, local_files_only=True)
    # Only the decoder layers (nearly all of its 12B) in fp8: Gemma's scaled word embedding multiplies by its
    # own weight's dtype, which fails in fp8 ("mul_cuda not implemented for Float8_e4m3fn")
    for layers in [m for n, m in te.named_modules() if n.endswith("language_model.layers")] or [te]:
        _fp8(layers)
    gc.collect()
    emit("Loading LTX-2 (19B)…")
    tr = LTX2VideoTransformer3DModel.from_pretrained(repo, subfolder="transformer", torch_dtype=torch.bfloat16,
                                                     cache_dir=cache, local_files_only=True)
    pipe = LTX2ImageToVideoPipeline.from_pretrained(repo, text_encoder=te, transformer=tr, torch_dtype=torch.bfloat16,
                                                    cache_dir=cache, local_files_only=True)
    emit("Fusing LTX-2's 8-step distilled LoRA…")
    pipe.load_lora_weights(repo, weight_name="ltx-2-19b-distilled-lora-384.safetensors", adapter_name="distilled",
                           cache_dir=cache, local_files_only=True)
    pipe.fuse_lora(lora_scale=1.0)
    pipe.unload_lora_weights()
    gc.collect()
    _fp8(pipe.transformer)
    gc.collect()
    dev = torch.device("cuda")
    for m in (pipe.transformer, pipe.text_encoder):
        if hasattr(m, "enable_group_offload"):
            m.enable_group_offload(onload_device=dev, offload_device=torch.device("cpu"), offload_type="leaf_level",
                                   use_stream=True)
        else:
            from diffusers.hooks import apply_group_offloading
            apply_group_offloading(m, onload_device=dev, offload_device=torch.device("cpu"),
                                   offload_type="leaf_level", use_stream=True)
    for name in ("vae", "audio_vae", "vocoder", "connectors"):
        m = getattr(pipe, name, None)
        if m is not None:
            m.to(dev)
    if hasattr(pipe.vae, "enable_tiling"):
        pipe.vae.enable_tiling()
    pipe.set_progress_bar_config(disable=True)
    return pipe


def _load(emit, s: Settings | None = None, key: str | None = None):
    global _pipe, _pipe_key
    s = _settings(s)
    key = key or engine_of(s).key
    if _pipe is not None and _pipe_key != key:
        unload()
    if _pipe is None:
        _pipe = {"ltx": lambda: _load_ltx(emit), "wan": lambda: _load_wan(s, emit),
                 "ltx2": lambda: _load_ltx2(s, emit)}[key]()
        _pipe_key = key
    return _pipe


def unload() -> None:
    """Free the memory the model holds once a movie is done."""
    global _pipe, _pipe_key
    if _pipe is not None:
        _pipe, _pipe_key = None, ""
        gc.collect()
        try:
            import torch
            torch.cuda.empty_cache()
        except ImportError:
            pass


def _fit(img, w: int = CW, h: int = CH):
    """Crop and scale a picture to the clip size."""
    from PIL import Image
    img = img.convert("RGB")
    scale = max(w / img.width, h / img.height)
    img = img.resize((math.ceil(img.width * scale), math.ceil(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def _frames_for(seconds: float, step: int = 8, most: int = MAX_CLIP, least: int = 49) -> int:
    """LTX wants 8k+1 frames, Wan 4k+1."""
    n = max(least, min(most, math.ceil(seconds * FPS)))
    return (n - 1 + step - 1) // step * step + 1


def _to_pil(frames):
    from PIL import Image
    import numpy as np
    out = []
    for f in frames:
        if isinstance(f, Image.Image):
            out.append(f)
        else:
            a = np.asarray(f)
            if a.dtype != np.uint8:
                a = (np.clip(a, 0, 1) * 255).astype(np.uint8)
            out.append(Image.fromarray(a))
    return out


@dataclass
class Clip:
    frames: list                  # PIL frames
    audio: object = None          # float32 numpy (samples, channels) or None
    rate: int = 0


def animate(image, prompt: str, seconds: float, seed: int, emit=lambda m: None, s: Settings | None = None,
            engine: str | None = None) -> list:
    """Frames (PIL) for a scene `seconds` long, starting from `image`."""
    return animate_clip(image, prompt, seconds, seed, emit, s, engine).frames


def animate_clip(image, prompt: str, seconds: float, seed: int, emit=lambda m: None, s: Settings | None = None,
                 engine: str | None = None) -> Clip:
    """The scene as a Clip: frames, and with LTX-2 also its sound."""
    import torch
    s = _settings(s)
    key = engine or engine_of(s).key
    pipe = _load(emit, s, key)
    frames: list = []
    sound: list = []
    rate = 0
    start = image
    clip = 0
    # the movie spreads a scene's frames over its length, so up to STRETCH longer plays a little slower
    while len(frames) * STRETCH < seconds * FPS:
        clip += 1
        left = seconds - len(frames) / FPS
        t = time.time()
        gen = torch.Generator("cpu").manual_seed(seed + clip)
        if key == "ltx":
            from diffusers.pipelines.ltx.pipeline_ltx_condition import LTXVideoCondition
            out = pipe(conditions=[LTXVideoCondition(image=_fit(start), frame_index=0)], prompt=prompt,
                       negative_prompt=NEGATIVE, width=CW, height=CH, num_frames=_frames_for(left),
                       frame_rate=FPS, guidance_scale=1.0, timesteps=TIMESTEPS, decode_timestep=0.05,
                       decode_noise_scale=0.025, image_cond_noise_scale=0.0,
                       generator=torch.Generator("cuda").manual_seed(seed + clip)).frames[0]
        elif key == "wan":
            out = pipe(image=_fit(start, 832, 480), prompt=prompt, negative_prompt=WAN_NEGATIVE, height=480,
                       width=832, num_frames=_frames_for(left, 4, 121, 49), num_inference_steps=30,
                       guidance_scale=5.0, generator=gen).frames[0]
        else:  # ltx2: video and sound
            from diffusers.pipelines.ltx2.utils import DISTILLED_SIGMA_VALUES
            video, audio = pipe(image=_fit(start, 768, 512), prompt=prompt, negative_prompt=NEGATIVE,
                                width=768, height=512, num_frames=_frames_for(left, 8, 121, 49), frame_rate=FPS,
                                sigmas=DISTILLED_SIGMA_VALUES, guidance_scale=1.0, audio_guidance_scale=1.0,
                                stg_scale=0.0, audio_stg_scale=0.0, modality_scale=1.0, audio_modality_scale=1.0,
                                guidance_rescale=0.0, audio_guidance_rescale=0.0,
                                output_type="np", return_dict=False, generator=gen)
            out = video[0]
            a = audio[0].float().cpu().numpy()
            a = a.T if a.ndim == 2 and a.shape[0] <= 2 else a  # (channels, samples) -> (samples, channels)
            rate = int(pipe.vocoder.config.output_sampling_rate)
            sound.append(a if not frames else a[int(rate / FPS):])
        out = _to_pil(out)
        frames += out if not frames else out[1:]  # a follow-on clip's first frame repeats the last one
        # Give the graphics memory PyTorch keeps cached back after every clip. Without this LTX-2's first 5 s
        # clip took 2 min and every later one 8-10 min: the cache filled the card, so the next clip's working
        # memory spilled into slow shared memory.
        gc.collect()
        torch.cuda.empty_cache()
        start = out[-1]
        emit(f"…clip {clip}: {len(out)} frames in {time.time() - t:.0f} s")
    import numpy as np
    audio_all = np.concatenate(sound) if sound else None
    return Clip(frames[:max(1, round(seconds * FPS))], audio_all, rate)
