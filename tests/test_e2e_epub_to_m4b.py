"""Prueba integral End-to-End: EPUB -> Edge-TTS -> FFmpeg -> M4B verificado."""

import json
import subprocess
import sys
from pathlib import Path

from mutagen.mp4 import MP4

from book2m4b.core.models import ConversionConfig
from book2m4b.pipeline.converter import Book2M4BConverter
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg
from tests.fixtures.create_sample_epub import create_sample_epub


def test_e2e_epub_to_m4b(tmp_path: Path) -> None:
    """Convierte un EPUB real a M4B y valida estructura, capítulos, portada y tags."""
    epub_path = create_sample_epub(tmp_path / "libro_prueba.epub")
    output_m4b = tmp_path / "libro_prueba.m4b"

    config = ConversionConfig(
        input_path=epub_path,
        output_path=output_m4b,
        voice="es-ES-AlvaroNeural",
        rate="+0%",
        bitrate="64k",
        max_concurrency=3,
        keep_temp=False,
    )

    result_path = Book2M4BConverter(config).convert()

    # 1. El archivo .m4b existe y tiene tamaño > 10 KB
    assert result_path.is_file()
    assert result_path.stat().st_size > 10 * 1024

    # 2 y 3. Verificar streams y capítulos con ffprobe en formato JSON
    ffprobe_bin = locate_ffmpeg().ffprobe
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    probe_proc = subprocess.run(
        [
            str(ffprobe_bin),
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_chapters",
            str(result_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        **kwargs,
    )
    probe_data = json.loads(probe_proc.stdout)

    audio_streams = [s for s in probe_data.get("streams", []) if s.get("codec_type") == "audio"]
    assert len(audio_streams) == 1
    assert audio_streams[0].get("codec_name") == "aac"

    chapters = probe_data.get("chapters", [])
    assert len(chapters) == 3

    expected_titles = [
        "Capítulo 1: El comienzo",
        "Capítulo 2: El camino",
        "Capítulo 3: El regreso",
    ]
    prev_end = -1.0
    for ch, expected_title in zip(chapters, expected_titles):
        start_time = float(ch["start_time"])
        end_time = float(ch["end_time"])
        assert end_time > start_time
        assert start_time >= prev_end
        prev_end = end_time
        assert ch.get("tags", {}).get("title") == expected_title

    # 4. Verificar portada incrustada (covr) y tags con mutagen.mp4.MP4
    mp4 = MP4(str(result_path))
    assert "covr" in mp4.tags and len(mp4.tags["covr"]) == 1
    assert mp4.tags["\xa9nam"] == ["Prueba Book2M4B"]
    assert mp4.tags["\xa9ART"] == ["Autor de Prueba"]
