"""Motor de clonación de voz local basado en Chatterbox TTS (`chatterbox-tts`)."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any

import numpy as np

from book2m4b.core.exceptions import ConversionCancelledError, TTSError
from book2m4b.core.models import Chapter, ConversionConfig, ProgressCallback, ProgressEvent
from book2m4b.packaging.ffmpeg_runner import convert_wav_to_mp3, normalize_voice_sample
from book2m4b.tts.base_engine import BaseTTSEngine
from book2m4b.tts.chunker import chunk_text
from book2m4b.tts.kokoro_engine import rate_to_kokoro_speed
from book2m4b.utils.logger import get_logger

logger = get_logger(__name__)

# Idiomas principales soportados en la interfaz para Chatterbox Multilingual
CLONE_LANGUAGES: dict[str, str] = {
    "es": "es - Español",
    "en": "en - Inglés",
    "fr": "fr - Francés",
    "pt": "pt - Portugués",
    "it": "it - Italiano",
    "de": "de - Alemán",
}

SUPPORTED_SAMPLE_EXTENSIONS: tuple[str, ...] = (".wav", ".mp3", ".m4a")
DEFAULT_CLONE_CHUNK_CHARS = 450
_DEFAULT_SILENCE_SECONDS = 0.25

# Caché en memoria compartida entre capítulos y vistas previas para no recargar pesos
_MODEL_CACHE: dict[str, Any] = {}
_MODEL_LOCK = threading.Lock()


def clear_chatterbox_cache() -> None:
    """Limpia la caché en memoria del modelo Chatterbox (útil en pruebas o liberación de RAM)."""
    with _MODEL_LOCK:
        _MODEL_CACHE.clear()


def detect_compute_device() -> str:
    """Detecta automáticamente GPU NVIDIA (`cuda`) si está disponible o recurre a `cpu`."""
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def rate_to_atempo(rate: str) -> float:
    """Convierte la velocidad porcentual (`+10%`, `-15%`, `+0%`) a factor `atempo`."""
    return rate_to_kokoro_speed(rate)


def clamp_exaggeration(value: float) -> float:
    """Acota el nivel de expresividad de Chatterbox al rango válido `[0.25, 1.0]`."""
    return round(max(0.25, min(1.0, float(value))), 2)


def _waveform_to_numpy(wav: Any) -> np.ndarray:
    """Convierte un tensor de PyTorch o arreglo NumPy en un vector 1D `np.float32`."""
    if hasattr(wav, "detach"):
        arr = wav.detach().cpu().numpy()
    else:
        arr = np.asarray(wav)
    return np.asarray(arr, dtype=np.float32).reshape(-1)


def _check_cancelled(cancel_event: threading.Event | None) -> None:
    """Lanza `ConversionCancelledError` si se activó la cancelación cooperativa."""
    if cancel_event is not None and cancel_event.is_set():
        raise ConversionCancelledError("Conversión cancelada por el usuario.")


def _emit_progress(
    progress_callback: ProgressCallback | None,
    stage: str,
    current: int,
    total: int,
    message: str,
    chunk_current: int = 0,
    chunk_total: int = 0,
    cancel_event: threading.Event | None = None,
) -> None:
    """Emite un evento de progreso si existe callback y la conversión no fue cancelada."""
    if progress_callback is None:
        return
    if cancel_event is not None and cancel_event.is_set():
        return
    progress_callback(
        ProgressEvent(
            stage=stage,
            current=current,
            total=total,
            message=message,
            chunk_current=chunk_current,
            chunk_total=chunk_total,
        )
    )


class ChatterboxVoiceCloneEngine(BaseTTSEngine):
    """Motor local de clonación de voz usando `ChatterboxMultilingualTTS` y FFmpeg."""

    def __init__(
        self,
        config: ConversionConfig,
        max_chunk_chars: int = DEFAULT_CLONE_CHUNK_CHARS,
        ffmpeg_path: Path | None = None,
    ) -> None:
        super().__init__(config=config, ffmpeg_path=ffmpeg_path)
        self.max_chunk_chars = max(100, max_chunk_chars)

    def _validate_voice_sample(self) -> Path:
        """Verifica que la muestra de voz de referencia existe y contiene datos."""
        sample_path = self.config.voice_sample_path
        if sample_path is None:
            raise TTSError(
                "Debes seleccionar un archivo de muestra de voz válido (.wav, .mp3 o .m4a) "
                "para usar el motor de clonación Chatterbox."
            )
        if not sample_path.is_file() or sample_path.stat().st_size == 0:
            raise TTSError(
                f"El archivo de muestra de voz no existe o está vacío: '{sample_path}'."
            )
        return sample_path

    @staticmethod
    def _import_chatterbox() -> tuple[Any, Any]:
        """Importa de forma perezosa `ChatterboxMultilingualTTS` y `soundfile`."""
        try:
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS
        except ImportError as exc:
            raise TTSError(
                "Las dependencias de clonación de voz ('chatterbox-tts' y 'torch') no están "
                "instaladas. Instálalas con: pip install -r requirements-voice-clone.txt"
            ) from exc

        try:
            import soundfile as sf
        except ImportError as exc:
            raise TTSError(
                "No está instalado 'soundfile'. Instálalo con: pip install soundfile"
            ) from exc

        return ChatterboxMultilingualTTS, sf

    def _get_model(
        self,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Any, Any]:
        """Carga y cachea `ChatterboxMultilingualTTS` en `cuda` o `cpu`."""
        _check_cancelled(cancel_event)
        chatterbox_cls, sf = self._import_chatterbox()
        device = detect_compute_device()

        with _MODEL_LOCK:
            cached = _MODEL_CACHE.get(device)
            if cached is not None:
                return cached, sf

            logger.info("Cargando modelo ChatterboxMultilingualTTS en dispositivo '%s'", device)
            _emit_progress(
                progress_callback,
                stage="download",
                current=0,
                total=100,
                message=f"Cargando/descargando modelo Chatterbox en {device.upper()}...",
                cancel_event=cancel_event,
            )
            try:
                model = chatterbox_cls.from_pretrained(device=device)
            except Exception as exc:
                raise TTSError(
                    f"No se pudo cargar o descargar el modelo Chatterbox ({device}): {exc}"
                ) from exc

            _MODEL_CACHE[device] = model
            _emit_progress(
                progress_callback,
                stage="download",
                current=100,
                total=100,
                message=f"Modelo Chatterbox listo ({device.upper()}).",
                cancel_event=cancel_event,
            )
            return model, sf

    def _prepare_normalized_sample(self, work_dir: Path) -> Path:
        """Valida la muestra original y la normaliza a WAV mono 24 kHz en `work_dir`."""
        sample_path = self._validate_voice_sample()
        normalized_path = work_dir / "ref_normalized.wav"
        if normalized_path.is_file() and normalized_path.stat().st_size > 0:
            return normalized_path
        return normalize_voice_sample(
            input_path=sample_path,
            output_wav=normalized_path,
            sample_rate=24000,
            ffmpeg_path=self.ffmpeg_path,
        )

    def _synthesize_chunks_to_wav(
        self,
        chunks: list[str],
        wav_path: Path,
        normalized_ref: Path,
        chapter_index: int = 1,
        chapter_pos: int = 0,
        chapter_total: int = 1,
        chapter_title: str = "",
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Sintetiza fragmentos de texto imitando la muestra normalizada y genera un WAV."""
        model, sf = self._get_model(
            progress_callback=progress_callback,
            cancel_event=cancel_event,
        )

        lang = (self.config.clone_language or "es").strip().lower() or "es"
        exaggeration = clamp_exaggeration(self.config.clone_exaggeration)
        sample_rate = int(getattr(model, "sr", 24000))

        segments: list[np.ndarray] = []
        chunk_total = len(chunks)

        for chunk_idx, chunk in enumerate(chunks, start=1):
            _check_cancelled(cancel_event)
            try:
                wav = model.generate(
                    chunk,
                    audio_prompt_path=str(normalized_ref),
                    language_id=lang,
                    exaggeration=exaggeration,
                )
            except Exception as exc:
                raise TTSError(
                    f"Error de Chatterbox al sintetizar fragmento {chunk_idx}/{chunk_total}: {exc}"
                ) from exc

            arr = _waveform_to_numpy(wav)
            if arr.size > 0:
                segments.append(arr)
                if chunk_idx < chunk_total:
                    silence = np.zeros(int(sample_rate * _DEFAULT_SILENCE_SECONDS), dtype=np.float32)
                    segments.append(silence)

            _check_cancelled(cancel_event)
            if chunk_idx < chunk_total:
                _emit_progress(
                    progress_callback,
                    stage="tts",
                    current=chapter_pos,
                    total=chapter_total,
                    message=(
                        f"Capítulo {chapter_index}/{chapter_total}: {chapter_title} "
                        f"(fragmento {chunk_idx}/{chunk_total})"
                    ),
                    chunk_current=chunk_idx,
                    chunk_total=chunk_total,
                    cancel_event=cancel_event,
                )

        if not segments:
            raise TTSError("Chatterbox TTS no generó muestras de audio.")

        combined = np.concatenate(segments) if len(segments) > 1 else segments[0]
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(wav_path), combined, sample_rate)
        return wav_path

    def _synthesize_chapters_sync(
        self,
        chapters: list[Chapter],
        temp_dir: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[Path]:
        """Ejecución síncrona de la síntesis clonada capítulo por capítulo."""
        _check_cancelled(cancel_event)
        temp_dir.mkdir(parents=True, exist_ok=True)
        normalized_ref = self._prepare_normalized_sample(temp_dir)
        self._get_model(progress_callback=progress_callback, cancel_event=cancel_event)

        speed = rate_to_atempo(self.config.rate)
        total = len(chapters)
        ordered_paths: list[Path] = []

        for pos, chapter in enumerate(chapters):
            _check_cancelled(cancel_event)
            chapter_mp3 = temp_dir / f"chapter_{chapter.index:04d}.mp3"
            chunks = chunk_text(chapter.text, max_chars=self.max_chunk_chars)
            if not chunks:
                raise TTSError(f"El capítulo {chapter.index} ('{chapter.title}') no tiene texto.")

            chunk_total = len(chunks)
            if not (chapter_mp3.is_file() and chapter_mp3.stat().st_size > 0):
                chapter_wav = temp_dir / f"chapter_{chapter.index:04d}.wav"
                self._synthesize_chunks_to_wav(
                    chunks=chunks,
                    wav_path=chapter_wav,
                    normalized_ref=normalized_ref,
                    chapter_index=chapter.index,
                    chapter_pos=pos,
                    chapter_total=total,
                    chapter_title=chapter.title,
                    progress_callback=progress_callback,
                    cancel_event=cancel_event,
                )
                _check_cancelled(cancel_event)
                convert_wav_to_mp3(
                    wav_path=chapter_wav,
                    mp3_path=chapter_mp3,
                    bitrate="128k",
                    ffmpeg_path=self.ffmpeg_path,
                    speed=speed,
                )
                if not self.config.keep_temp:
                    chapter_wav.unlink(missing_ok=True)

            if not chapter_mp3.is_file() or chapter_mp3.stat().st_size == 0:
                raise TTSError(f"El archivo generado está vacío: {chapter_mp3.name}")

            ordered_paths.append(chapter_mp3)
            _emit_progress(
                progress_callback,
                stage="tts",
                current=pos + 1,
                total=total,
                message=(
                    f"Capítulo {chapter.index}/{total}: {chapter.title} "
                    f"(fragmento {chunk_total}/{chunk_total})"
                ),
                chunk_current=chunk_total,
                chunk_total=chunk_total,
                cancel_event=cancel_event,
            )

        return ordered_paths

    async def synthesize_chapters(
        self,
        chapters: list[Chapter],
        temp_dir: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[Path]:
        """Sintetiza todos los capítulos con voz clonada en un hilo trabajador."""
        return await asyncio.to_thread(
            self._synthesize_chapters_sync,
            chapters,
            temp_dir,
            progress_callback,
            cancel_event,
        )

    def _synthesize_text_sync(self, text: str, output_path: Path) -> Path:
        cleaned = text.strip()
        if not cleaned:
            raise TTSError("No hay texto disponible para generar la vista previa.")

        self._validate_voice_sample()
        speed = rate_to_atempo(self.config.rate)
        chunks = chunk_text(cleaned, max_chars=self.max_chunk_chars)

        work_dir = Path(tempfile.mkdtemp(prefix="book2m4b_clone_preview_"))
        try:
            normalized_ref = self._prepare_normalized_sample(work_dir)
            wav_path = work_dir / "preview.wav"
            self._synthesize_chunks_to_wav(
                chunks=chunks,
                wav_path=wav_path,
                normalized_ref=normalized_ref,
            )
            convert_wav_to_mp3(
                wav_path=wav_path,
                mp3_path=output_path,
                bitrate="128k",
                ffmpeg_path=self.ffmpeg_path,
                speed=speed,
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

        return output_path

    async def synthesize_text(self, text: str, output_path: Path) -> Path:
        """Sintetiza un fragmento de texto breve a MP3 usando la muestra de voz clonada."""
        return await asyncio.to_thread(self._synthesize_text_sync, text, output_path)
