"""Pruebas smoke y de integración ligera para la interfaz gráfica CustomTkinter."""

import threading
from pathlib import Path

import pytest

import book2m4b.gui as gui_pkg
from book2m4b.cli.main import build_parser, main as cli_main
from book2m4b.core.exceptions import ConversionCancelledError
from book2m4b.core.models import Book, BookMetadata, Chapter, ConversionConfig, ProgressEvent
from book2m4b.gui.app import Book2M4BApp, launch_gui
from book2m4b.gui.widgets import (
    create_placeholder_cover,
    describe_rate,
    format_rate_value,
    format_voice_label,
    sanitize_filename,
)
from book2m4b.pipeline.converter import Book2M4BConverter


def test_gui_module_exports_and_helpers() -> None:
    """Verifica las exportaciones del paquete GUI y utilidades puras de formato."""
    assert callable(gui_pkg.launch_gui)
    assert gui_pkg.launch_gui is launch_gui
    assert gui_pkg.Book2M4BApp is Book2M4BApp

    assert format_rate_value(0) == "+0%"
    assert format_rate_value(10) == "+10%"
    assert format_rate_value(-15) == "-15%"
    assert describe_rate(0) == "Normal (+0%)"
    assert describe_rate(10) == "Ligeramente rápida (+10%)"
    assert describe_rate(-20) == "Muy lenta (-20%)"

    assert sanitize_filename('Mi Libro: "Capítulo 1" / Guía?') == "Mi Libro Capítulo 1 Guía"
    assert sanitize_filename("   ...  ") == "audiolibro"

    voice_label = format_voice_label(
        {"ShortName": "es-ES-ElviraNeural", "Locale": "es-ES", "Gender": "Female"}
    )
    assert "Elvira" in voice_label
    assert "es-ES" in voice_label

    placeholder = create_placeholder_cover((120, 180))
    assert placeholder.size == (120, 180)
    assert placeholder.mode == "RGB"


def test_cli_parser_recognizes_gui_flag_and_launches_gui(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verifica que `--gui` y la ejecución sin argumentos disparen `launch_gui()`."""
    parser = build_parser()
    parsed = parser.parse_args(["--gui"])
    assert parsed.gui is True

    calls: list[str] = []
    monkeypatch.setattr(gui_pkg, "launch_gui", lambda: calls.append("launched"))

    assert cli_main(["--gui"]) == 0
    assert cli_main([]) == 0
    assert calls == ["launched", "launched"]


def test_gui_builds_conversion_config_from_controls(tmp_path: Path) -> None:
    """Instancia la ventana sin mostrarla y verifica `build_conversion_config` desde los widgets."""
    app = Book2M4BApp(load_voices_on_start=False)
    app.withdraw()
    try:
        sample_book = Book(
            metadata=BookMetadata(
                title="El Encaje Roto",
                author="Emilia Pardo Bazán",
                language="es",
                cover_bytes=None,
                cover_ext=None,
            ),
            chapters=[
                Chapter(index=1, title="Capítulo 1", text="Texto del primer capítulo de prueba."),
                Chapter(index=2, title="Capítulo 2", text="Texto del segundo capítulo de prueba."),
                Chapter(index=3, title="Capítulo 3", text="Texto del tercer capítulo de prueba."),
            ],
        )

        input_path = tmp_path / "el_encaje_roto.epub"
        output_path = tmp_path / "el_encaje_roto.m4b"
        app.load_book_model(input_path, sample_book)

        # Por defecto todos los capítulos están marcados
        assert app.chapter_panel.get_selected_chapters() == [1, 2, 3]

        # Desmarcar el capítulo 2 y ajustar controles de audio
        app.chapter_panel._chapter_vars[1][1].set(False)
        app.audio_panel.rate_slider.set(10)
        app.audio_panel._on_rate_changed(10)
        app.audio_panel.read_parentheses_var.set(False)
        app.audio_panel.read_brackets_var.set(True)
        app.audio_panel.bitrate_var.set("96k")

        config = app.build_conversion_config(output_path)

        assert config.input_path == input_path
        assert config.output_path == output_path
        assert config.selected_chapters == [1, 3]
        assert config.engine == "edge"
        assert config.voice == "es-ES-ElviraNeural"
        assert config.rate == "+10%"
        assert config.bitrate == "96k"
        assert config.read_parentheses is False
        assert config.read_brackets is True

        # Cambiar el motor a Kokoro local y comprobar cambio dinámico de voces y config
        app.audio_panel.set_engine("kokoro")
        kokoro_config = app.build_conversion_config(output_path)
        assert kokoro_config.engine == "kokoro"
        assert kokoro_config.voice == "ef_dora"
        assert "Offline" in app.audio_panel.voice_status_label.cget("text")

        # Volver a Edge-TTS y comprobar restauración del catálogo Edge
        app.audio_panel.set_engine("edge")
        restored_config = app.build_conversion_config(output_path)
        assert restored_config.engine == "edge"
        assert restored_config.voice == "es-ES-ElviraNeural"

        # Cambiar a Chatterbox (clonación de voz): exige muestra válida
        app.audio_panel.set_engine("chatterbox")
        with pytest.raises(ValueError, match="muestra de voz"):
            app.build_conversion_config(output_path)

        sample_file = tmp_path / "mi_muestra.wav"
        sample_file.write_bytes(b"RIFFdata")
        app.audio_panel.set_voice_sample_path(sample_file)
        app.audio_panel.exaggeration_slider.set(0.75)
        app.audio_panel._on_exaggeration_changed(0.75)

        clone_config = app.build_conversion_config(output_path)
        assert clone_config.engine == "chatterbox"
        assert clone_config.voice_sample_path == sample_file
        assert clone_config.clone_language == "es"
        assert clone_config.clone_exaggeration == 0.75

        # Volver a Edge oculta el panel de clonación y conserva el flujo normal
        app.audio_panel.set_engine("edge")
        assert app.build_conversion_config(output_path).engine == "edge"

        # Verificar actualización visual del panel de progreso con evento granular
        app.progress_panel.update_from_event(
            ProgressEvent(
                stage="tts",
                current=1,
                total=2,
                message="Capítulo 2/2: Capítulo 3",
                chunk_current=2,
                chunk_total=4,
            )
        )
        assert "fragmento 2/4" in app.progress_panel.status_label.cget("text")
        assert app.progress_panel.progress_bar.get() > 0.5

        # Si se desmarcan todos los capítulos debe fallar con ValueError
        app.chapter_panel.deselect_all()
        with pytest.raises(ValueError, match="al menos un capítulo"):
            app.build_conversion_config(output_path)
    finally:
        app.destroy()


def test_converter_respects_cancel_event(tmp_path: Path) -> None:
    """Verifica que `Book2M4BConverter.convert` respete un `cancel_event` ya activado."""
    config = ConversionConfig(
        input_path=tmp_path / "inexistente.epub",
        output_path=tmp_path / "salida.m4b",
    )
    cancel_event = threading.Event()
    cancel_event.set()

    with pytest.raises(ConversionCancelledError):
        Book2M4BConverter(config).convert(cancel_event=cancel_event)
