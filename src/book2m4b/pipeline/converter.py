"""Orquestador principal del pipeline de conversión EPUB/PDF a M4B."""

import asyncio
import hashlib
import re
import shutil
import threading
from pathlib import Path

from book2m4b.core.exceptions import ConversionCancelledError, ExtractionError
from book2m4b.core.models import Book, Chapter, ConversionConfig, ProgressCallback, ProgressEvent
from book2m4b.extractors.factory import create_extractor
from book2m4b.packaging.m4b_builder import build_m4b
from book2m4b.tts.factory import create_tts_engine
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg

# Longitud máxima aproximada de texto para generar el audio de vista previa rápida
_PREVIEW_MAX_CHARS = 350
_SENTENCE_END_RE = re.compile(r"[.!?…](?=\s|$)")


def _select_chapters(chapters: list[Chapter], selected_chapters: list[int] | None) -> list[Chapter]:
    """Filtra capítulos según índices 1-based y renumera consecutivamente para el M4B."""
    if selected_chapters is None:
        return list(chapters)

    if not selected_chapters:
        raise ExtractionError("La lista de capítulos seleccionados no puede estar vacía.")

    total = len(chapters)
    invalid = [idx for idx in selected_chapters if idx < 1 or idx > total]
    if invalid:
        raise ExtractionError(
            f"Índices de capítulo fuera de rango: {invalid}. "
            f"El libro contiene capítulos del 1 al {total}."
        )

    selected_set = set(selected_chapters)
    filtered = [ch for ch in chapters if ch.index in selected_set]
    if not filtered:
        raise ExtractionError("No se encontró ningún capítulo coincidente con la selección.")

    return [
        Chapter(index=new_idx, title=ch.title, text=ch.text)
        for new_idx, ch in enumerate(filtered, start=1)
    ]


def _build_preview_snippet(text: str, max_chars: int = _PREVIEW_MAX_CHARS) -> str:
    """Extrae los primeros ~350 caracteres respetando límites de oración o palabra."""
    cleaned = " ".join(text.split()).strip()
    if len(cleaned) <= max_chars:
        return cleaned

    candidate = cleaned[:max_chars]

    # Preferir cortar al final de una oración si existe después de un mínimo razonable
    last_sentence_end = -1
    for match in _SENTENCE_END_RE.finditer(candidate):
        if match.end() >= 120:
            last_sentence_end = match.end()
    if last_sentence_end != -1:
        return candidate[:last_sentence_end].strip()

    # Si no hay cierre de oración, cortar en el último espacio para no partir palabras
    last_space = candidate.rfind(" ")
    if last_space > 0:
        return candidate[:last_space].strip()
    return candidate.strip()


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
        chunk_current: int = 0,
        chunk_total: int = 0,
    ) -> None:
        """Emite un evento de progreso si existe un callback registrado."""
        if callback is not None:
            callback(
                ProgressEvent(
                    stage=stage,
                    current=current,
                    total=total,
                    message=message,
                    chunk_current=chunk_current,
                    chunk_total=chunk_total,
                )
            )

    @staticmethod
    def extract_book(
        input_path: Path,
        read_parentheses: bool = True,
        read_brackets: bool = False,
    ) -> Book:
        """Extrae metadatos y capítulos del libro sin ejecutar la síntesis de audio."""
        extractor = create_extractor(input_path)
        return extractor.extract(
            input_path,
            read_parentheses=read_parentheses,
            read_brackets=read_brackets,
        )

    @staticmethod
    async def generate_preview_async(
        config: ConversionConfig,
        preview_output: Path,
    ) -> Path:
        """Genera de forma asíncrona un MP3 rápido de muestra del primer capítulo seleccionado."""
        book = Book2M4BConverter.extract_book(
            config.input_path,
            read_parentheses=config.read_parentheses,
            read_brackets=config.read_brackets,
        )
        selected = _select_chapters(book.chapters, config.selected_chapters)
        snippet = _build_preview_snippet(selected[0].text, max_chars=_PREVIEW_MAX_CHARS)

        tts_engine = create_tts_engine(config=config)
        return await tts_engine.synthesize_text(snippet, preview_output)

    @staticmethod
    def generate_preview(
        config: ConversionConfig,
        preview_output: Path,
    ) -> Path:
        """Genera un MP3 de vista previa con los primeros ~350 caracteres del capítulo inicial."""
        return asyncio.run(
            Book2M4BConverter.generate_preview_async(
                config=config,
                preview_output=preview_output,
            )
        )

    def _get_temp_dir(self) -> Path:
        """Calcula una carpeta temporal dedicada y determinista para soportar reanudación."""
        chapters_key = (
            ",".join(str(i) for i in sorted(set(self.config.selected_chapters)))
            if self.config.selected_chapters is not None
            else "all"
        )
        sample_key = (
            str(self.config.voice_sample_path.resolve())
            if self.config.voice_sample_path is not None
            else "none"
        )
        key = (
            f"{self.config.input_path.resolve()}::{self.config.engine}::{self.config.voice}::"
            f"{self.config.rate}::{self.config.pitch}::{chapters_key}::"
            f"p={int(self.config.read_parentheses)}::b={int(self.config.read_brackets)}::"
            f"sample={sample_key}::lang={self.config.clone_language}::"
            f"exag={self.config.clone_exaggeration:.2f}"
        )
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
        return self.config.output_path.parent / f".book2m4b_temp_{digest}"

    @staticmethod
    def _check_cancelled(cancel_event: threading.Event | None) -> None:
        """Lanza `ConversionCancelledError` si el usuario solicitó cancelar."""
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelledError("Conversión cancelada por el usuario.")

    async def convert_async(
        self,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Ejecuta el pipeline completo de conversión de forma asíncrona."""
        self._check_cancelled(cancel_event)
        ffmpeg_paths = locate_ffmpeg()

        self._emit(progress_callback, "extraction", 0, 1, "Extrayendo contenido y metadatos...")
        extracted_book = self.extract_book(
            self.config.input_path,
            read_parentheses=self.config.read_parentheses,
            read_brackets=self.config.read_brackets,
        )
        self._check_cancelled(cancel_event)

        selected_chapters = _select_chapters(extracted_book.chapters, self.config.selected_chapters)
        book = Book(metadata=extracted_book.metadata, chapters=selected_chapters)

        self._emit(
            progress_callback,
            "extraction",
            1,
            1,
            f"Seleccionados {len(book.chapters)} de {len(extracted_book.chapters)} capítulos "
            f"de '{book.metadata.title}'.",
        )

        temp_dir = self._get_temp_dir()
        temp_dir.mkdir(parents=True, exist_ok=True)

        try:
            tts_engine = create_tts_engine(
                config=self.config,
                ffmpeg_path=ffmpeg_paths.ffmpeg,
            )
            chapter_audios = await tts_engine.synthesize_chapters(
                chapters=book.chapters,
                temp_dir=temp_dir,
                progress_callback=progress_callback,
                cancel_event=cancel_event,
            )

            self._check_cancelled(cancel_event)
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

    def convert(
        self,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Ejecuta el pipeline completo de forma síncrona."""
        return asyncio.run(
            self.convert_async(
                progress_callback=progress_callback,
                cancel_event=cancel_event,
            )
        )
