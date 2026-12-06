"""Optional offline voice. Never uses browser/cloud speech recognition services."""

import io
import multiprocessing as mp
import subprocess
import sys
import tempfile
import wave
from pathlib import Path


def decode_pcm(filename):
    """Decode the supported PCM WAV contract without compressed-media dependencies."""
    from math import gcd

    import numpy as np
    from scipy.signal import resample_poly

    with wave.open(str(filename), "rb") as source:
        channels = source.getnchannels()
        rate = source.getframerate()
        if source.getsampwidth() != 2 or channels not in {1, 2} or rate <= 0:
            raise ValueError("Expected 16-bit mono/stereo PCM")
        audio = (
            np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
            .astype(np.float32)
            .reshape(-1, channels)
            .mean(axis=1)
            / 32768.0
        )
    if rate != 16000:
        divisor = gcd(rate, 16000)
        audio = resample_poly(audio, 16000 // divisor, rate // divisor)
    return audio.astype(np.float32)


def _transcribe(pipe, filename, model_path):
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel(
            model_path, device="cpu", compute_type="int8", local_files_only=True
        )
        segments, info = model.transcribe(
            decode_pcm(filename), beam_size=1, vad_filter=True
        )
        pipe.send(
            {
                "text": " ".join(s.text.strip() for s in segments),
                "language": info.language,
            }
        )
    except BaseException as exc:
        pipe.send({"error": str(exc)})
    finally:
        pipe.close()


def transcribe(content, model_path, timeout=90):
    if not model_path or not Path(model_path).is_dir():
        raise ValueError("Configure an existing local Whisper model directory")
    try:
        with wave.open(io.BytesIO(content)) as candidate:
            if candidate.getframerate() <= 0:
                raise ValueError("Invalid audio sample rate")
    except (wave.Error, EOFError) as exc:
        raise ValueError("Provide a valid PCM WAV recording") from exc
    with tempfile.TemporaryDirectory(prefix="invoice-voice-") as directory:
        path = Path(directory) / "input.wav"
        path.write_bytes(content)
        with wave.open(str(path)) as audio:
            if (
                audio.getnchannels() not in {1, 2}
                or audio.getsampwidth() != 2
                or audio.getframerate() > 48000
                or audio.getnframes() / audio.getframerate() > 60
            ):
                raise ValueError(
                    "Provide a 16-bit PCM WAV file up to 60 seconds, mono/stereo, at most 48 kHz"
                )
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe(duplex=False)
        process = ctx.Process(
            target=_transcribe, args=(child, str(path), model_path), daemon=True
        )
        try:
            process.start()
        except BaseException:
            parent.close()
            child.close()
            raise
        child.close()
        try:
            if not parent.poll(timeout):
                raise TimeoutError("Transcription exceeded its time budget")
            result = parent.recv()
            if "error" in result:
                raise RuntimeError(result["error"])
            return result
        finally:
            process.join(timeout=1)
            if process.is_alive():
                process.terminate()
            process.join(timeout=3)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            parent.close()


def speak(text, piper_model=None):
    with tempfile.TemporaryDirectory(prefix="folio-speech-") as directory:
        if piper_model:
            if not Path(piper_model).is_file():
                raise ValueError("Piper model does not exist")
            path = Path(directory) / "speech.wav"
            subprocess.run(
                ["piper", "--model", piper_model, "--output_file", str(path)],
                input=text,
                text=True,
                capture_output=True,
                check=True,
                timeout=60,
            )
            mime = "audio/wav"
        elif sys.platform == "darwin":
            path = Path(directory) / "speech.aiff"
            subprocess.run(
                ["/usr/bin/say", "-o", str(path), "--", text],
                capture_output=True,
                check=True,
                timeout=60,
            )
            mime = "audio/aiff"
        else:
            raise ValueError(
                "Configure a local Piper voice model for text-to-speech on this platform"
            )
        return path.read_bytes(), mime
