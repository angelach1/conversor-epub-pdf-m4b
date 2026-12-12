"""Motor de síntesis de voz y segmentación de texto."""

from book2m4b.tts.base_engine import BaseTTSEngine
from book2m4b.tts.edge_engine import EdgeTTSEngine
from book2m4b.tts.factory import create_tts_engine
from book2m4b.tts.kokoro_engine import (
    DEFAULT_KOKORO_VOICE,
    KOKORO_VOICES,
    KokoroTTSEngine,
)

__all__ = [
    "BaseTTSEngine",
    "DEFAULT_KOKORO_VOICE",
    "EdgeTTSEngine",
    "KOKORO_VOICES",
    "KokoroTTSEngine",
    "create_tts_engine",
]
