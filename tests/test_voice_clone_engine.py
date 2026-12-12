"""Pruebas unitarias e integración con mock para el motor de clonación Chatterbox TTS."""

import json
import subprocess
import sys
import threading
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest
import soundfile as sf
from mutagen.mp4 import MP4

from book2m4b.cli.main import build_parser, main as cli_main
from book2m4b.core.exceptions import ConversionCancelledError, TTSError
from book2m4b.core.models import ConversionConfig, ProgressEvent
from book2m4b.packaging.ffmpeg_runner import convert_wav_to_mp3, normalize_voice_sample
from book2m4b.pipeline.converter import Book2M4BConverter
from book2m4b.tts.factory import create_tts_engine
from book2m4b.tts.voice_clone_engine import (
    CLONE_LANGUAGES,
    ChatterboxVoiceCloneEngine,
    clamp_exaggeration,
    clear_chatterbox_cache,
    rate_to_atempo,
)
from book2m4b.utils.ffmpeg_locator import locate_ffmpeg
from tests.fixtures.create_sample_pdf import create_sample_pdf


class _FakeChatterboxMultilingualTTS:
    """Simula `chatterbox.mtl_tts.ChatterboxMultilingualTTS` devolviendo audio a 24 kHz."""

    instances: list["_FakeChatterboxMultilingualTTS"] = []

    def __init__(self, device: str) -> None:
        self.device = device
        self.sr = 24000
        self.calls: list[dict[str, object]] = []

    @classmethod
    def from_pretrained(cls, device: str = "cpu") -> "_FakeChatterboxMultilingualTTS":
        inst = cls(device=device)
        cls.instances.append(inst)
        return inst

    def generate(
        self,
        text: str,
        audio_prompt_path: str | None = None,
        language_id: str = "es",
        exaggeration: float = 0.5,
    ) -> np.ndarray:
        self.calls.append(
            {
                "text": text,
                "audio_prompt_path": audio_prompt_path,
                "language_id": language_id,
                "exaggeration": exaggeration,
            }
        )
        duration_sec = 0.3
        t = np.linspace(0.0, duration_sec, int(self.sr * duration_sec), endpoint=False)
        return (0.2 * np.sin(2.0 * np.pi * 330.0 * t)).astype(np.float32)


def _create_sample_mp3(path: Path) -> Path:
    """Genera un archivo MP3 válido real usando soundfile + FFmpeg."""
    wav_tmp = path.with_suffix(".tmp.wav")
    sr = 44100
    t = np.linspace(0.0, 0.5, int(sr * 0.5), endpoint=False)
    samples = (0.2 * np.sin(2.0 * np.pi * 220.0 * t)).astype(np.float32)
    sf.write(str(wav_tmp), samples, sr)
    convert_wav_to_mp3(wav_tmp, path, bitrate="128k")
    wav_tmp.unlink(missing_ok=True)
    return path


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


def _install_fake_chatterbox_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """Inyecta módulos falsos `chatterbox.mtl_tts` en `sys.modules` para pruebas sin descarga."""
    _FakeChatterboxMultilingualTTS.instances.clear()
    clear_chatterbox_cache()

    chatterbox_pkg = ModuleType("chatterbox")
    mtl_tts_mod = ModuleType("chatterbox.mtl_tts")
    mtl_tts_mod.ChatterboxMultilingualTTS = _FakeChatterboxMultilingualTTS  # type: ignore[attr-defined]
    chatterbox_pkg.mtl_tts = mtl_tts_mod  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "chatterbox", chatterbox_pkg)
    monkeypatch.setitem(sys.modules, "chatterbox.mtl_tts", mtl_tts_mod)


def test_voice_clone_requires_existing_sample_and_factory(tmp_path: Path) -> None:
    """Verifica error claro si falta la muestra de voz y resolución desde la fábrica."""
    missing_cfg = ConversionConfig(
        input_path=tmp_path / "in.pdf",
        output_path=tmp_path / "out.m4b",
        engine="chatterbox",
        voice_sample_path=None,
    )
    engine = create_tts_engine(missing_cfg)
    assert isinstance(engine, ChatterboxVoiceCloneEngine)
    assert "es" in CLONE_LANGUAGES
    assert clamp_exaggeration(0.1) == 0.25
    assert clamp_exaggeration(1.5) == 1.0
    assert rate_to_atempo("+10%") == 1.1

    with pytest.raises(TTSError, match="muestra de voz"):
        engine._validate_voice_sample()

    nonexistent_cfg = ConversionConfig(
        input_path=tmp_path / "in.pdf",
        output_path=tmp_path / "out.m4b",
        engine="chatterbox",
        voice_sample_path=tmp_path / "no_existe.wav",
    )
    with pytest.raises(TTSError, match="no existe"):
        ChatterboxVoiceCloneEngine(nonexistent_cfg)._validate_voice_sample()


def test_normalize_voice_sample_with_real_ffmpeg(tmp_path: Path) -> None:
    """Convierte una muestra MP3 real a WAV mono 24 kHz usando FFmpeg."""
    sample_mp3 = _create_sample_mp3(tmp_path / "mi_voz.mp3")
    normalized_wav = tmp_path / "ref_normalized.wav"

    result = normalize_voice_sample(sample_mp3, normalized_wav, sample_rate=24000)
    assert result.is_file()

    data, sr = sf.read(str(result))
    assert sr == 24000
    assert data.ndim == 1
    assert len(data) > 5000


def test_voice_clone_pdf_to_m4b_and_preview_with_mocked_chatterbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Prueba flujo completo PDF -> Chatterbox (simulado) -> FFmpeg -> M4B y vista previa MP3."""
    _install_fake_chatterbox_module(monkeypatch)

    pdf_path = create_sample_pdf(tmp_path / "libro_clonado.pdf")
    sample_mp3 = _create_sample_mp3(tmp_path / "muestra_usuario.mp3")
    output_m4b = tmp_path / "libro_clonado.m4b"
    preview_mp3 = tmp_path / "clonado_preview.mp3"

    config = ConversionConfig(
        input_path=pdf_path,
        output_path=output_m4b,
        rate="+10%",
        bitrate="64k",
        engine="chatterbox",
        voice_sample_path=sample_mp3,
        clone_language="es",
        clone_exaggeration=0.7,
    )

    # 1. Vista previa rápida
    generated_preview = Book2M4BConverter.generate_preview(config, preview_mp3)
    assert generated_preview.is_file()
    assert generated_preview.stat().st_size > 1024

    # 2. Conversión completa PDF -> M4B con atempo (+10%)
    events: list[ProgressEvent] = []
    result_path = Book2M4BConverter(config).convert(progress_callback=events.append)
    assert result_path.is_file()
    assert result_path.stat().st_size > 10 * 1024

    # Debe haberse cacheado una sola instancia del modelo entre preview y convert
    assert len(_FakeChatterboxMultilingualTTS.instances) == 1
    calls = _FakeChatterboxMultilingualTTS.instances[0].calls
    assert len(calls) >= 3
    assert all(c["language_id"] == "es" for c in calls)
    assert all(c["exaggeration"] == 0.7 for c in calls)
    assert all(str(c["audio_prompt_path"]).endswith("ref_normalized.wav") for c in calls)

    # Validar M4B con ffprobe y mutagen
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

    clear_chatterbox_cache()


def test_cli_chatterbox_flags_and_list_voices(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verifica `--engine chatterbox`, `--voice-sample`, `--clone-lang` y `--exaggeration`."""
    sample = tmp_path / "voz.wav"
    sample.write_bytes(b"RIFF")

    parser = build_parser()
    parsed = parser.parse_args(
        [
            "libro.pdf",
            "--engine",
            "chatterbox",
            "--voice-sample",
            str(sample),
            "--clone-lang",
            "en",
            "--exaggeration",
            "0.65",
        ]
    )
    assert parsed.engine == "chatterbox"
    assert parsed.voice_sample == sample
    assert parsed.clone_lang == "en"
    assert parsed.exaggeration == 0.65

    exit_code = cli_main(["--engine", "chatterbox", "--list-voices"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "--voice-sample" in captured.out
