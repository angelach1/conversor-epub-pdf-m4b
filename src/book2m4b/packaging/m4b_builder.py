"""Ensamblador final del audiolibro en formato M4B mediante FFmpeg."""

from pathlib import Path

from book2m4b.core.exceptions import PackagingError
from book2m4b.core.models import Book, ConversionConfig
from book2m4b.packaging.ffmpeg_runner import run_ffmpeg, write_concat_list
from book2m4b.packaging.metadata_builder import build_ffmetadata


def build_m4b(
    book: Book,
    chapter_audio_paths: list[Path],
    config: ConversionConfig,
    temp_dir: Path,
    ffmpeg_path: Path | None = None,
    ffprobe_path: Path | None = None,
) -> Path:
    """Ensambla los audios por capítulo, metadatos y portada en un archivo `.m4b`."""
    if not chapter_audio_paths:
        raise PackagingError("No hay archivos de audio para empaquetar en M4B.")

    temp_dir.mkdir(parents=True, exist_ok=True)
    concat_list_path = write_concat_list(chapter_audio_paths, temp_dir / "concat_list.txt")
    ffmetadata_path = build_ffmetadata(
        book=book,
        chapter_audio_paths=chapter_audio_paths,
        output_path=temp_dir / "ffmetadata.txt",
        ffprobe_path=ffprobe_path,
    )

    cover_path: Path | None = None
    if book.metadata.cover_bytes:
        cover_path = temp_dir / "cover.jpg"
        cover_path.write_bytes(book.metadata.cover_bytes)

    output_path = config.output_path
    output_path.parent.mkdir(parents=True, exist_ok=True)

    args: list[str] = [
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_list_path),
        "-i",
        str(ffmetadata_path),
    ]

    if cover_path is not None:
        args.extend(["-i", str(cover_path)])
        args.extend(
            [
                "-map",
                "0:a",
                "-map",
                "2:v",
                "-c:v",
                "mjpeg",
                "-disposition:v:0",
                "attached_pic",
            ]
        )
    else:
        args.extend(["-map", "0:a"])

    args.extend(
        [
            "-map_metadata",
            "1",
            "-c:a",
            "aac",
            "-b:a",
            config.bitrate,
            "-ar",
            "44100",
            "-ac",
            "1",
            "-f",
            "mp4",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
    )

    run_ffmpeg(args, ffmpeg_path=ffmpeg_path)
    return output_path
