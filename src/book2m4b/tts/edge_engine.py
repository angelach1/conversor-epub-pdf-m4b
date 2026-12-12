"""Motor de síntesis de voz asíncrono basado en Edge-TTS."""

import asyncio
import threading
from pathlib import Path
from typing import Awaitable, Callable

import edge_tts

from book2m4b.core.exceptions import ConversionCancelledError, TTSError
from book2m4b.core.models import Chapter, ConversionConfig, ProgressCallback, ProgressEvent
from book2m4b.packaging.ffmpeg_runner import concat_mp3_copy
from book2m4b.tts.base_engine import BaseTTSEngine
from book2m4b.tts.chunker import chunk_text
from book2m4b.utils.logger import get_logger

logger = get_logger(__name__)

# Callback interno para notificar el avance de cada fragmento sintetizado en un capítulo
_ChunkProgressCallback = Callable[[int, int], Awaitable[None]]


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    """Lanza `ConversionCancelledError` si el usuario solicitó cancelar la operación."""
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelledError("Conversión cancelada por el usuario.")


class EdgeTTSEngine(BaseTTSEngine):
    """Genera archivos MP3 por capítulo usando `edge_tts.Communicate` con reintentos."""

    def __init__(
        self,
        config: ConversionConfig,
        max_retries: int = 3,
        max_chunk_chars: int = 2800,
        ffmpeg_path: Path | None = None,
    ) -> None:
        super().__init__(config=config, ffmpeg_path=ffmpeg_path)
        self.max_retries = max(1, max_retries)
        self.max_chunk_chars = max_chunk_chars

    async def _synthesize_chunk(
        self,
        text: str,
        output_path: Path,
        semaphore: asyncio.Semaphore,
        overwrite: bool = False,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Sintetiza un fragmento de texto a MP3 con semáforo y backoff exponencial."""
        _check_cancelled(cancel_event)
        if not overwrite and output_path.is_file() and output_path.stat().st_size > 0:
            return output_path

        output_path.parent.mkdir(parents=True, exist_ok=True)
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            _check_cancelled(cancel_event)
            try:
                async with semaphore:
                    _check_cancelled(cancel_event)
                    communicate = edge_tts.Communicate(
                        text=text,
                        voice=self.config.voice,
                        rate=self.config.rate,
                        pitch=self.config.pitch,
                    )
                    await communicate.save(str(output_path))

                _check_cancelled(cancel_event)
                if output_path.is_file() and output_path.stat().st_size > 0:
                    return output_path

                raise TTSError(f"El archivo generado está vacío (0 bytes): {output_path.name}")
            except ConversionCancelledError:
                if output_path.is_file():
                    output_path.unlink(missing_ok=True)
                raise
            except Exception as exc:
                last_error = exc
                if output_path.is_file():
                    output_path.unlink(missing_ok=True)
                _check_cancelled(cancel_event)
                if attempt < self.max_retries:
                    delay = 2 ** (attempt - 1)
                    logger.warning(
                        "Reintento %d/%d para %s tras error: %s (espera %ds)",
                        attempt,
                        self.max_retries,
                        output_path.name,
                        exc,
                        delay,
                    )
                    await asyncio.sleep(delay)

        raise TTSError(
            f"Error al sintetizar '{output_path.name}' tras {self.max_retries} intentos: "
            f"{last_error}"
        ) from last_error

    async def synthesize_text(self, text: str, output_path: Path) -> Path:
        """Sintetiza un texto breve directamente a un archivo MP3 (usado para vista previa)."""
        cleaned = text.strip()
        if not cleaned:
            raise TTSError("No hay texto disponible para generar la vista previa.")

        semaphore = asyncio.Semaphore(1)
        return await self._synthesize_chunk(
            text=cleaned,
            output_path=output_path,
            semaphore=semaphore,
            overwrite=True,
        )

    async def _synthesize_chapter(
        self,
        chapter: Chapter,
        temp_dir: Path,
        semaphore: asyncio.Semaphore,
        on_chunk_done: _ChunkProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Path, int]:
        """Sintetiza todos los fragmentos de un capítulo y genera `chapter_XXXX.mp3`.

        Returns:
            Tupla `(ruta_mp3_capitulo, total_fragmentos)`.
        """
        _check_cancelled(cancel_event)
        chapter_mp3 = temp_dir / f"chapter_{chapter.index:04d}.mp3"
        chunks = chunk_text(chapter.text, max_chars=self.max_chunk_chars)
        if not chunks:
            raise TTSError(f"El capítulo {chapter.index} ('{chapter.title}') no tiene texto.")

        chunk_total = len(chunks)

        # Reutilizar si ya existe un archivo válido para soportar reanudación
        if chapter_mp3.is_file() and chapter_mp3.stat().st_size > 0:
            return chapter_mp3, chunk_total

        if chunk_total == 1:
            await self._synthesize_chunk(
                chunks[0],
                chapter_mp3,
                semaphore,
                cancel_event=cancel_event,
            )
            return chapter_mp3, 1

        chunk_paths: list[Path] = []
        chunk_completed = 0
        chunk_lock = asyncio.Lock()

        async def _run_chunk(idx: int, chunk_str: str, target_path: Path) -> None:
            nonlocal chunk_completed
            await self._synthesize_chunk(
                chunk_str,
                target_path,
                semaphore,
                cancel_event=cancel_event,
            )
            async with chunk_lock:
                chunk_completed += 1
                # Emitir progreso intermedio por fragmento; el último se reporta al terminar el capítulo
                if on_chunk_done is not None and chunk_completed < chunk_total:
                    await on_chunk_done(chunk_completed, chunk_total)

        tasks = []
        for idx, chunk in enumerate(chunks, start=1):
            chunk_path = temp_dir / f"chapter_{chapter.index:04d}_part_{idx:04d}.mp3"
            chunk_paths.append(chunk_path)
            tasks.append(_run_chunk(idx, chunk, chunk_path))

        await asyncio.gather(*tasks)
        _check_cancelled(cancel_event)

        list_path = temp_dir / f"chapter_{chapter.index:04d}_concat.txt"
        concat_mp3_copy(
            chunk_paths=chunk_paths,
            output_path=chapter_mp3,
            list_path=list_path,
            ffmpeg_path=self.ffmpeg_path,
        )

        # Limpiar fragmentos intermedios si no se conserva la carpeta temporal
        if not self.config.keep_temp:
            for chunk_path in chunk_paths:
                chunk_path.unlink(missing_ok=True)
            list_path.unlink(missing_ok=True)

        return chapter_mp3, chunk_total

    async def synthesize_chapters(
        self,
        chapters: list[Chapter],
        temp_dir: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[Path]:
        """Sintetiza todos los capítulos respetando la concurrencia configurada."""
        _check_cancelled(cancel_event)
        temp_dir.mkdir(parents=True, exist_ok=True)
        semaphore = asyncio.Semaphore(max(1, self.config.max_concurrency))
        total = len(chapters)
        results: list[Path | None] = [None] * total
        completed = 0
        lock = asyncio.Lock()

        async def _run_one(pos: int, chapter: Chapter) -> None:
            nonlocal completed

            async def _on_chunk_progress(chunk_current: int, chunk_total: int) -> None:
                async with lock:
                    if progress_callback is not None and not (
                        cancel_event is not None and cancel_event.is_set()
                    ):
                        progress_callback(
                            ProgressEvent(
                                stage="tts",
                                current=completed,
                                total=total,
                                message=(
                                    f"Capítulo {chapter.index}/{total}: {chapter.title} "
                                    f"(fragmento {chunk_current}/{chunk_total})"
                                ),
                                chunk_current=chunk_current,
                                chunk_total=chunk_total,
                            )
                        )

            audio_path, chunk_total = await self._synthesize_chapter(
                chapter=chapter,
                temp_dir=temp_dir,
                semaphore=semaphore,
                on_chunk_done=_on_chunk_progress,
                cancel_event=cancel_event,
            )
            results[pos] = audio_path
            async with lock:
                completed += 1
                if progress_callback is not None and not (
                    cancel_event is not None and cancel_event.is_set()
                ):
                    progress_callback(
                        ProgressEvent(
                            stage="tts",
                            current=completed,
                            total=total,
                            message=(
                                f"Capítulo {chapter.index}/{total}: {chapter.title} "
                                f"(fragmento {chunk_total}/{chunk_total})"
                            ),
                            chunk_current=chunk_total,
                            chunk_total=chunk_total,
                        )
                    )

        await asyncio.gather(*(_run_one(i, ch) for i, ch in enumerate(chapters)))
        _check_cancelled(cancel_event)

        # Verificar integridad de la lista ordenada
        ordered_paths: list[Path] = []
        for path in results:
            if path is None or not path.is_file() or path.stat().st_size == 0:
                raise TTSError("Falta un archivo de capítulo sintetizado o está vacío.")
            ordered_paths.append(path)
        return ordered_paths
