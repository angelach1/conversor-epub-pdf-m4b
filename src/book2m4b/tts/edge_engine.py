"""Motor de síntesis de voz asíncrono basado en Edge-TTS."""

import asyncio
from pathlib import Path

import edge_tts

from book2m4b.core.exceptions import TTSError
from book2m4b.core.models import Chapter, ConversionConfig, ProgressCallback, ProgressEvent
from book2m4b.packaging.ffmpeg_runner import concat_mp3_copy
from book2m4b.tts.chunker import chunk_text
from book2m4b.utils.logger import get_logger

logger = get_logger(__name__)


class EdgeTTSEngine:
    """Genera archivos MP3 por capítulo usando `edge_tts.Communicate` con reintentos."""

    def __init__(
        self,
        config: ConversionConfig,
        max_retries: int = 3,
        max_chunk_chars: int = 2800,
        ffmpeg_path: Path | None = None,
    ) -> None:
        self.config = config
        self.max_retries = max(1, max_retries)
        self.max_chunk_chars = max_chunk_chars
        self.ffmpeg_path = ffmpeg_path

    async def _synthesize_chunk(
        self,
        text: str,
        output_path: Path,
        semaphore: asyncio.Semaphore,
    ) -> Path:
        """Sintetiza un fragmento de texto a MP3 con semáforo y backoff exponencial."""
        if output_path.is_file() and output_path.stat().st_size > 0:
            return output_path

        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                async with semaphore:
                    communicate = edge_tts.Communicate(
                        text=text,
                        voice=self.config.voice,
                        rate=self.config.rate,
                        pitch=self.config.pitch,
                    )
                    await communicate.save(str(output_path))

                if output_path.is_file() and output_path.stat().st_size > 0:
                    return output_path

                raise TTSError(f"El archivo generado está vacío (0 bytes): {output_path.name}")
            except Exception as exc:
                last_error = exc
                if output_path.is_file():
                    output_path.unlink(missing_ok=True)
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

    async def _synthesize_chapter(
        self,
        chapter: Chapter,
        temp_dir: Path,
        semaphore: asyncio.Semaphore,
    ) -> Path:
        """Sintetiza todos los fragmentos de un capítulo y genera `chapter_XXXX.mp3`."""
        chapter_mp3 = temp_dir / f"chapter_{chapter.index:04d}.mp3"

        # Reutilizar si ya existe un archivo válido para soportar reanudación
        if chapter_mp3.is_file() and chapter_mp3.stat().st_size > 0:
            return chapter_mp3

        chunks = chunk_text(chapter.text, max_chars=self.max_chunk_chars)
        if not chunks:
            raise TTSError(f"El capítulo {chapter.index} ('{chapter.title}') no tiene texto.")

        if len(chunks) == 1:
            await self._synthesize_chunk(chunks[0], chapter_mp3, semaphore)
            return chapter_mp3

        chunk_paths: list[Path] = []
        tasks = []
        for idx, chunk in enumerate(chunks, start=1):
            chunk_path = temp_dir / f"chapter_{chapter.index:04d}_part_{idx:04d}.mp3"
            chunk_paths.append(chunk_path)
            tasks.append(self._synthesize_chunk(chunk, chunk_path, semaphore))

        await asyncio.gather(*tasks)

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

        return chapter_mp3

    async def synthesize_chapters(
        self,
        chapters: list[Chapter],
        temp_dir: Path,
        progress_callback: ProgressCallback | None = None,
    ) -> list[Path]:
        """Sintetiza todos los capítulos respetando la concurrencia configurada."""
        temp_dir.mkdir(parents=True, exist_ok=True)
        semaphore = asyncio.Semaphore(max(1, self.config.max_concurrency))
        total = len(chapters)
        results: list[Path | None] = [None] * total
        completed = 0
        lock = asyncio.Lock()

        async def _run_one(pos: int, chapter: Chapter) -> None:
            nonlocal completed
            audio_path = await self._synthesize_chapter(chapter, temp_dir, semaphore)
            results[pos] = audio_path
            async with lock:
                completed += 1
                if progress_callback is not None:
                    progress_callback(
                        ProgressEvent(
                            stage="tts",
                            current=completed,
                            total=total,
                            message=f"Capítulo {chapter.index}/{total}: {chapter.title}",
                        )
                    )

        await asyncio.gather(*(_run_one(i, ch) for i, ch in enumerate(chapters)))

        # Verificar integridad de la lista ordenada
        ordered_paths: list[Path] = []
        for path in results:
            if path is None or not path.is_file() or path.stat().st_size == 0:
                raise TTSError("Falta un archivo de capítulo sintetizado o está vacío.")
            ordered_paths.append(path)
        return ordered_paths
