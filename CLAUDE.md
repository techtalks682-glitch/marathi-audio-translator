# Marathi Audio Translator

Translates English audio into Marathi speech, saved in the same file type as the input.
`PROJECT_HANDOFF.md` is the full specification. Do not redesign the source files.

## What the user expects in a Claude cloud session

When the user uploads or attaches an audio file (with or without any text), translate it
and send the Marathi file back. Do not ask for confirmation first.

1. If `.venv` is missing, create it:
   `python3.11 -m venv .venv && .venv/bin/pip install -q -r requirements.txt`
2. Run, from the repository root:

       mkdir -p output
       HF_HUB_DISABLE_XET=1 WSS_PROXY=$HTTPS_PROXY .venv/bin/python translate_cli.py "<uploaded file>" --output "output/<original name>_marathi.<same extension>"

   Add `--voice male` only if the user asks for the male voice (default is female).
   Drop any random prefix the upload system added to the file name.
3. Send the output file to the user, and mention anything clearly wrong in the translation.
   Do not commit audio files to the repository.

## Why the two variables are needed (cloud sandbox only)

- `HF_HUB_DISABLE_XET=1`: the Whisper model then downloads from hosts the environment allows.
- `WSS_PROXY=$HTTPS_PROXY`: edge-tts (aiohttp) otherwise ignores the sandbox proxy and the
  speech step fails with "Generating Marathi speech failed".

## Network hosts required

`huggingface.co`, `us.aws.cdn.hf.co`, `speech.platform.bing.com`, `translate.google.com`,
`translate.googleapis.com`, plus PyPI. If one is blocked, say so plainly.

## Quick check

    HF_HUB_DISABLE_XET=1 WSS_PROXY=$HTTPS_PROXY .venv/bin/python translate_cli.py sample.mp3 --output output/sample_marathi.mp3

Expect the transcript "Hello, the weather is nice today." and a Marathi translation in
Devanagari script.
