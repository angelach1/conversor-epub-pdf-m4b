"""Orquestador principal del pipeline de conversión EPUB a M4B."""

import asyncio
import hashlib
import shutil
from pathlib import Path

from book2m4b.core.models import ConversionConfig, ProgressCallback, ProgressEvent
from book2m4b.extractors.factory import create_extractor
from book2m4b.packaging.m4b_builder import build_m4b
from book2m4b.tts.edge_engine import EdgeTTSEngine
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg


class Book2M4BConverter:
    """Coordina extracción, síntesis de voz y empaquetado M4B de forma desacoplada."""

    def __init__(self, config: ConversionConfig) -> None:
        self.config = config

    @staticmethod
    def _emit(
        callback: ProgressCallback | None,
        stage: str,
        current: int,
        total: int,
        message: str,
    ) -> None:
        """Emite un evento de progreso si existe un callback registrado."""
        if callback is not None:
            callback(ProgressEvent(stage=stage, current=current, total=total, message=message))

    def _get_temp_dir(self) -> Path:
        """Calcula una carpeta temporal dedicada y determinista para soportar reanudación."""
        key = f"{self.config.input_path.resolve()}::{self.config.voice}::{self.config.rate}"
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
        return self.config.output_path.parent / f".book2m4b_temp_{digest}"

    async def convert_async(
        self,
        progress_callback: ProgressCallback | None = None,
    ) -> Path:
        """Ejecuta el pipeline completo de conversión de forma asíncrona."""
        ffmpeg_paths = locate_ffmpeg()

        self._emit(progress_callback, "extraction", 0, 1, "Extrayendo contenido y metadatos...")
        extractor = create_extractor(self.config.input_path)
        book = extractor.extract(self.config.input_path)
        self._emit(
            progress_callback,
            "extraction",
            1,
            1,
            f"Extraídos {len(book.chapters)} capítulos de '{book.metadata.title}'.",
        )

        temp_dir = self._get_temp_dir()
        temp_dir.mkdir(parents=True, exist_ok=True)

        try:
            tts_engine = EdgeTTSEngine(
                config=self.config,
                ffmpeg_path=ffmpeg_paths.ffmpeg,
            )
            chapter_audios = await tts_engine.synthesize_chapters(
                chapters=book.chapters,
                temp_dir=temp_dir,
                progress_callback=progress_callback,
            )

            self._emit(progress_callback, "packaging", 0, 1, "Empaquetando audiolibro M4B...")
            output_path = build_m4b(
                book=book,
                chapter_audio_paths=chapter_audios,
                config=self.config,
                temp_dir=temp_dir,
                ffmpeg_path=ffmpeg_paths.ffmpeg,
                ffprobe_path=ffmpeg_paths.ffprobe,
            )
            self._emit(
                progress_callback,
                "packaging",
                1,
                1,
                f"Audiolibro generado: {output_path.name}",
            )
            return output_path
        finally:
            if not self.config.keep_temp and temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

    def convert(self, progress_callback: ProgressCallback | None = None) -> Path:
        """Ejecuta el pipeline completo de forma síncrona."""
        return asyncio.run(self.convert_async(progress_callback=progress_callback))
