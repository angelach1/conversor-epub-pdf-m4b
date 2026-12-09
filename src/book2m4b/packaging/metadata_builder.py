"""Generación del archivo ffmetadata.txt con capítulos y metadatos globales."""

from pathlib import Path

from book2m4b.core.exceptions import PackagingError
from book2m4b.core.models import Book
from book2m4b.packaging.ffmpeg_runner import get_audio_duration_ms


def escape_ffmetadata(value: str) -> str:
    """Escapa caracteres especiales según la especificación de ffmetadata de FFmpeg."""
    cleaned = value.replace("\r\n", "\n").replace("\r", "\n")
    # El orden importa: primero '\', luego '=', ';', '#' y saltos de línea
    cleaned = cleaned.replace("\\", "\\\\")
    cleaned = cleaned.replace("=", "\\=")
    cleaned = cleaned.replace(";", "\\;")
    cleaned = cleaned.replace("#", "\\#")
    cleaned = cleaned.replace("\n", "\\\n")
    return cleaned


def build_ffmetadata(
    book: Book,
    chapter_audio_paths: list[Path],
    output_path: Path,
    ffprobe_path: Path | None = None,
) -> Path:
    """Genera `ffmetadata.txt` en formato `;FFMETADATA1` con tiempos exactos por capítulo."""
    if len(book.chapters) != len(chapter_audio_paths):
        raise PackagingError(
            "La cantidad de capítulos no coincide con los archivos de audio generados."
        )

    lines: list[str] = [
        ";FFMETADATA1",
        f"title={escape_ffmetadata(book.metadata.title)}",
        f"artist={escape_ffmetadata(book.metadata.author)}",
        f"album={escape_ffmetadata(book.metadata.title)}",
        f"album_artist={escape_ffmetadata(book.metadata.author)}",
        "genre=Audiobook",
        "",
    ]

    current_ms = 0
    for chapter, audio_path in zip(book.chapters, chapter_audio_paths):
        duration_ms = get_audio_duration_ms(audio_path, ffprobe_path=ffprobe_path)
        start_ms = current_ms
        end_ms = current_ms + duration_ms
        current_ms = end_ms

        lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={start_ms}",
                f"END={end_ms}",
                f"title={escape_ffmetadata(chapter.title)}",
                "",
            ]
        )

    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path
