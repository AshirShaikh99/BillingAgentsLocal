"""Optional native local TTS → PCM WAV → offline STT smoke check."""

import argparse
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from invoice_workspace.voice import speak, transcribe

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--output", default="benchmarks/results/voice-smoke.json")
    args = parser.parse_args()
    started = time.perf_counter()
    reference = "Explain this invoice"
    try:
        audio, mime = speak(reference)
        with tempfile.TemporaryDirectory(prefix="invoice-voice-check-") as root:
            source = Path(root) / "speech.aiff"
            target = Path(root) / "speech.wav"
            source.write_bytes(audio)
            subprocess.run(
                [
                    "/usr/bin/afconvert",
                    "-f",
                    "WAVE",
                    "-d",
                    "LEI16@16000",
                    "-c",
                    "1",
                    str(source),
                    str(target),
                ],
                check=True,
                capture_output=True,
                timeout=30,
            )
            result = transcribe(target.read_bytes(), args.model)

        def normalize(text):
            return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()

        report = {
            "passed": normalize(result["text"]) == normalize(reference),
            "reference": reference,
            "transcript": result["text"],
            "language": result["language"],
            "tts_mime": mime,
            "model_revision": Path(args.model).name,
            "scope": "One synthetic local TTS/STT utterance; not representative voice accuracy or navigation evaluation.",
        }
    except Exception as exc:
        report = {"passed": False, "error": str(exc)}
    report["seconds"] = time.perf_counter() - started
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
