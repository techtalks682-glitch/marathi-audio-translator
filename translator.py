"""English audio -> Marathi audio pipeline.

Steps:
  1. ffmpeg decodes the uploaded file (any format) to 16 kHz mono WAV
  2. Whisper (faster-whisper, runs locally) transcribes the English speech
  3. Google Translate turns the English text into Marathi
  4. Microsoft Edge neural voices speak the Marathi text
  5. ffmpeg encodes the speech into the same format as the uploaded file
"""
from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

import edge_tts
import imageio_ffmpeg
import requests
from deep_translator import GoogleTranslator
from faster_whisper import WhisperModel

FFMPEG = shutil.which("ffmpeg") or imageio_ffmpeg.get_ffmpeg_exe()

VOICES = {
    "female": "mr-IN-AarohiNeural",
    "male": "mr-IN-ManoharNeural",
}

WHISPER_MODELS = ("base", "small", "medium")

_AAC = ["-c:a", "aac", "-b:a", "128k"]
_OPUS = ["-c:a", "libopus", "-b:a", "64k", "-ar", "48000"]
_VORBIS = ["-c:a", "libvorbis", "-q:a", "5"]
_MP3 = ["-c:a", "libmp3lame", "-b:a", "128k"]

# Encoder settings per output extension. Anything not listed here is left to
# ffmpeg, which picks the default encoder for that file extension.
OUTPUT_ARGS: dict[str, list[str]] = {
    ".mp3": _MP3,
    ".wav": ["-c:a", "pcm_s16le"],
    ".m4a": _AAC,
    ".m4b": _AAC,
    ".aac": _AAC,
    ".mp4": _AAC,
    ".mov": _AAC,
    ".3gp": _AAC,
    ".ogg": _VORBIS,
    ".oga": _VORBIS,
    ".opus": _OPUS,
    ".webm": _OPUS,
    ".flac": ["-c:a", "flac"],
    ".wma": ["-c:a", "wmav2", "-b:a", "128k"],
    ".aiff": ["-c:a", "pcm_s16be"],
    ".aif": ["-c:a", "pcm_s16be"],
    ".au": ["-c:a", "pcm_s16be"],
    ".caf": ["-c:a", "pcm_s16le"],
    ".amr": ["-c:a", "libopencore_amrnb", "-ar", "8000", "-ac", "1", "-b:a", "12.2k"],
    ".ac3": ["-c:a", "ac3", "-b:a", "192k", "-ar", "48000"],
    ".mp2": ["-c:a", "mp2", "-b:a", "128k"],
    ".mka": _VORBIS,
    ".mkv": _VORBIS,
    ".avi": _MP3,
}

Progress = Callable[[str, float], None]


class TranslationError(Exception):
    """An error whose message is safe to show to the user."""


_models: dict[str, WhisperModel] = {}
_model_lock = threading.Lock()


def _get_model(name: str) -> WhisperModel:
    with _model_lock:
        if name not in _models:
            _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
        return _models[name]


def _run_ffmpeg(args: list[str]) -> None:
    proc = subprocess.run(
        [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "ffmpeg failed")


def _retry(fn, attempts: int = 3):
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            if i == attempts - 1:
                raise
            time.sleep(1.5 * (i + 1))


def _chunk_text(text: str, limit: int = 1500) -> list[str]:
    """Group sentences into chunks no longer than `limit` characters."""
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        while len(sentence) > limit:  # one very long run-on sentence
            cut = sentence.rfind(" ", 0, limit)
            cut = cut if cut > 0 else limit
            if current:
                chunks.append(current)
                current = ""
            chunks.append(sentence[:cut])
            sentence = sentence[cut:].strip()
        if current and len(current) + len(sentence) + 1 > limit:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks


def decode_to_wav(src: Path, dst: Path) -> None:
    try:
        _run_ffmpeg(["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", str(dst)])
    except RuntimeError as exc:
        raise TranslationError(
            "This file could not be read as audio. It may be corrupted or not an audio file."
        ) from exc


def transcribe(wav: Path, model_name: str, progress: Progress) -> str:
    model = _get_model(model_name)
    segments, info = model.transcribe(str(wav), language="en", vad_filter=True)
    parts = []
    for seg in segments:
        parts.append(seg.text.strip())
        if info.duration:
            progress("Transcribing English speech", min(seg.end / info.duration, 1.0))
    text = " ".join(p for p in parts if p)
    if not text:
        raise TranslationError("No speech was detected in this audio file.")
    return text


def _google_translate(text: str) -> str:
    """Translate English to Marathi with Google's public translate endpoint."""
    resp = requests.post(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": "en", "tl": "mr", "dt": "t"},
        data={"q": text},
        timeout=30,
    )
    resp.raise_for_status()
    return "".join(piece[0] for piece in resp.json()[0] if piece and piece[0])


def _translate_chunk(text: str) -> str:
    try:
        return _retry(lambda: _google_translate(text))
    except Exception:  # fall back to the other Google endpoint
        return _retry(lambda: GoogleTranslator(source="en", target="mr").translate(text), 2)


def translate(chunks: list[str], progress: Progress) -> list[str]:
    out = []
    for i, chunk in enumerate(chunks):
        try:
            result = _translate_chunk(chunk)
        except Exception as exc:
            raise TranslationError(
                "Translation failed. Check your internet connection and try again."
            ) from exc
        out.append(result or "")
        progress("Translating to Marathi", (i + 1) / len(chunks))
    return [c for c in out if c.strip()]


def _speak(text: str, voice: str, dst: Path) -> None:
    """Save `text` as speech. Runs in its own thread so it also works inside
    notebooks such as Google Colab, which already have an event loop running."""
    errors: list[BaseException] = []

    def work() -> None:
        try:
            asyncio.run(edge_tts.Communicate(text, voice).save(str(dst)))
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    if errors:
        raise errors[0]


def synthesize(chunks: list[str], voice: str, workdir: Path, progress: Progress) -> list[Path]:
    parts = []
    for i, chunk in enumerate(chunks):
        part = workdir / f"part_{i:04d}.mp3"
        try:
            _retry(lambda: _speak(chunk, voice, part))
        except Exception as exc:
            raise TranslationError(
                "Generating Marathi speech failed. Check your internet connection and try again."
            ) from exc
        parts.append(part)
        progress("Generating Marathi speech", (i + 1) / len(chunks))
    return parts


def encode_like_input(parts: list[Path], workdir: Path, dst: Path) -> None:
    """Join the speech parts and encode them in the format given by dst's extension."""
    listing = workdir / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    source = ["-f", "concat", "-safe", "0", "-i", str(listing), "-vn"]
    ext = dst.suffix.lower()
    codec = OUTPUT_ARGS.get(ext, [])
    rate = [] if "-ar" in codec else ["-ar", "44100"]
    try:
        _run_ffmpeg([*source, *rate, *codec, str(dst)])
    except RuntimeError:
        try:  # let ffmpeg choose its own encoder for this extension
            _run_ffmpeg([*source, str(dst)])
        except RuntimeError as exc:
            raise TranslationError(
                f"The Marathi speech was created, but it could not be saved as a {ext} file."
            ) from exc


def translate_audio(
    src: Path,
    workdir: Path,
    voice: str = "female",
    model_name: str = "small",
    progress: Progress = lambda stage, fraction: None,
) -> dict:
    """Run the whole pipeline. Returns the output path plus both texts."""
    if not src.suffix:
        raise TranslationError("The file has no extension, so its audio type is unknown.")
    voice_id = VOICES.get(voice, VOICES["female"])
    if model_name not in WHISPER_MODELS:
        model_name = "small"

    progress("Reading audio file", 0.0)
    wav = workdir / "input_16k.wav"
    decode_to_wav(src, wav)

    progress("Transcribing English speech", 0.0)
    english = transcribe(wav, model_name, progress)

    progress("Translating to Marathi", 0.0)
    marathi_chunks = translate(_chunk_text(english), progress)
    if not marathi_chunks:
        raise TranslationError("Translation returned no text.")

    progress("Generating Marathi speech", 0.0)
    parts = synthesize(marathi_chunks, voice_id, workdir, progress)

    progress("Saving in the original format", 0.0)
    out = workdir / f"{src.stem}_marathi{src.suffix.lower()}"
    encode_like_input(parts, workdir, out)

    for p in [wav, *parts, workdir / "parts.txt"]:
        p.unlink(missing_ok=True)

    return {"output": out, "english": english, "marathi": " ".join(marathi_chunks)}
