"""Prueba integral End-to-End: PDF -> Edge-TTS -> FFmpeg -> M4B verificado."""

import json
import subprocess
import sys
from pathlib import Path

from mutagen.mp4 import MP4

from book2m4b.core.models import ConversionConfig, ProgressEvent
from book2m4b.pipeline.converter import Book2M4BConverter
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg
from tests.fixtures.create_sample_pdf import create_sample_pdf


def _probe_m4b(m4b_path: Path) -> dict:
    """Ejecuta ffprobe en formato JSON sobre un archivo M4B."""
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
            str(m4b_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        **kwargs,
    )
    return json.loads(probe_proc.stdout)


def test_e2e_pdf_to_m4b(tmp_path: Path) -> None:
    """Convierte un PDF real a M4B y valida streams, capítulos, portada, tags y progreso."""
    pdf_path = create_sample_pdf(tmp_path / "libro_prueba.pdf")
    output_m4b = tmp_path / "libro_prueba.m4b"

    config = ConversionConfig(
        input_path=pdf_path,
        output_path=output_m4b,
        voice="es-ES-AlvaroNeural",
        rate="+0%",
        bitrate="64k",
        max_concurrency=3,
        keep_temp=False,
    )

    events: list[ProgressEvent] = []
    result_path = Book2M4BConverter(config).convert(progress_callback=events.append)

    # 1. El archivo .m4b existe y tiene tamaño > 10 KB
    assert result_path.is_file()
    assert result_path.stat().st_size > 10 * 1024

    # 2. Verificar que se emitieron eventos TTS con información granular de fragmentos
    tts_events = [ev for ev in events if ev.stage == "tts"]
    assert len(tts_events) >= 2
    assert all(ev.chunk_total >= 1 and 1 <= ev.chunk_current <= ev.chunk_total for ev in tts_events)

    # 3. Verificar streams y capítulos con ffprobe en formato JSON
    probe_data = _probe_m4b(result_path)
    audio_streams = [s for s in probe_data.get("streams", []) if s.get("codec_type") == "audio"]
    assert len(audio_streams) == 1
    assert audio_streams[0].get("codec_name") == "aac"

    chapters = probe_data.get("chapters", [])
    assert len(chapters) == 2

    expected_titles = [
        "Capítulo 1: La llegada",
        "Capítulo 2: El hallazgo",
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
    assert mp4.tags["\xa9nam"] == ["Prueba PDF Book2M4B"]
    assert mp4.tags["\xa9ART"] == ["Autor PDF de Prueba"]


def test_e2e_pdf_selected_chapters_and_preview(tmp_path: Path) -> None:
    """Verifica selección de un único capítulo en M4B y generación rápida de vista previa MP3."""
    pdf_path = create_sample_pdf(tmp_path / "libro_parcial.pdf")
    output_m4b = tmp_path / "solo_cap2.m4b"
    preview_mp3 = tmp_path / "vista_previa.mp3"

    config = ConversionConfig(
        input_path=pdf_path,
        output_path=output_m4b,
        voice="es-ES-AlvaroNeural",
        rate="+10%",
        bitrate="64k",
        selected_chapters=[2],
        read_parentheses=False,
        read_brackets=False,
    )

    # 1. Vista previa rápida
    generated_preview = Book2M4BConverter.generate_preview(config, preview_mp3)
    assert generated_preview.is_file()
    assert generated_preview.stat().st_size > 2 * 1024

    # 2. Conversión filtrada solo al capítulo 2
    result_path = Book2M4BConverter(config).convert()
    assert result_path.is_file()
    probe_data = _probe_m4b(result_path)
    chapters = probe_data.get("chapters", [])
    assert len(chapters) == 1
    assert chapters[0].get("tags", {}).get("title") == "Capítulo 2: El hallazgo"
