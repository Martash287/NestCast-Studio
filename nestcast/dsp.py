"""Compatibility shim re-exporting constants and the Auto Acoustic DSP Engine."""

from __future__ import annotations

from .acoustic_engine import (
    MAX_DELAY_MS,
    MAX_DELAY_SAMPLES,
    MAX_USER_DELAY_MS,
    SAMPLE_RATE,
    AcousticDspProcessor,
    AcousticEngineConfig,
)

# Backwards-compatible aliases
SpeakerDspConfig = AcousticEngineConfig
SpeakerDspProcessor = AcousticDspProcessor

__all__ = [
    "SAMPLE_RATE",
    "MAX_DELAY_MS",
    "MAX_USER_DELAY_MS",
    "MAX_DELAY_SAMPLES",
    "AcousticEngineConfig",
    "AcousticDspProcessor",
    "SpeakerDspConfig",
    "SpeakerDspProcessor",
]
