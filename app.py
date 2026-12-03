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
