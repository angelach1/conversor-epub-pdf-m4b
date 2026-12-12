"""Modelos de dominio tipados para Book2M4B."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass(slots=True)
class BookMetadata:
    """Metadatos principales de un libro electrónico."""

    title: str
    author: str
    language: str
    cover_bytes: bytes | None = None
    cover_ext: str | None = None


@dataclass(slots=True)
class Chapter:
    """Representa un capítulo extraído con su orden y texto limpio."""

    index: int
    title: str
    text: str


@dataclass(slots=True)
class Book:
    """Libro completo compuesto por sus metadatos y lista de capítulos."""

    metadata: BookMetadata
    chapters: list[Chapter] = field(default_factory=list)


@dataclass(slots=True)
class ConversionConfig:
    """Configuración para el pipeline de conversión de libro a M4B.

    Motores TTS soportados en `engine`: `'edge'`, `'kokoro'` y `'chatterbox'`.
    """

    input_path: Path
    output_path: Path
    voice: str = "es-ES-AlvaroNeural"
    rate: str = "+0%"
    pitch: str = "+0Hz"
    bitrate: str = "64k"
    max_concurrency: int = 3
    keep_temp: bool = False
    selected_chapters: list[int] | None = None
    read_parentheses: bool = True
    read_brackets: bool = False
    engine: str = "edge"
    voice_sample_path: Path | None = None
    clone_language: str = "es"
    clone_exaggeration: float = 0.5


@dataclass(slots=True)
class ProgressEvent:
    """Evento de progreso emitido durante la conversión para desacoplar UI/CLI."""

    stage: str
    current: int
    total: int
    message: str
    chunk_current: int = 0
    chunk_total: int = 0


# Tipo de callback opcional para reportar progreso a CLI o GUI
ProgressCallback = Callable[[ProgressEvent], None]
