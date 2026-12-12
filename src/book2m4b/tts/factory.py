"""Fábrica de motores TTS según la configuración seleccionada."""

from pathlib import Path

from book2m4b.core.exceptions import TTSError
from book2m4b.core.models import ConversionConfig
from book2m4b.tts.base_engine import BaseTTSEngine
from book2m4b.tts.edge_engine import EdgeTTSEngine
from book2m4b.tts.kokoro_engine import KokoroTTSEngine
from book2m4b.tts.voice_clone_engine import ChatterboxVoiceCloneEngine


def create_tts_engine(
    config: ConversionConfig,
    ffmpeg_path: Path | None = None,
) -> BaseTTSEngine:
    """Devuelve la instancia de motor TTS (`edge`, `kokoro` o `chatterbox`) correspondiente."""
    engine_name = (config.engine or "edge").strip().lower()
    if engine_name == "edge":
        return EdgeTTSEngine(config=config, ffmpeg_path=ffmpeg_path)
    if engine_name == "kokoro":
        return KokoroTTSEngine(config=config, ffmpeg_path=ffmpeg_path)
    if engine_name == "chatterbox":
        return ChatterboxVoiceCloneEngine(config=config, ffmpeg_path=ffmpeg_path)
    raise TTSError(
        f"Motor TTS no soportado: '{config.engine}'. "
        "Opciones válidas: 'edge', 'kokoro', 'chatterbox'."
    )
