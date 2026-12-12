"""Pruebas unitarias e integración con mock para el motor local Kokoro TTS."""

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from mutagen.mp4 import MP4

from book2m4b.cli.main import build_parser, main as cli_main
from book2m4b.core.exceptions import ConversionCancelledError, TTSError
from book2m4b.core.models import ConversionConfig, ProgressEvent
from book2m4b.pipeline.converter import Book2M4BConverter
from book2m4b.tts.edge_engine import EdgeTTSEngine
from book2m4b.tts.factory import create_tts_engine
from book2m4b.tts.kokoro_engine import (
    DEFAULT_KOKORO_VOICE,
    KOKORO_MODEL_FILENAME,
    KOKORO_VOICES,
    KOKORO_VOICES_FILENAME,
    KokoroTTSEngine,
    detect_kokoro_lang,
    rate_to_kokoro_speed,
)
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg
from tests.fixtures.create_sample_pdf import create_sample_pdf


class _FakeKokoro:
    """Simula `kokoro_onnx.Kokoro` generando una onda senoidal válida a 24 kHz."""

    def __init__(self, model_path: str, voices_path: str) -> None:
        self.model_path = model_path
        self.voices_path = voices_path
        self.calls: list[dict[str, object]] = []

    def create(
        self,
        text: str,
        voice: str = "ef_dora",
        speed: float = 1.0,
        lang: str = "es",
    ) -> tuple[np.ndarray, int]:
        self.calls.append({"text": text, "voice": voice, "speed": speed, "lang": lang})
        sample_rate = 24000
        duration_sec = 0.25
        t = np.linspace(0.0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
        samples = (0.2 * np.sin(2.0 * np.pi * 440.0 * t)).astype(np.float32)
        return samples, sample_rate


def _probe_m4b(m4b_path: Path) -> dict:
    ffprobe_bin = locate_ffmpeg().ffprobe
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    proc = subprocess.run(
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
    return json.loads(proc.stdout)


def test_rate_to_kokoro_speed_and_lang_detection() -> None:
    """Verifica conversión de porcentaje `rate` a `speed` e idioma por prefijo de voz."""
    assert rate_to_kokoro_speed("+0%") == 1.0
    assert rate_to_kokoro_speed("+10%") == 1.1
    assert rate_to_kokoro_speed("-20%") == 0.8
    assert rate_to_kokoro_speed("+30%") == 1.3
    assert rate_to_kokoro_speed("-80%") == 0.5
    assert rate_to_kokoro_speed("+200%") == 2.0
    assert rate_to_kokoro_speed("invalido") == 1.0

    assert detect_kokoro_lang("ef_dora") == "es"
    assert detect_kokoro_lang("em_alex") == "es"
    assert detect_kokoro_lang("em_santa") == "es"
    assert detect_kokoro_lang("af_heart") == "en-us"
    assert detect_kokoro_lang("am_michael") == "en-us"
    assert detect_kokoro_lang("bf_emma") == "en-gb"
    assert detect_kokoro_lang("ff_siwis") == "fr-fr"
    assert DEFAULT_KOKORO_VOICE == "ef_dora"
    assert "ef_dora" in KOKORO_VOICES
    assert "em_alex" in KOKORO_VOICES
    assert "em_santa" in KOKORO_VOICES


def test_tts_factory_returns_expected_engines(tmp_path: Path) -> None:
    """Verifica que `create_tts_engine` instancie EdgeTTSEngine, KokoroTTSEngine o falle."""
    edge_cfg = ConversionConfig(
        input_path=tmp_path / "in.epub",
        output_path=tmp_path / "out.m4b",
        engine="edge",
    )
    kokoro_cfg = ConversionConfig(
        input_path=tmp_path / "in.epub",
        output_path=tmp_path / "out.m4b",
        engine="kokoro",
        voice="ef_dora",
    )
    invalid_cfg = ConversionConfig(
        input_path=tmp_path / "in.epub",
        output_path=tmp_path / "out.m4b",
        engine="desconocido",
    )

    assert isinstance(create_tts_engine(edge_cfg), EdgeTTSEngine)
    assert isinstance(create_tts_engine(kokoro_cfg), KokoroTTSEngine)

    with pytest.raises(TTSError, match="Motor TTS no soportado"):
        create_tts_engine(invalid_cfg)


def test_kokoro_ensure_model_files_raises_clear_error_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simula fallo de red al descargar modelos y verifica limpieza de `.part` y `TTSError`."""
    config = ConversionConfig(
        input_path=tmp_path / "in.pdf",
        output_path=tmp_path / "out.m4b",
        engine="kokoro",
        voice="ef_dora",
    )
    models_dir = tmp_path / "models_kokoro"
    engine = KokoroTTSEngine(config=config, models_dir=models_dir)

    def _fail_urlopen(*_args, **_kwargs):
        raise urllib.error.URLError("Sin conexión de prueba")

    monkeypatch.setattr(urllib.request, "urlopen", _fail_urlopen)

    with pytest.raises(TTSError, match="No se pudo descargar el modelo Kokoro"):
        engine.ensure_model_files()

    assert not (models_dir / f"{KOKORO_MODEL_FILENAME}.part").exists()


def test_kokoro_pdf_to_m4b_and_preview_with_mocked_onnx(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prueba el flujo completo PDF -> Kokoro (simulado) -> FFmpeg -> M4B y vista previa MP3."""
    pdf_path = create_sample_pdf(tmp_path / "libro_kokoro.pdf")
    output_m4b = tmp_path / "libro_kokoro.m4b"
    preview_mp3 = tmp_path / "kokoro_preview.mp3"

    models_dir = tmp_path / "assets_models_kokoro"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / KOKORO_MODEL_FILENAME).write_bytes(b"fake-onnx")
    (models_dir / KOKORO_VOICES_FILENAME).write_bytes(b"fake-voices")

    fake_instances: list[_FakeKokoro] = []

    def _fake_kokoro_factory(model_path: str, voices_path: str) -> _FakeKokoro:
        inst = _FakeKokoro(model_path, voices_path)
        fake_instances.append(inst)
        return inst

    import kokoro_onnx

    monkeypatch.setattr(kokoro_onnx, "Kokoro", _fake_kokoro_factory)
    monkeypatch.setattr(
        "book2m4b.tts.kokoro_engine.default_kokoro_models_dir",
        lambda: models_dir,
    )

    config = ConversionConfig(
        input_path=pdf_path,
        output_path=output_m4b,
        voice="em_alex",
        rate="+10%",
        bitrate="64k",
        engine="kokoro",
    )

    # 1. Vista previa rápida MP3 con Kokoro
    generated_preview = Book2M4BConverter.generate_preview(config, preview_mp3)
    assert generated_preview.is_file()
    assert generated_preview.stat().st_size > 1024

    # 2. Conversión completa PDF -> M4B
    events: list[ProgressEvent] = []
    result_path = Book2M4BConverter(config).convert(progress_callback=events.append)
    assert result_path.is_file()
    assert result_path.stat().st_size > 10 * 1024

    # Verificar que Kokoro recibió los parámetros esperados
    assert len(fake_instances) >= 2
    last_calls = fake_instances[-1].calls
    assert len(last_calls) >= 2
    assert all(c["voice"] == "em_alex" for c in last_calls)
    assert all(c["speed"] == 1.1 for c in last_calls)
    assert all(c["lang"] == "es" for c in last_calls)

    # Verificar eventos TTS granulares
    tts_events = [ev for ev in events if ev.stage == "tts"]
    assert len(tts_events) >= 2
    assert all(ev.chunk_total >= 1 for ev in tts_events)

    # Verificar M4B con ffprobe y mutagen
    probe_data = _probe_m4b(result_path)
    audio_streams = [s for s in probe_data.get("streams", []) if s.get("codec_type") == "audio"]
    assert len(audio_streams) == 1
    assert audio_streams[0].get("codec_name") == "aac"

    chapters = probe_data.get("chapters", [])
    assert len(chapters) == 2
    assert chapters[0]["tags"]["title"] == "Capítulo 1: La llegada"
    assert chapters[1]["tags"]["title"] == "Capítulo 2: El hallazgo"

    mp4 = MP4(str(result_path))
    assert "covr" in mp4.tags and len(mp4.tags["covr"]) == 1
    assert mp4.tags["\xa9nam"] == ["Prueba PDF Book2M4B"]

    # 3. Cancelación cooperativa
    cancel_event = threading.Event()
    cancel_event.set()
    with pytest.raises(ConversionCancelledError):
        Book2M4BConverter(config).convert(cancel_event=cancel_event)


def test_cli_kokoro_flags_and_list_voices(capsys: pytest.CaptureFixture[str]) -> None:
    """Verifica `--engine kokoro` en el parser y `--list-voices` offline para Kokoro."""
    parser = build_parser()
    parsed = parser.parse_args(["libro.pdf", "--engine", "kokoro"])
    assert parsed.engine == "kokoro"
    assert parsed.voice is None

    exit_code = cli_main(["--engine", "kokoro", "--list-voices", "es"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "ef_dora" in captured.out
    assert "em_alex" in captured.out
