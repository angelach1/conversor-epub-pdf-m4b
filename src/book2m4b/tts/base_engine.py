"""Interfaz base abstracta para los motores de síntesis de voz (TTS)."""

import threading
from abc import ABC, abstractmethod
from pathlib import Path

from book2m4b.core.models import Chapter, ConversionConfig, ProgressCallback


class BaseTTSEngine(ABC):
    """Clase base abstracta que unifica motores TTS en la nube y locales."""

    def __init__(
        self,
        config: ConversionConfig,
        ffmpeg_path: Path | None = None,
    ) -> None:
        self.config = config
        self.ffmpeg_path = ffmpeg_path

    @abstractmethod
    async def synthesize_chapters(
        self,
        chapters: list[Chapter],
        temp_dir: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[Path]:
        """Sintetiza todos los capítulos y devuelve las rutas a sus audios MP3 en orden."""
        raise NotImplementedError

    @abstractmethod
    async def synthesize_text(self, text: str, output_path: Path) -> Path:
        """Sintetiza un fragmento de texto breve a MP3 (usado para vista previa)."""
        raise NotImplementedError
