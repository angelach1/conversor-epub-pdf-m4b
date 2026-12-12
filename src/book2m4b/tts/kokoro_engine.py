"""Motor de síntesis de voz local (offline) basado en Kokoro ONNX."""

from __future__ import annotations

import asyncio
import re
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

from book2m4b.core.exceptions import ConversionCancelledError, TTSError
from book2m4b.core.models import Chapter, ConversionConfig, ProgressCallback, ProgressEvent
from book2m4b.packaging.ffmpeg_runner import convert_wav_to_mp3
from book2m4b.tts.base_engine import BaseTTSEngine
from book2m4b.tts.chunker import chunk_text
from book2m4b.utils.logger import get_logger

logger = get_logger(__name__)

# Voz local por defecto en español
DEFAULT_KOKORO_VOICE = "ef_dora"

# Archivos oficiales de Kokoro v1.0 (thewh1teagle/kokoro-onnx)
KOKORO_MODEL_FILENAME = "kokoro-v1.0.onnx"
KOKORO_VOICES_FILENAME = "voices-v1.0.bin"
KOKORO_MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/"
    "model-files-v1.0/kokoro-v1.0.onnx"
)
KOKORO_VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/"
    "model-files-v1.0/voices-v1.0.bin"
)

# Catálogo de voces principales de Kokoro v1.0 con descripción e idioma
KOKORO_VOICES: dict[str, dict[str, str]] = {
    "ef_dora": {"label": "Dora (Español - Mujer)", "lang": "es", "locale": "es-ES", "gender": "Female"},
    "em_alex": {"label": "Alex (Español - Hombre)", "lang": "es", "locale": "es-ES", "gender": "Male"},
    "em_santa": {"label": "Santa (Español - Hombre)", "lang": "es", "locale": "es-ES", "gender": "Male"},
    "af_heart": {"label": "Heart (Inglés EE. UU. - Mujer)", "lang": "en-us", "locale": "en-US", "gender": "Female"},
    "af_bella": {"label": "Bella (Inglés EE. UU. - Mujer)", "lang": "en-us", "locale": "en-US", "gender": "Female"},
    "af_sarah": {"label": "Sarah (Inglés EE. UU. - Mujer)", "lang": "en-us", "locale": "en-US", "gender": "Female"},
    "af_nicole": {"label": "Nicole (Inglés EE. UU. - Mujer)", "lang": "en-us", "locale": "en-US", "gender": "Female"},
    "am_michael": {"label": "Michael (Inglés EE. UU. - Hombre)", "lang": "en-us", "locale": "en-US", "gender": "Male"},
    "am_adam": {"label": "Adam (Inglés EE. UU. - Hombre)", "lang": "en-us", "locale": "en-US", "gender": "Male"},
    "bf_emma": {"label": "Emma (Inglés R. U. - Mujer)", "lang": "en-gb", "locale": "en-GB", "gender": "Female"},
    "bm_george": {"label": "George (Inglés R. U. - Hombre)", "lang": "en-gb", "locale": "en-GB", "gender": "Male"},
    "ff_siwis": {"label": "Siwis (Francés - Mujer)", "lang": "fr-fr", "locale": "fr-FR", "gender": "Female"},
    "if_sara": {"label": "Sara (Italiano - Mujer)", "lang": "it", "locale": "it-IT", "gender": "Female"},
    "im_nicola": {"label": "Nicola (Italiano - Hombre)", "lang": "it", "locale": "it-IT", "gender": "Male"},
    "pf_dora": {"label": "Dora (Portugués BR - Mujer)", "lang": "pt-br", "locale": "pt-BR", "gender": "Female"},
    "pm_alex": {"label": "Alex (Portugués BR - Hombre)", "lang": "pt-br", "locale": "pt-BR", "gender": "Male"},
}

_RATE_PERCENT_RE = re.compile(r"^\s*([+-]?\d+(?:\.\d+)?)\s*%?\s*$")

_PREFIX_TO_LANG: dict[str, str] = {
    "ef": "es",
    "em": "es",
    "af": "en-us",
    "am": "en-us",
    "bf": "en-gb",
    "bm": "en-gb",
    "ff": "fr-fr",
    "fm": "fr-fr",
    "if": "it",
    "im": "it",
    "pf": "pt-br",
    "pm": "pt-br",
    "jf": "ja",
    "jm": "ja",
    "zf": "cmn",
    "zm": "cmn",
    "hf": "hi",
    "hm": "hi",
}

_DOWNLOAD_CHUNK_BYTES = 256 * 1024
_DEFAULT_SILENCE_SECONDS = 0.25


def rate_to_kokoro_speed(rate: str) -> float:
    """Convierte una velocidad en porcentaje (`+10%`, `-15%`, `+0%`) a multiplicador de Kokoro."""
    match = _RATE_PERCENT_RE.match(rate or "")
    if not match:
        return 1.0
    percent = float(match.group(1))
    speed = 1.0 + (percent / 100.0)
    return round(max(0.5, min(2.0, speed)), 3)


def detect_kokoro_lang(voice: str) -> str:
    """Determina el código de idioma `lang` esperado por Kokoro según el identificador de voz."""
    normalized = (voice or "").strip().lower()
    if normalized in KOKORO_VOICES:
        return KOKORO_VOICES[normalized]["lang"]
    prefix = normalized.split("_", 1)[0]
    return _PREFIX_TO_LANG.get(prefix, "en-us")


def default_kokoro_models_dir() -> Path:
    """Devuelve la carpeta estándar `assets/models/kokoro` donde se almacenan los modelos ONNX."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "assets" / "models" / "kokoro"
    # <repo>/src/book2m4b/tts/kokoro_engine.py -> <repo>/assets/models/kokoro
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "assets" / "models" / "kokoro"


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
    """Emite un evento de progreso si hay callback registrado y no se canceló."""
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


class KokoroTTSEngine(BaseTTSEngine):
    """Motor de síntesis de voz local offline basado en `kokoro-onnx` y `soundfile`."""

    def __init__(
        self,
        config: ConversionConfig,
        max_chunk_chars: int = 800,
        ffmpeg_path: Path | None = None,
        models_dir: Path | None = None,
    ) -> None:
        super().__init__(config=config, ffmpeg_path=ffmpeg_path)
        self.max_chunk_chars = max(100, max_chunk_chars)
        self.models_dir = models_dir or default_kokoro_models_dir()
        self._kokoro: Any = None

    @staticmethod
    def _import_runtime_deps() -> tuple[Any, Any]:
        """Importa de forma perezosa `kokoro_onnx.Kokoro` y `soundfile`."""
        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise TTSError(
                "No está instalado 'kokoro-onnx'. Instálalo con: pip install kokoro-onnx soundfile"
            ) from exc

        try:
            import soundfile as sf
        except ImportError as exc:
            raise TTSError(
                "No está instalado 'soundfile'. Instálalo con: pip install soundfile"
            ) from exc

        return Kokoro, sf

    def _download_file(
        self,
        url: str,
        target_path: Path,
        label: str,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        """Descarga un archivo de modelo de forma segura usando un archivo temporal `.part`."""
        _check_cancelled(cancel_event)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        part_path = target_path.with_name(f"{target_path.name}.part")
        if part_path.exists():
            part_path.unlink(missing_ok=True)

        logger.info("Descargando modelo Kokoro %s desde %s", target_path.name, url)
        _emit_progress(
            progress_callback,
            stage="download",
            current=0,
            total=100,
            message=f"Descargando {label} ({target_path.name})...",
            cancel_event=cancel_event,
        )

        request = urllib.request.Request(url, headers={"User-Agent": "Book2M4B/0.4"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                total_header = response.headers.get("Content-Length")
                total_bytes = int(total_header) if total_header and total_header.isdigit() else 0
                downloaded = 0
                last_pct = -1

                with part_path.open("wb") as out_file:
                    while True:
                        _check_cancelled(cancel_event)
                        block = response.read(_DOWNLOAD_CHUNK_BYTES)
                        if not block:
                            break
                        out_file.write(block)
                        downloaded += len(block)

                        if total_bytes > 0:
                            pct = min(100, int(downloaded * 100 / total_bytes))
                            if pct != last_pct and (pct % 5 == 0 or pct == 100):
                                last_pct = pct
                                mb_done = downloaded / (1024 * 1024)
                                mb_total = total_bytes / (1024 * 1024)
                                _emit_progress(
                                    progress_callback,
                                    stage="download",
                                    current=pct,
                                    total=100,
                                    message=(
                                        f"Descargando {label}: {mb_done:.1f}/{mb_total:.1f} MB ({pct}%)"
                                    ),
                                    cancel_event=cancel_event,
                                )

            if not part_path.is_file() or part_path.stat().st_size == 0:
                raise TTSError(f"La descarga de '{target_path.name}' resultó vacía.")

            part_path.replace(target_path)
            _emit_progress(
                progress_callback,
                stage="download",
                current=100,
                total=100,
                message=f"Modelo descargado: {target_path.name}",
                cancel_event=cancel_event,
            )
        except ConversionCancelledError:
            part_path.unlink(missing_ok=True)
            raise
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            part_path.unlink(missing_ok=True)
            raise TTSError(
                f"No se pudo descargar el modelo Kokoro '{target_path.name}'. "
                f"Comprueba tu conexión a internet para esta primera descarga o coloca el archivo "
                f"manualmente en '{self.models_dir}'. Detalle: {exc}"
            ) from exc

    def ensure_model_files(
        self,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Path, Path]:
        """Garantiza que existan `kokoro-v1.0.onnx` y `voices-v1.0.bin` en `self.models_dir`."""
        model_path = self.models_dir / KOKORO_MODEL_FILENAME
        voices_path = self.models_dir / KOKORO_VOICES_FILENAME

        if not (model_path.is_file() and model_path.stat().st_size > 0):
            self._download_file(
                url=KOKORO_MODEL_URL,
                target_path=model_path,
                label="modelo Kokoro v1.0",
                progress_callback=progress_callback,
                cancel_event=cancel_event,
            )

        if not (voices_path.is_file() and voices_path.stat().st_size > 0):
            self._download_file(
                url=KOKORO_VOICES_URL,
                target_path=voices_path,
                label="voces Kokoro v1.0",
                progress_callback=progress_callback,
                cancel_event=cancel_event,
            )

        return model_path, voices_path

    def _get_kokoro(
        self,
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> tuple[Any, Any]:
        """Inicializa (una sola vez) la instancia de `Kokoro` y devuelve `(kokoro, soundfile)`."""
        kokoro_cls, sf = self._import_runtime_deps()
        if self._kokoro is None:
            model_path, voices_path = self.ensure_model_files(
                progress_callback=progress_callback,
                cancel_event=cancel_event,
            )
            _check_cancelled(cancel_event)
            try:
                self._kokoro = kokoro_cls(str(model_path), str(voices_path))
            except Exception as exc:
                raise TTSError(
                    f"No se pudo inicializar el modelo local Kokoro ONNX: {exc}"
                ) from exc
        return self._kokoro, sf

    def _resolve_voice_and_params(self) -> tuple[str, float, str]:
        """Resuelve la voz, velocidad numérica e idioma para Kokoro."""
        voice = (self.config.voice or "").strip()
        if not voice or "-" in voice and voice not in KOKORO_VOICES:
            # Si llega una voz tipo Edge-TTS (con guiones, ej. es-ES-AlvaroNeural), usar fallback local
            voice = DEFAULT_KOKORO_VOICE
        speed = rate_to_kokoro_speed(self.config.rate)
        lang = detect_kokoro_lang(voice)
        return voice, speed, lang

    def _synthesize_chunks_to_wav(
        self,
        chunks: list[str],
        wav_path: Path,
        voice: str,
        speed: float,
        lang: str,
        chapter_index: int = 1,
        chapter_pos: int = 0,
        chapter_total: int = 1,
        chapter_title: str = "",
        progress_callback: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Sintetiza una lista de fragmentos con Kokoro y escribe un único WAV en disco."""
        kokoro, sf = self._get_kokoro(
            progress_callback=progress_callback,
            cancel_event=cancel_event,
        )

        segments: list[np.ndarray] = []
        sample_rate = 24000
        chunk_total = len(chunks)

        for chunk_idx, chunk in enumerate(chunks, start=1):
            _check_cancelled(cancel_event)
            try:
                samples, sr = kokoro.create(
                    chunk,
                    voice=voice,
                    speed=speed,
                    lang=lang,
                )
            except Exception as exc:
                raise TTSError(
                    f"Error de Kokoro TTS al sintetizar fragmento {chunk_idx}/{chunk_total}: {exc}"
                ) from exc

            sample_rate = int(sr)
            arr = np.asarray(samples, dtype=np.float32).reshape(-1)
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
            raise TTSError("Kokoro TTS no generó muestras de audio.")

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
        """Ejecución síncrona de la síntesis local capítulo por capítulo."""
        _check_cancelled(cancel_event)
        temp_dir.mkdir(parents=True, exist_ok=True)
        voice, speed, lang = self._resolve_voice_and_params()

        # Garantizar descarga/carga del modelo antes de iterar los capítulos
        self._get_kokoro(progress_callback=progress_callback, cancel_event=cancel_event)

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
                    voice=voice,
                    speed=speed,
                    lang=lang,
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
        """Sintetiza todos los capítulos en un hilo trabajador sin bloquear el bucle asyncio."""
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

        voice, speed, lang = self._resolve_voice_and_params()
        chunks = chunk_text(cleaned, max_chars=self.max_chunk_chars)
        wav_path = output_path.with_suffix(".wav")
        try:
            self._synthesize_chunks_to_wav(
                chunks=chunks,
                wav_path=wav_path,
                voice=voice,
                speed=speed,
                lang=lang,
            )
            convert_wav_to_mp3(
                wav_path=wav_path,
                mp3_path=output_path,
                bitrate="128k",
                ffmpeg_path=self.ffmpeg_path,
            )
        finally:
            wav_path.unlink(missing_ok=True)
        return output_path

    async def synthesize_text(self, text: str, output_path: Path) -> Path:
        """Sintetiza un fragmento de texto breve a MP3 para vista previa."""
        return await asyncio.to_thread(self._synthesize_text_sync, text, output_path)
