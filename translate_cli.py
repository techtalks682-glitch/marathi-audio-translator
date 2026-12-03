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
