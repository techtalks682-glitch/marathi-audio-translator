# Marathi Audio Translator: project handoff

**Instructions for Claude:** this document is the complete specification and source code of a
working project. Recreate every file in the "Source files" section exactly as given, at the
paths shown, then follow "Setup and run" and "How to verify". Do not redesign it. Read
"Running in a cloud session" before starting anything, because it affects what will work.

## What the project does

The user provides an English audio file and receives the same content spoken in Marathi,
saved in the same file type as the input (MP3 in, MP3 out; WAV in, WAV out; and so on).
The output is named `<original name>_marathi.<same extension>`.

There are three ways to use it, all sharing one pipeline:

1. **Web page** (`app.py`, Flask, http://127.0.0.1:5055): upload a file, choose a Female or
   Male voice and an accuracy level, watch a progress bar, play and download the result, and
   read the English transcript and Marathi translation.
2. **Drop folders** (only while `app.py` is running): a file placed in
   `drop your english audio file here/` is translated into `your marathi audio file here/`.
   If a file fails, a text note explaining why is written to the output folder instead.
   Folder mode uses the voice in `FOLDER_VOICE` (default female).
3. **Command line** (`translate_cli.py`): `python translate_cli.py file.mp3 --voice male`.

## Pipeline (`translator.py`)

1. **Decode:** ffmpeg converts the input (any format it can read) to 16 kHz mono WAV.
2. **Transcribe:** faster-whisper runs locally on CPU (`int8`), language forced to English,
   voice-activity filter on. Models: `base` (fast), `small` (default), `medium` (accurate).
3. **Translate:** the transcript is split into chunks of at most 1500 characters on sentence
   boundaries and sent to Google's public endpoint
   `https://translate.googleapis.com/translate_a/single` (`client=gtx`, POST). If that fails,
   it falls back to `deep-translator`'s `GoogleTranslator`.
4. **Speak:** edge-tts with Microsoft neural voices `mr-IN-AarohiNeural` (female) and
   `mr-IN-ManoharNeural` (male). Each chunk becomes an MP3 part. The call runs in its own
   thread so it also works where an event loop is already running (notebooks).
5. **Encode:** ffmpeg joins the parts and encodes them using the extension of the input
   file. `OUTPUT_ARGS` maps each extension to encoder settings; unknown extensions are left
   to ffmpeg's default for that extension.

ffmpeg comes from the system if installed, otherwise from the `imageio-ffmpeg` package, so
nothing needs to be installed separately.

## Design decisions already made (keep them)

- The voice options are labelled only "Female" and "Male" in the page. Do not show the
  voice names.
- Output keeps the input file type and gets the `_marathi` suffix.
- One translation runs at a time (single-worker executor shared by web uploads and the
  folder watcher).
- User-facing errors are plain sentences raised as `TranslationError`.
- On the Mac, the Python environment and temporary files live in
  `~/Library/Application Support/Marathi Audio Translator/`, not in the project folder.
- `MAT_HOSTED=1` switches `app.py` to a hosted mode: temp files in `/tmp`, no drop folders,
  200 MB upload cap, no browser auto-open. `PORT` overrides the port.
- The Google `translate.google.com/m` endpoint (deep-translator's default) returned
  "too many requests" in testing, which is why the `gtx` endpoint is tried first.

## Known limits

- Internet is required for translation and speech. The transcript text (not the audio) is
  sent to Google and Microsoft.
- AMR input works, but AMR output fails with the `imageio-ffmpeg` build because it has no
  AMR encoder. A system ffmpeg with `libopencore_amrnb` would fix this.
- The Marathi audio is a new synthetic narration: mono, and not time-aligned with the
  original, so its length differs.
- Video files (MP4 and similar) return audio only in that container.
- Microsoft's speech service may refuse requests from cloud or data-centre addresses.

## What has been tested

- Web upload on macOS (Apple Silicon, Python 3.11) with a short English clip in MP3, WAV,
  M4A, OGG, OPUS, FLAC, WMA and AIFF: all returned Marathi speech in the same type.
- Drop-folder mode, including the error note for an unreadable file.
- Hosted mode (`MAT_HOSTED=1`) and the command-line tool, on the same Mac.
- Not tested: long recordings, Linux, any cloud host, and the page in a real browser
  (testing used the HTTP endpoints directly).

## Hosting history

- Google Drive cannot run the app; it only stores files.
- Hugging Face Spaces: Docker and Gradio Spaces on the free CPU need a paid PRO plan since
  July 2026, so this was dropped.
- The user chose to run it on their own computer. Free alternatives that were considered
  but not built: Streamlit Community Cloud, a Google Colab notebook.

## Running in a cloud session (Claude Code on the web)

- A cloud session is a temporary sandbox. A web server started there is not a permanent
  link the user can open later, and files vanish when the session ends unless they are
  committed to the repository.
- Outbound network access may be restricted. This project needs to reach
  `translate.googleapis.com`, `speech.platform.bing.com` (edge-tts), `huggingface.co`
  (first download of the Whisper model) and PyPI. If any are blocked, say so plainly instead
  of working around it; the user can change the environment's network settings.
- In a cloud session the practical way to use the project is `translate_cli.py` on audio
  files that are in the repository, then commit or hand back the output.

## Setup and run

    python3.11 -m venv .venv
    .venv/bin/pip install -r requirements.txt
    .venv/bin/python app.py                       # web page plus drop folders
    .venv/bin/python translate_cli.py sample.mp3  # command line

On the user's Mac, double-clicking `run.command` does the setup on first use and starts the
web page. Make it executable with `chmod +x run.command`.

## How to verify

1. Make a test clip. On macOS: `say -o sample.aiff "Hello, the weather is nice today."`
   Elsewhere, use any short English recording.
2. Run `python translate_cli.py sample.aiff`. Expect `sample_marathi.aiff`, an English
   transcript and a Marathi translation in Devanagari script.
3. Start `app.py`, POST the file to `/api/translate` (form fields `file`, `voice`, `model`),
   poll `/api/status/<job_id>` until `status` is `done`, then GET `/api/download/<job_id>`.

## File layout

    marathi audio translator/
      app.py                 web server, job tracking, drop-folder watcher
      translator.py          the audio pipeline
      translate_cli.py       command-line entry point
      templates/index.html   the web page
      requirements.txt
      run.command            macOS launcher
      drop your english audio file here/    created automatically
      your marathi audio file here/         created automatically

## Source files

### `requirements.txt`

````text
flask>=3.0
faster-whisper>=1.0
deep-translator>=1.11
edge-tts>=6.1
imageio-ffmpeg>=0.5
requests>=2.31
````

### `translator.py`

````python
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
````

### `app.py`

````python
"""Web app: upload an English audio file, get it back spoken in Marathi."""
from __future__ import annotations

import os
import shutil
import threading
import time
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

from translator import TranslationError, translate_audio

PORT = 5055
BASE = Path(__file__).parent
# HOSTED is set when the app runs on a web host instead of on the Mac.
HOSTED = os.environ.get("MAT_HOSTED") == "1"
if HOSTED:
    WORK = Path("/tmp/marathi-audio-translator")
else:
    # Temporary files stay on this Mac, outside the (possibly cloud-synced) app folder.
    WORK = Path.home() / "Library" / "Application Support" / "Marathi Audio Translator" / "work"
WORK.mkdir(parents=True, exist_ok=True)

# Folder mode: files dropped in INBOX are translated into OUTBOX.
INBOX = BASE / "drop your english audio file here"
OUTBOX = BASE / "your marathi audio file here"
if not HOSTED:
    INBOX.mkdir(exist_ok=True)
    OUTBOX.mkdir(exist_ok=True)
FOLDER_VOICE = "female"  # "female" or "male"
FOLDER_MODEL = "small"   # "base", "small" or "medium"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = (200 if HOSTED else 1024) * 1024 * 1024  # bytes

jobs: dict[str, dict] = {}
executor = ThreadPoolExecutor(max_workers=1)  # one translation at a time

# Each stage's share of the overall progress bar: (start, width)
STAGES = {
    "Reading audio file": (0.00, 0.03),
    "Transcribing English speech": (0.03, 0.57),
    "Translating to Marathi": (0.60, 0.10),
    "Generating Marathi speech": (0.70, 0.25),
    "Saving in the original format": (0.95, 0.05),
}


def clean_old_jobs(max_age_hours: float = 24) -> None:
    cutoff = time.time() - max_age_hours * 3600
    for d in WORK.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            jobs.pop(d.name, None)


def run_job(job_id: str, src: Path, voice: str, model: str) -> None:
    job = jobs[job_id]

    def progress(stage: str, fraction: float) -> None:
        start, width = STAGES.get(stage, (0, 0))
        job["stage"] = stage
        job["progress"] = round(start + width * fraction, 3)

    try:
        job["status"] = "running"
        result = translate_audio(src, src.parent, voice, model, progress)
        job.update(
            status="done",
            progress=1.0,
            stage="Done",
            output=str(result["output"]),
            filename=job["stem"] + "_marathi" + src.suffix.lower(),
            english=result["english"],
            marathi=result["marathi"],
        )
    except TranslationError as exc:
        job.update(status="error", error=str(exc))
    except Exception as exc:  # unexpected: show it, and log the details
        app.logger.exception("Job %s failed", job_id)
        job.update(status="error", error=f"Something went wrong: {exc}")


def is_ready(path: Path, sizes: dict) -> bool:
    """True once a dropped file has stopped growing (finished copying or syncing)."""
    try:
        size = path.stat().st_size
    except OSError:
        return False
    previous = sizes.get(path)
    sizes[path] = size
    return size > 0 and previous == size


def translate_dropped_file(src: Path, out: Path) -> None:
    jobdir = WORK / uuid.uuid4().hex
    jobdir.mkdir()
    error_note = OUTBOX / f"{src.name} - could not be translated.txt"
    try:
        copy = jobdir / f"input{src.suffix.lower()}"
        shutil.copyfile(src, copy)
        result = translate_audio(copy, jobdir, FOLDER_VOICE, FOLDER_MODEL)
        shutil.copyfile(result["output"], out)
        error_note.unlink(missing_ok=True)
        print(f"  Folder: {src.name} -> {out.name}")
    except Exception as exc:
        if not isinstance(exc, TranslationError):
            app.logger.exception("Folder file %s failed", src.name)
        error_note.write_text(
            f"{src.name} could not be translated.\n\n{exc}\n\n"
            "To try again, remove the file from the drop folder and put it back.\n",
            encoding="utf-8",
        )
        print(f"  Folder: {src.name} failed: {exc}")
    finally:
        shutil.rmtree(jobdir, ignore_errors=True)


def watch_folder(interval: float = 3.0) -> None:
    sizes: dict[Path, int] = {}
    attempted: set[tuple] = set()
    while True:
        try:
            for src in sorted(INBOX.iterdir()):
                if not src.is_file() or src.name.startswith((".", "~", "Icon")) or not src.suffix:
                    continue
                if src.suffix.lower() in (".tmp", ".part", ".crdownload", ".download", ".ini", ".txt"):
                    continue
                out = OUTBOX / f"{src.stem}_marathi{src.suffix.lower()}"
                if out.exists() or not is_ready(src, sizes):
                    continue
                key = (src.name, src.stat().st_size, src.stat().st_mtime)
                if key in attempted:
                    continue
                attempted.add(key)
                # Same single worker as the web page, so only one file runs at a time.
                executor.submit(translate_dropped_file, src, out).result()
        except Exception:
            app.logger.exception("Folder watcher error")
        time.sleep(interval)


@app.get("/")
def index():
    if HOSTED:
        return render_template("index.html", inbox=None, outbox=None)
    return render_template("index.html", inbox=INBOX.name, outbox=OUTBOX.name)


@app.post("/api/translate")
def start():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify(error="Please choose an audio file."), 400
    original = Path(file.filename)
    if not original.suffix:
        return jsonify(error="The file needs an extension such as .mp3 or .wav."), 400

    if HOSTED:
        clean_old_jobs(max_age_hours=2)
    job_id = uuid.uuid4().hex
    jobdir = WORK / job_id
    jobdir.mkdir()
    safe_stem = Path(secure_filename(original.name)).stem or "audio"
    src = jobdir / f"{safe_stem}{original.suffix.lower()}"
    file.save(src)

    jobs[job_id] = {
        "status": "queued",
        "stage": "Waiting to start",
        "progress": 0.0,
        "stem": original.stem,
    }
    executor.submit(
        run_job,
        job_id,
        src,
        request.form.get("voice", "female"),
        request.form.get("model", "small"),
    )
    return jsonify(job_id=job_id)


@app.get("/api/status/<job_id>")
def status(job_id: str):
    job = jobs.get(job_id)
    if not job:
        return jsonify(error="Unknown job. The app may have been restarted."), 404
    return jsonify({k: v for k, v in job.items() if k not in ("output", "stem")})


@app.get("/api/download/<job_id>")
def download(job_id: str):
    job = jobs.get(job_id)
    if not job or job.get("status") != "done":
        abort(404)
    return send_file(
        job["output"],
        as_attachment=request.args.get("inline") != "1",
        download_name=job["filename"],
    )


if __name__ == "__main__":
    clean_old_jobs()
    PORT = int(os.environ.get("PORT", PORT))
    url = f"http://127.0.0.1:{PORT}"
    print(f"\n  Marathi Audio Translator is running at {url}\n  Press Ctrl+C to stop.\n")
    if not HOSTED:
        print(f"  Watching folder: {INBOX}\n")
    if not HOSTED:
        threading.Thread(target=watch_folder, daemon=True).start()
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=PORT, threaded=True)
````

### `translate_cli.py`

````python
"""Command-line use, without the web page:

    python translate_cli.py path/to/english.mp3 [--voice female|male] [--model base|small|medium]

Writes path/to/english_marathi.mp3 (same type as the input) next to the input file.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

from translator import TranslationError, translate_audio


def main() -> int:
    parser = argparse.ArgumentParser(description="Translate English audio to Marathi audio.")
    parser.add_argument("audio", type=Path, help="English audio file (any common type)")
    parser.add_argument("--voice", choices=["female", "male"], default="female")
    parser.add_argument("--model", choices=["base", "small", "medium"], default="small")
    parser.add_argument("--output", type=Path, help="where to save (default: next to the input)")
    args = parser.parse_args()

    src = args.audio.expanduser().resolve()
    if not src.is_file():
        print(f"File not found: {src}", file=sys.stderr)
        return 1
    out = args.output or src.with_name(f"{src.stem}_marathi{src.suffix.lower()}")

    last = [None]

    def progress(stage: str, fraction: float) -> None:
        if stage != last[0]:
            last[0] = stage
            print(stage, flush=True)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        copy = tmp / f"input{src.suffix.lower()}"
        shutil.copyfile(src, copy)
        try:
            result = translate_audio(copy, tmp, args.voice, args.model, progress)
        except TranslationError as exc:
            print(f"Failed: {exc}", file=sys.stderr)
            return 1
        shutil.copyfile(result["output"], out)

    print(f"\nEnglish: {result['english']}\n\nMarathi: {result['marathi']}\n\nSaved: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
````

### `templates/index.html`

````html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Marathi Audio Translator</title>
<style>
  :root {
    --bg: #f6f3ee; --card: #ffffff; --ink: #1f1b16; --muted: #6f675d;
    --line: #e2dbd0; --accent: #c2410c; --accent-ink: #ffffff; --soft: #fdf1e7;
    --error: #b91c1c;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #17140f; --card: #211d17; --ink: #f1ebe2; --muted: #a59b8d;
      --line: #383127; --accent: #f97316; --accent-ink: #1a1108; --soft: #2c2218;
      --error: #f87171;
    }
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--ink);
    font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  }
  main { max-width: 680px; margin: 0 auto; padding: 48px 20px 64px; }
  h1 { font-size: 28px; margin: 0 0 4px; letter-spacing: -0.01em; }
  .sub { color: var(--muted); margin: 0 0 28px; }
  .card {
    background: var(--card); border: 1px solid var(--line);
    border-radius: 14px; padding: 24px; margin-bottom: 18px;
  }
  #drop {
    border: 2px dashed var(--line); border-radius: 12px; padding: 34px 16px;
    text-align: center; cursor: pointer; transition: border-color .15s, background .15s;
  }
  #drop:hover, #drop.over, #drop:focus-visible { border-color: var(--accent); background: var(--soft); outline: none; }
  #drop strong { display: block; font-size: 17px; }
  #drop span { color: var(--muted); font-size: 14px; }
  #drop .picked { color: var(--accent); font-weight: 600; word-break: break-all; }
  .row { display: flex; gap: 16px; margin-top: 18px; flex-wrap: wrap; }
  .row label { flex: 1 1 200px; font-size: 14px; color: var(--muted); }
  select {
    display: block; width: 100%; margin-top: 6px; padding: 10px 12px; font-size: 15px;
    color: var(--ink); background: var(--card); border: 1px solid var(--line); border-radius: 9px;
  }
  button, .btn {
    display: inline-block; border: 0; border-radius: 10px; padding: 12px 20px;
    font-size: 16px; font-weight: 600; cursor: pointer; text-decoration: none;
    background: var(--accent); color: var(--accent-ink);
  }
  button:disabled { opacity: .45; cursor: not-allowed; }
  #go { width: 100%; margin-top: 20px; }
  .bar { height: 10px; background: var(--line); border-radius: 99px; overflow: hidden; margin: 12px 0 6px; }
  .bar div { height: 100%; width: 0; background: var(--accent); transition: width .4s; }
  .stage { display: flex; justify-content: space-between; font-size: 14px; color: var(--muted); }
  .error { color: var(--error); font-weight: 600; }
  audio { width: 100%; margin: 14px 0; }
  h2 { font-size: 17px; margin: 0 0 4px; }
  h3 { font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 20px 0 6px; }
  .text {
    background: var(--soft); border-radius: 10px; padding: 12px 14px;
    max-height: 200px; overflow: auto; white-space: pre-wrap; font-size: 15px;
  }
  .actions { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  .link { background: none; color: var(--accent); padding: 12px 4px; }
  .note { font-size: 13px; color: var(--muted); }
  [hidden] { display: none !important; }
</style>
</head>
<body>
<main>
  <h1>Marathi Audio Translator</h1>
  <p class="sub">Upload English audio. Get the same file type back, spoken in Marathi.</p>

  <form class="card" id="form">
    <div id="drop" tabindex="0" role="button" aria-label="Choose an audio file">
      <strong id="dropTitle">Drop an audio file here</strong>
      <span id="dropHint">or click to browse. MP3, WAV, M4A, AAC, OGG, OPUS, FLAC, WMA, AIFF, AMR and more</span>
    </div>
    <input type="file" id="file" accept="audio/*,video/*,.mp3,.wav,.m4a,.aac,.ogg,.oga,.opus,.flac,.wma,.aiff,.aif,.amr,.3gp,.ac3,.mp2,.caf,.au,.mka,.webm,.mp4,.m4b" hidden>
    <div class="row">
      <label>Marathi voice
        <select id="voice">
          <option value="female">Female</option>
          <option value="male">Male</option>
        </select>
      </label>
      <label>Transcription accuracy
        <select id="model">
          <option value="base">Fast</option>
          <option value="small" selected>Balanced</option>
          <option value="medium">Most accurate (slow)</option>
        </select>
      </label>
    </div>
    <button id="go" type="submit" disabled>Translate to Marathi</button>
  </form>

  {% if inbox %}
  <p class="note" id="folderNote">You can also skip this page: put a file in the folder <b>{{ inbox }}</b> and the Marathi version appears in <b>{{ outbox }}</b> while the app is running.</p>
  {% endif %}

  <section class="card" id="progress" hidden>
    <h2>Working on it</h2>
    <div class="bar"><div id="fill"></div></div>
    <div class="stage"><span id="stage">Uploading</span><span id="pct">0%</span></div>
    <p class="note" id="firstRun">Long recordings take a while. Keep this page open until it finishes.</p>
  </section>

  <section class="card" id="failed" hidden>
    <p class="error" id="errorText"></p>
    <button type="button" class="again">Try again</button>
  </section>

  <section class="card" id="result" hidden>
    <h2>Your Marathi audio is ready</h2>
    <audio id="player" controls></audio>
    <p class="note" id="noPlay" hidden>Your browser cannot preview this file type, but the download will work in a media player.</p>
    <div class="actions">
      <a class="btn" id="download">Download</a>
      <button type="button" class="link again">Translate another file</button>
    </div>
    <h3>Marathi translation</h3>
    <div class="text" id="marathi" lang="mr"></div>
    <h3>English transcript</h3>
    <div class="text" id="english"></div>
  </section>
</main>

<script>
const $ = id => document.getElementById(id);
const drop = $('drop'), fileInput = $('file'), go = $('go');
let file = null, timer = null;

function pick(f) {
  if (!f) return;
  file = f;
  $('dropTitle').innerHTML = '';
  const name = document.createElement('span');
  name.className = 'picked';
  name.textContent = f.name;
  $('dropTitle').appendChild(name);
  $('dropHint').textContent = (f.size / 1048576).toFixed(1) + ' MB. Click to choose a different file';
  go.disabled = false;
}

drop.addEventListener('click', () => fileInput.click());
drop.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); } });
fileInput.addEventListener('change', () => pick(fileInput.files[0]));
['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => pick(e.dataTransfer.files[0]));

function show(id) {
  ['form', 'progress', 'failed', 'result'].forEach(s => $(s).hidden = s !== id);
}
function setProgress(stage, fraction) {
  $('stage').textContent = stage;
  $('pct').textContent = Math.round(fraction * 100) + '%';
  $('fill').style.width = (fraction * 100) + '%';
}
function fail(message) {
  clearInterval(timer);
  $('errorText').textContent = message;
  show('failed');
}

$('form').addEventListener('submit', async e => {
  e.preventDefault();
  if (!file) return;
  show('progress');
  setProgress('Uploading', 0);
  const body = new FormData();
  body.append('file', file);
  body.append('voice', $('voice').value);
  body.append('model', $('model').value);
  try {
    const res = await fetch('/api/translate', { method: 'POST', body });
    const data = await res.json();
    if (!res.ok) return fail(data.error || 'Upload failed.');
    timer = setInterval(() => poll(data.job_id), 1000);
  } catch (err) {
    fail('Could not reach the app. Is it still running?');
  }
});

async function poll(id) {
  let job;
  try {
    const res = await fetch('/api/status/' + id);
    job = await res.json();
    if (!res.ok) return fail(job.error || 'Lost track of this job.');
  } catch (err) {
    return fail('Could not reach the app. Is it still running?');
  }
  if (job.status === 'error') return fail(job.error);
  setProgress(job.stage, job.progress);
  if (job.status === 'done') {
    clearInterval(timer);
    const url = '/api/download/' + id;
    const player = $('player');
    $('noPlay').hidden = true;
    player.hidden = false;
    player.onerror = () => { player.hidden = true; $('noPlay').hidden = false; };
    player.src = url + '?inline=1';
    $('download').href = url;
    $('download').textContent = 'Download ' + job.filename;
    $('marathi').textContent = job.marathi;
    $('english').textContent = job.english;
    show('result');
  }
}

document.querySelectorAll('.again').forEach(b => b.addEventListener('click', () => {
  $('player').removeAttribute('src');
  show('form');
}));
</script>
</body>
</html>
````

### `run.command`

````bash
#!/bin/bash
# Double-click this file to start Marathi Audio Translator.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1  # keep Python cache files out of this folder

# Python packages live outside the app folder, so the folder stays small.
SUPPORT="$HOME/Library/Application Support/Marathi Audio Translator"
VENV="$SUPPORT/venv"
mkdir -p "$SUPPORT"

if [ ! -x "$VENV/bin/python" ]; then
  echo "First-time setup: installing dependencies (a few minutes)..."
  if command -v uv >/dev/null 2>&1; then
    uv venv --python 3.11 "$VENV" && uv pip install -r requirements.txt --python "$VENV/bin/python" || exit 1
  else
    python3 -m venv "$VENV" && "$VENV/bin/pip" install -r requirements.txt || exit 1
  fi
fi

exec "$VENV/bin/python" app.py
````
