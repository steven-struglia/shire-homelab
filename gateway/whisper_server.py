#!/usr/bin/env python3
"""Minimal OpenAI-compatible Whisper STT server (/v1/audio/transcriptions).

Built on faster-whisper (CTranslate2). Supports CUDA (RTX 4080) or CPU fallback
via WHISPER_DEVICE=cuda|cpu|auto so it can run alongside Qwen4/Flux without
VRAM contention when needed.

Usage:
  uvicorn gateway.whisper_server:app --host 127.0.0.1 --port 8002
"""
from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from faster_whisper import WhisperModel

MODEL_NAME = os.environ.get("WHISPER_MODEL", "large-v3-turbo")
DEVICE = os.environ.get("WHISPER_DEVICE", "auto")
COMPUTE_TYPE = os.environ.get("WHISPER_COMPUTE_TYPE", "int8_float16" if DEVICE == "cuda" else "int8")
API_KEY = os.environ.get("WHISPER_API_KEY", "").strip()
DOWNLOAD_ROOT = os.environ.get("WHISPER_MODELS_DIR", str(Path.home() / "models" / "whisper"))

app = FastAPI(title="homelab-whisper-stt")
_model: WhisperModel | None = None


def get_model() -> WhisperModel:
    global _model
    if _model is None:
        Path(DOWNLOAD_ROOT).mkdir(parents=True, exist_ok=True)
        _model = WhisperModel(
            MODEL_NAME,
            device=DEVICE,
            compute_type=COMPUTE_TYPE,
            download_root=DOWNLOAD_ROOT,
        )
    return _model


def check_auth(authorization: str | None):
    if not API_KEY:
        return
    if not authorization or authorization.strip() != f"Bearer {API_KEY}":
        raise HTTPException(status_code=401, detail="Invalid API key")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "model": MODEL_NAME,
        "device": DEVICE,
        "compute_type": COMPUTE_TYPE,
        "loaded": _model is not None,
    }


@app.post("/v1/audio/transcriptions")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form(default=MODEL_NAME),
    language: str | None = Form(default=None),
    prompt: str | None = Form(default=None),
    authorization: str | None = Header(default=None),
):
    check_auth(authorization)
    suffix = Path(file.filename or "audio.wav").suffix or ".wav"
    data = await file.read()
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
        tmp.write(data)
        tmp.flush()
        t0 = time.perf_counter()
        segments, info = get_model().transcribe(
            tmp.name,
            language=language or None,
            initial_prompt=prompt or None,
            vad_filter=True,
        )
        text = " ".join(s.text.strip() for s in segments if s.text.strip()).strip()
        elapsed = round(time.perf_counter() - t0, 2)
    return {
        "text": text,
        "language": info.language,
        "duration_s": round(info.duration, 2),
        "elapsed_s": elapsed,
    }
