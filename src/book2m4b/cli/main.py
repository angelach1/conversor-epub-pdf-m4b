"""Interfaz de línea de comandos (CLI) para Book2M4B."""

import argparse
import asyncio
from pathlib import Path
from typing import Sequence

import edge_tts
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn
from rich.table import Table

from book2m4b.core.exceptions import Book2M4BError
from book2m4b.core.models import ConversionConfig, ProgressEvent
from book2m4b.pipeline.converter import Book2M4BConverter
from book2m4b.tts.kokoro_engine import DEFAULT_KOKORO_VOICE, KOKORO_VOICES

console = Console()


async def _fetch_voices(prefix_filter: str) -> list[dict[str, str]]:
    """Obtiene las voces disponibles de edge-tts filtrando opcionalmente por prefijo."""
    voices = await edge_tts.list_voices()
    needle = prefix_filter.strip().lower()
    if not needle:
        return voices
    return [
        v
        for v in voices
        if needle in str(v.get("ShortName", "")).lower()
        or needle in str(v.get("Locale", "")).lower()
    ]


def _filter_kokoro_voices(prefix_filter: str) -> list[dict[str, str]]:
    """Devuelve las voces locales de Kokoro filtradas opcionalmente por prefijo o descripción."""
    needle = prefix_filter.strip().lower()
    entries: list[dict[str, str]] = []
    for voice_id, info in KOKORO_VOICES.items():
        if (
            not needle
            or needle in voice_id.lower()
            or needle in info["lang"].lower()
            or needle in info["locale"].lower()
            or needle in info["label"].lower()
        ):
            entries.append(
                {
                    "ShortName": voice_id,
                    "Locale": f"{info['locale']} ({info['lang']})",
                    "Gender": info["label"],
                }
            )
    return entries


def _print_voices(prefix_filter: str, engine: str = "edge") -> int:
    """Muestra en una tabla Rich las voces disponibles para el motor elegido."""
    if engine == "chatterbox":
        console.print(
            "[cyan]El motor Chatterbox clona una muestra de voz propia (.wav, .mp3, .m4a) "
            "mediante --voice-sample ruta\\a\\tu_voz.wav.[/cyan]"
        )
        return 0
    if engine == "kokoro":
        voices = _filter_kokoro_voices(prefix_filter)
        title_prefix = "Voces locales Kokoro TTS"
        third_col = "Descripción"
    else:
        voices = asyncio.run(_fetch_voices(prefix_filter))
        title_prefix = "Voces Edge-TTS"
        third_col = "Género"

    if not voices:
        console.print(f"[yellow]No se encontraron voces con el filtro '{prefix_filter}'.[/yellow]")
        return 0

    table = Table(title=f"{title_prefix} ({len(voices)})")
    table.add_column("Nombre corto", style="cyan", no_wrap=True)
    table.add_column("Idioma", style="green")
    table.add_column(third_col, style="magenta")

    for voice in sorted(voices, key=lambda v: str(v.get("ShortName", ""))):
        table.add_row(
            str(voice.get("ShortName", "")),
            str(voice.get("Locale", "")),
            str(voice.get("Gender", "")),
        )

    console.print(table)
    return 0


def _print_chapters(
    input_path: Path,
    read_parentheses: bool,
    read_brackets: bool,
) -> int:
    """Extrae y muestra en una tabla los capítulos detectados sin iniciar la conversión."""
    try:
        book = Book2M4BConverter.extract_book(
            input_path,
            read_parentheses=read_parentheses,
            read_brackets=read_brackets,
        )
    except Book2M4BError as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        return 1

    table = Table(
        title=f"Capítulos detectados en '{book.metadata.title}' ({len(book.chapters)})"
    )
    table.add_column("#", style="cyan", justify="right", no_wrap=True)
    table.add_column("Título", style="white")
    table.add_column("Caracteres", style="green", justify="right", no_wrap=True)

    for chapter in book.chapters:
        table.add_row(str(chapter.index), chapter.title, f"{len(chapter.text):,}")

    console.print(table)
    return 0


def _parse_chapters_arg(raw_value: str) -> list[int]:
    """Parsea una lista de capítulos separada por comas (admite rangos como 2-4)."""
    selected: list[int] = []
    for part in raw_value.split(","):
        token = part.strip()
        if not token:
            raise ValueError(f"Especificación de capítulos inválida: '{raw_value}'.")
        if "-" in token:
            bounds = token.split("-", 1)
            try:
                start = int(bounds[0].strip())
                end = int(bounds[1].strip())
            except ValueError as exc:
                raise ValueError(f"Rango de capítulos inválido: '{token}'.") from exc
            if start < 1 or end < start:
                raise ValueError(f"Rango de capítulos inválido: '{token}'.")
            selected.extend(range(start, end + 1))
        else:
            try:
                index = int(token)
            except ValueError as exc:
                raise ValueError(f"Número de capítulo inválido: '{token}'.") from exc
            if index < 1:
                raise ValueError(f"El índice de capítulo debe ser >= 1: '{token}'.")
            selected.append(index)

    if not selected:
        raise ValueError("Debes indicar al menos un capítulo válido.")
    return selected


def build_parser() -> argparse.ArgumentParser:
    """Construye el parser de argumentos CLI."""
    parser = argparse.ArgumentParser(
        prog="book2m4b",
        description="Convierte libros EPUB y PDF a audiolibros M4B con capítulos y portada.",
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        type=Path,
        help="Ruta al archivo .epub o .pdf de entrada.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help=(
            "Ruta del archivo de salida (.m4b, o .mp3 si se usa --preview; "
            "por defecto mismo nombre del archivo de entrada)."
        ),
    )
    parser.add_argument(
        "--engine",
        choices=["edge", "kokoro", "chatterbox"],
        default="edge",
        help=(
            "Motor de síntesis de voz: 'edge' (nube), 'kokoro' (local offline) "
            "o 'chatterbox' (clonación de voz local)."
        ),
    )
    parser.add_argument(
        "-v",
        "--voice",
        default=None,
        help=(
            "Voz a utilizar (por defecto: es-ES-AlvaroNeural para edge, "
            "ef_dora para kokoro)."
        ),
    )
    parser.add_argument(
        "--voice-sample",
        type=Path,
        default=None,
        help="Ruta al audio de muestra de voz (.wav, .mp3 o .m4a) para --engine chatterbox.",
    )
    parser.add_argument(
        "--clone-lang",
        default="es",
        help="Idioma de lectura para --engine chatterbox (por defecto: es).",
    )
    parser.add_argument(
        "--exaggeration",
        type=float,
        default=0.5,
        help="Nivel de expresividad para --engine chatterbox entre 0.25 y 1.0 (por defecto: 0.5).",
    )
    parser.add_argument(
        "--rate",
        default="+0%",
        help="Velocidad de lectura (por defecto: +0%%).",
    )
    parser.add_argument(
        "--bitrate",
        default="64k",
        help="Bitrate de audio AAC para el M4B (por defecto: 64k).",
    )
    parser.add_argument(
        "--list-voices",
        nargs="?",
        const="",
        default=None,
        metavar="FILTRO",
        help="Lista las voces disponibles de edge-tts (ej. --list-voices es-).",
    )
    parser.add_argument(
        "--list-chapters",
        action="store_true",
        help="Muestra los capítulos detectados en el libro y sale sin convertir.",
    )
    parser.add_argument(
        "--chapters",
        type=str,
        default=None,
        metavar="LISTA",
        help="Lista de capítulos a incluir separada por comas (ej. --chapters 3 o --chapters 2,3,4).",
    )
    parser.add_argument(
        "--skip-parentheses",
        action="store_true",
        help="Omite el texto contenido entre paréntesis ( ).",
    )
    parser.add_argument(
        "--read-brackets",
        action="store_true",
        help="Lee el texto contenido entre corchetes [ ] (por defecto se omite).",
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Genera únicamente un MP3 rápido de vista previa (~350 caracteres) y sale.",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Abre la interfaz gráfica de escritorio (CustomTkinter).",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Conserva la carpeta temporal de audio para depuración.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal de la CLI."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_voices is not None:
        return _print_voices(args.list_voices, engine=args.engine)

    if args.gui or args.input_file is None:
        from book2m4b.gui import launch_gui

        launch_gui()
        return 0

    input_path = args.input_file.resolve()
    read_parentheses = not args.skip_parentheses
    read_brackets = args.read_brackets
    selected_voice = args.voice or (
        DEFAULT_KOKORO_VOICE if args.engine == "kokoro" else "es-ES-AlvaroNeural"
    )
    voice_sample_path = args.voice_sample.resolve() if args.voice_sample is not None else None

    if args.list_chapters:
        return _print_chapters(
            input_path=input_path,
            read_parentheses=read_parentheses,
            read_brackets=read_brackets,
        )

    selected_chapters: list[int] | None = None
    if args.chapters is not None:
        try:
            selected_chapters = _parse_chapters_arg(args.chapters)
        except ValueError as exc:
            parser.error(str(exc))

    if args.preview:
        preview_output = (
            args.output.resolve()
            if args.output is not None
            else input_path.with_name(f"{input_path.stem}_preview.mp3")
        )
        config = ConversionConfig(
            input_path=input_path,
            output_path=preview_output,
            voice=selected_voice,
            rate=args.rate,
            bitrate=args.bitrate,
            keep_temp=args.keep_temp,
            selected_chapters=selected_chapters,
            read_parentheses=read_parentheses,
            read_brackets=read_brackets,
            engine=args.engine,
            voice_sample_path=voice_sample_path,
            clone_language=args.clone_lang,
            clone_exaggeration=args.exaggeration,
        )
        console.print(
            f"[bold cyan]Book2M4B[/bold cyan] -> Generando vista previa de [white]{input_path.name}[/white]"
        )
        try:
            result_path = Book2M4BConverter.generate_preview(config, preview_output)
        except Book2M4BError as exc:
            console.print(f"\n[bold red]Error:[/bold red] {exc}")
            return 1

        console.print(f"\n[bold green]Vista previa generada:[/bold green] {result_path}")
        return 0

    output_path = (
        args.output.resolve() if args.output is not None else input_path.with_suffix(".m4b")
    )

    config = ConversionConfig(
        input_path=input_path,
        output_path=output_path,
        voice=selected_voice,
        rate=args.rate,
        bitrate=args.bitrate,
        keep_temp=args.keep_temp,
        selected_chapters=selected_chapters,
        read_parentheses=read_parentheses,
        read_brackets=read_brackets,
        engine=args.engine,
        voice_sample_path=voice_sample_path,
        clone_language=args.clone_lang,
        clone_exaggeration=args.exaggeration,
    )

    console.print(f"[bold cyan]Book2M4B[/bold cyan] -> Convirtiendo [white]{input_path.name}[/white]")

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Iniciando...", total=1)

        def on_progress(event: ProgressEvent) -> None:
            total = max(1, event.total)
            chunk_suffix = ""
            if event.chunk_total > 0 and f"({event.chunk_current}/{event.chunk_total})" not in event.message and f"fragmento {event.chunk_current}/{event.chunk_total}" not in event.message:
                chunk_suffix = f" [{event.chunk_current}/{event.chunk_total}]"
            progress.update(
                task_id,
                total=total,
                completed=event.current,
                description=f"[{event.stage}] {event.message}{chunk_suffix}",
            )

        try:
            converter = Book2M4BConverter(config)
            result_path = converter.convert(progress_callback=on_progress)
        except Book2M4BError as exc:
            console.print(f"\n[bold red]Error:[/bold red] {exc}")
            return 1

    console.print(f"\n[bold green]Listo:[/bold green] {result_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
